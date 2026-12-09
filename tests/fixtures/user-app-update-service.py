"""Exercise the shipped user service in disposable transient systemd units.

No installed Monet service or host preference is changed. The actual policy
helper reads fixture settings, and ExecStart only counts attempts.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.test_look import quick_helper
helper = quick_helper()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
assert os.geteuid() != 0
unit = (ROOT / 'linux/systemd/user/monet-user-update.service').read_text()
cases = []

with tempfile.TemporaryDirectory(prefix='monet-user-update-service-') as folder:
    root = Path(folder)
    def script(name, text):
        path = root / name; path.write_text(text); path.chmod(0o700); return path
    quick = (ROOT / 'linux/libexec/monet-quick').read_text().replace(
        '/var/lib/monet/auto-updates-off', str(root / 'off'))
    script('monet-quick', quick)
    script('monet-on-power', (ROOT / 'linux/libexec/monet-on-power').read_text())
    script('systemctl', '#!/bin/sh\nprintf "LoadState=loaded\\nActiveState=active\\n"\n')
    script('busctl', '#!/bin/sh\ncat ' + shlex.quote(str(root / 'network')) + '\n')
    runner = script('monet', '''#!/usr/bin/python3
import os
from pathlib import Path
root = Path(os.environ['MONET_SERVICE_FIXTURE'])
attempts = root / 'attempts'
n = int(attempts.read_text()) + 1 if attempts.exists() else 1
attempts.write_text(str(n))
mode = (root / 'mode').read_text()
if mode == 'off': (root / 'off').write_text('off')
if mode == 'metered': (root / 'network').write_text('u 1')
raise SystemExit(0 if mode == 'success' or mode == 'recover' and n > 1 else 1)
''')
    def control(*params):
        return subprocess.run(['systemctl', '--user', *params], capture_output=True, text=True, timeout=10)
    for mode, expected, attempts in [('success', 'success', 1), ('recover', 'success', 2),
                                      ('failure', 'start-limit-hit', 3), ('off', 'exec-condition', 1),
                                      ('metered', 'exec-condition', 1), ('power-saver', 'exec-condition', 0)]:
        for name in ('off', 'attempts'):
            (root / name).unlink(missing_ok=True)
        (root / 'network').write_text('u 2'); (root / 'mode').write_text(mode)
        name = 'monet-personal-update-fixture-' + uuid.uuid4().hex + '.service'
        command = ['systemd-run', '--user', '--quiet', '--no-block', '--unit=' + name,
                   '--setenv=PATH=' + str(root) + ':/usr/bin', '--setenv=MONET_SERVICE_FIXTURE=' + str(root),
                   '--setenv=MONET_POWER_ROOT=' + str(root),
                   '--setenv=MONET_POWER_PROFILE=' + ('power-saver' if mode == 'power-saver' else 'balanced')]
        for line in unit.splitlines():
            if line.startswith(('Type=', 'ExecCondition=', 'Restart=', 'RestartSec=', 'StartLimitIntervalSec=', 'StartLimitBurst=', 'ConditionUser=')):
                prop = line.replace('@LIBEXECDIR@', str(root)).replace('RestartSec=30min', 'RestartSec=250ms')
                prop = prop.replace('StartLimitIntervalSec=6h', 'StartLimitIntervalSec=30s')
                command.append('--property=' + prop)
        command.extend([str(runner), 'update', '--user-apps'])
        try:
            launched = subprocess.run(command, capture_output=True, text=True, timeout=10)
            assert launched.returncode == 0, (mode, launched.stderr)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                shown = control('show', name, '--property=ActiveState,SubState,Result,ExecCondition,ExecMainExitTimestampMonotonic')
                props = dict(line.split('=', 1) for line in shown.stdout.splitlines() if '=' in line)
                count = int((root / 'attempts').read_text()) if (root / 'attempts').exists() else 0
                journal = subprocess.run(['journalctl', '--user', '-u', name, '--no-pager', '-o', 'json'],
                                         capture_output=True, text=True, timeout=5)
                entries = [json.loads(line) for line in journal.stdout.splitlines()]
                # The user manager names this field differently from PID 1.
                for entry in entries:
                    entry['INVOCATION_ID'] = entry.get('USER_INVOCATION_ID')
                history = helper.recent_update_results('\n'.join(json.dumps(entry) for entry in entries))
                outcome = 'done' if expected == 'success' else 'skipped' if expected == 'exec-condition' else 'failed'
                if props.get('ActiveState') in ('inactive', 'failed') and count == attempts and history and history[0]['result'] == outcome:
                    break
                time.sleep(.05)
            assert history and history[0]['result'] == outcome, (mode, props, history)
            assert count == attempts, (mode, count)
            if expected == 'start-limit-hit': assert props.get('Result') == expected, props
            cases.append(dict(mode=mode,result=outcome,attempts=count))
        finally:
            control('stop', name); control('reset-failed', name)

result = dict(ok=True,cases=cases,hostPreferencesUnchanged=True,
              scope='Native transient user services; production policy helper with private settings and fake update worker.')
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
