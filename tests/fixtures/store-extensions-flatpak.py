"""Use the Store worker to install and repair an app with a required extension."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.test import private_session

APP = "org.monet.StoreFixture"
RUNTIME = "org.monet.StorePlatform"
EXTENSION = APP + ".Support"


def exercise(store, root, env):
    repo = root / "repo"
    env["DBUS_SYSTEM_BUS_ADDRESS"] = env["DBUS_SESSION_BUS_ADDRESS"]
    for kind in ("USER", "SYSTEM", "CONFIG"):
        folder = root / kind
        folder.mkdir()
        env[f"FLATPAK_{kind}_DIR"] = str(folder)

    def call(*args):
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=90)
        if result.returncode:
            raise RuntimeError((args, result.stderr[-1500:]))
        return result.stdout.strip()

    assert not call("flatpak", "remotes", "--user", "--columns=name")
    arch = call("flatpak", "--default-arch")
    ref = f"app/{APP}/{arch}/master"
    for name in (RUNTIME, APP, EXTENSION):
        build = root / name
        (build / "files").mkdir(parents=True)
        metadata = (f"[{'Application' if name == APP else 'Runtime'}]\nname={name}\n"
                    f"runtime={RUNTIME}/{arch}/master\nsdk={RUNTIME}/{arch}/master\n")
        flags = []
        if name == APP:
            (build / "files/lib/support").mkdir(parents=True)
            (build / "files/bin").mkdir()
            executable = build / "files/bin/sample"
            executable.write_text("#!/bin/sh\nexit 0\n")
            executable.chmod(0o755)
            metadata += f"command=sample\n\n[Extension {EXTENSION}]\ndirectory=lib/support\nversion=master\n"
        else:
            flags.append("--runtime")
            (build / "usr").mkdir()
            (build / "usr/component").write_text(name)
            if name == EXTENSION:
                metadata += f"\n[ExtensionOf]\nref={ref}\n"
        (build / "metadata").write_text(metadata)
        if name == APP:
            call("flatpak", "build-finish", build)
        call("flatpak", "build-export", "--disable-sandbox", *flags, repo, build)

    # Only the disposable account knows this loopback repository as flathub.
    handler = partial(SimpleHTTPRequestHandler, directory=str(repo))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            call("flatpak", "remote-add", "--user", "--no-gpg-verify", "flathub",
                 f"http://127.0.0.1:{server.server_port}")
            commit = None
            for step in ("install", "repair"):
                if step == "repair":
                    call("flatpak", "uninstall", "--user", "--noninteractive", "-y", EXTENSION)
                assert EXTENSION not in call("flatpak", "list", "--user", "--runtime", "--all", "--columns=application")
                call(sys.executable, "-c", """
import runpy, sys
store = runpy.run_path(sys.argv[1])
store["jobs_module"]().Queue().submit({"name": "Sample", "id": sys.argv[2], "ref": sys.argv[3]}, "install", "user")
""", store, APP, ref)
                call(sys.executable, store, "--worker")
                jobs = json.loads((Path(env["XDG_STATE_HOME"]) / "monet/store/downloads.json").read_text())
                assert jobs["jobs"][0]["state"] == "done", jobs
                assert call("flatpak", "info", "--user", "--show-commit", EXTENSION)
                current = call("flatpak", "info", "--user", "--show-commit", APP)
                assert not commit or commit == current
                commit = current
                print(step, "passed")
        finally:
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=ROOT / "linux/libexec/monet-store")
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Use an ordinary user account.")
    with private_session() as environment, tempfile.TemporaryDirectory() as temp:
        exercise(args.store.resolve(), Path(temp), environment)
