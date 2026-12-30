"""Per-account download checks. ClamAV receives open files, never a download's name."""
from contextlib import ExitStack, closing
import fcntl
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import time
import uuid

LIMIT = 512 << 20
BATCH = 64
MAX_AGE = 3 * 86400
PARTIAL = ('.part', '.crdownload', '.download', '.tmp', '.partial')


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def revision(path):
    try:
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            return identity(info)
    except OSError:
        pass
    return None


def definitions(folder, scanner):
    """Use the signed daily database's build timestamp, not its download time."""
    try:
        if not scanner.is_file() or not os.access(scanner, os.X_OK):
            return 'missing', 0, ''
        files = [folder / (name + ext) for name in ('main', 'daily', 'bytecode')
                 for ext in ('.cvd', '.cld') if (folder / (name + ext)).is_file()]
        if not any(path.stem == 'main' for path in files):
            return 'waiting', 0, ''
        builds = []
        for path in files:
            if path.stem == 'daily':
                with path.open('rb') as stream:
                    header = stream.read(512).split(b':')
                if header[0] != b'ClamAV-VDB' or len(header) < 9:
                    return 'error', 0, ''
                builds.append(int(header[8].strip()))
        if not builds:
            return 'waiting', 0, ''
        stamp = min(builds)
        if stamp <= 0 or stamp > time.time() + 3600:
            return 'error', 0, ''
        signature = repr([identity(file.stat()) for file in [scanner, *files]])
        age = 'stale' if time.time() - stamp > MAX_AGE else 'current'
        return age, stamp, hashlib.sha256(signature.encode()).hexdigest()
    except (OSError, ValueError):
        return 'error', 0, ''


def sandbox(scanner, folder, fds):
    """Expose just the engine, definitions and read-only input files to the parser."""
    command = ['/usr/bin/bwrap', '--unshare-user', '--unshare-pid', '--unshare-ipc',
               '--unshare-net', '--unshare-uts', '--disable-userns', '--die-with-parent',
               '--new-session', '--cap-drop', 'ALL', '--clearenv', '--chdir', '/',
               '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
               '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
               '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp',
               '--ro-bind', str(folder), '/definitions']
    names = {f'/samples/{fd}': fd for fd in fds}
    for name, fd in names.items():
        command.extend(['--ro-bind-fd', str(fd), name])
    return [*command, '--', str(scanner), '--database=/definitions'], names


def verdicts(scanner, folder, fds):
    """One engine load per batch. A skipped file, timeout or error is never a clean scan."""
    command, names = sandbox(scanner, folder, fds)
    command.extend(['--no-summary', '--stdout', '--alert-encrypted', '--alert-exceeds-max',
                    '--max-filesize=512M', '--max-scansize=768M', '--max-scantime=0', *names])
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                pass_fds=tuple(fds), timeout=120, env=dict(os.environ, LC_ALL='C'))
        output = result.stdout
        success = result.returncode in (0, 1)
    except (OSError, subprocess.TimeoutExpired) as error:
        output = getattr(error, 'stdout', None) or b''
        success = False
    answers = {}
    for line in output.decode('utf-8', 'replace').splitlines():
        name, _, detail = line.partition(': ')
        if name not in names:
            continue
        fd = names[name]
        if detail.endswith(' FOUND'):
            threat = detail[:-6][:128]
            if threat.startswith(('Heuristics.Limits.Exceeded', 'Heuristics.Encrypted')):
                answers[fd] = ('incomplete', threat)
            else:
                answers[fd] = ('blocked', threat)
        elif success and detail == 'OK':
            answers.setdefault(fd, ('clean', ''))
    if success and result.returncode == 1 and not any(v[0] != 'clean' for v in answers.values()):
        return {}
    return answers


def safe_root(root):
    home = Path.home().resolve()
    return root.is_absolute() and not home.is_relative_to(root) and root.resolve() == root


def candidates(root):
    """Bound discovery, including extracted subfolders, and avoid links and mount crossings."""
    if not safe_root(root):
        raise ValueError('Unsafe download directory')
    if not root.exists():
        return [], False
    device = root.stat().st_dev
    folders = [(root, 0)]
    found = []
    limited = False
    budget = 8192
    for folder, depth in folders:
        try:
            if folder.resolve(strict=True) != folder:
                continue
            with os.scandir(folder) as entries:
                for entry in entries:
                    if budget == 0:
                        return found, True
                    budget -= 1
                    if entry.name.lower().endswith(PARTIAL):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if info.st_dev != device:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        if entry.name.startswith('.'):
                            continue
                        if depth < 4:
                            folders.append((Path(entry.path), depth + 1))
                        else:
                            limited = True
                    elif stat.S_ISREG(info.st_mode) and info.st_size:
                        found.append((Path(entry.path), identity(info)))
        except OSError:
            limited = True
    return found, limited


def check_token(generation, before):
    return hashlib.sha256((generation + repr(before)).encode()).hexdigest()


def cached_files(db, generation, files):
    """Keep discovery order and bound both SQLite parameters and temporary memory."""
    for start in range(0, len(files), 256):
        page = files[start:start + 256]
        tokens = [check_token(generation, before) for _, before in page]
        params = ','.join('?' for _ in tokens)
        cached = dict(db.execute(f'SELECT token,result FROM checks WHERE token IN ({params})', tokens))
        for (path, before), token in zip(page, tokens):
            yield path, before, token, cached.get(token)


class Protection:
    def __init__(self, downloads, state, scanner=Path('/usr/bin/clamscan'),
                 database=Path('/var/lib/clamav/monet')):
        self.downloads, self.state = downloads, state
        self.scanner, self.database = scanner, database

    def connect(self):
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.state.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError('Private security folder required')
        db = sqlite3.connect(self.state / 'checks.sqlite', timeout=2, isolation_level=None)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS checks (
                token TEXT PRIMARY KEY, result TEXT, timestamp INTEGER);
            CREATE TABLE IF NOT EXISTS restored (
                token TEXT PRIMARY KEY, name TEXT);
            CREATE TABLE IF NOT EXISTS denied (
                token TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS history (
                id TEXT PRIMARY KEY, name TEXT, result TEXT, signature TEXT, timestamp INTEGER);
            CREATE TABLE IF NOT EXISTS sweep (
                id INTEGER PRIMARY KEY, timestamp INTEGER, result TEXT, pending INTEGER, incomplete INTEGER);
        """)
        # Recover an interrupted move if the process stopped between rename and the DB update.
        for key, in db.execute("SELECT id FROM history WHERE result='blocked'"):
            if re.fullmatch('[a-f0-9]{32}', key) and revision(self.state / key / 'payload'):
                db.execute("UPDATE history SET result='quarantined' WHERE id=? AND result='blocked'", (key,))
        return db

    def status(self):
        state, stamp, _ = definitions(self.database, self.scanner)
        with closing(self.connect()) as db:
            row = db.execute('SELECT timestamp,result,pending,incomplete FROM sweep WHERE id=1').fetchone()
            entries = db.execute("""SELECT id,name,result,signature,timestamp FROM history
                          ORDER BY result='quarantined' DESC,timestamp DESC LIMIT 20""")
            events = [dict(id=key, name=name, result=result, signature=sig, time=when * 1000)
                      for key, name, result, sig, when in entries]
            count = db.execute("SELECT COUNT(*) FROM history WHERE result='quarantined'").fetchone()[0]
        when, result, pending, incomplete = row or (0, 'waiting', 0, 0)
        if state == 'current':
            state = result if 0 <= time.time() - when / 1000 < 600 else 'inactive'
        return dict(state=state, updated=stamp * 1000, checked=when, pending=pending,
                    incomplete=incomplete, count=count, events=events)

    def isolate(self, db, path, fd, before, signature):
        """Refuse cross-device copies, links and changes. Never delete on a failed move."""
        key = uuid.uuid4().hex
        name = os.fsencode(path.name).decode('utf-8', 'replace')
        name = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', '�', name)[:192]
        db.execute('INSERT INTO history VALUES(?,?,?,?,?)', (key, name, 'blocked', signature, int(time.time())))
        info = os.fstat(fd)
        if (info.st_uid != os.getuid() or info.st_nlink != 1 or identity(info) != before
                or not path.is_relative_to(self.downloads) or not safe_root(self.downloads)
                or path.is_relative_to(self.state) or path.resolve() != path):
            return 'blocked'
        target = self.state / key
        try:
            target.mkdir(mode=0o700)
            with ExitStack() as stack:
                parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                stack.callback(os.close, parent)
                current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                if identity(current) != before:
                    return 'blocked'
                payload = target / 'payload'
                os.rename(path.name, payload, src_dir_fd=parent)
                if not os.path.samestat(info, payload.lstat()):
                    return 'blocked'
                os.fchmod(fd, 0o600)
            db.execute("UPDATE history SET result='quarantined' WHERE id=?", (key,))
            return 'quarantined'
        except OSError:
            return 'blocked'
        finally:
            try:
                target.rmdir()
            except OSError:
                pass

    def manage(self, action, key):
        """A restored file stays inert. No automatic exception, execution or overwrite."""
        if action not in ('restore', 'delete') or not re.fullmatch('[a-f0-9]{32}', key):
            return False
        with closing(self.connect()) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT name FROM history WHERE id=? AND result='quarantined'", (key,)).fetchone()
            folder = self.state / key
            payload = folder / 'payload'
            if not row or folder.is_symlink() or not revision(payload) or payload.lstat().st_nlink != 1:
                return False
            if action == 'restore':
                if not safe_root(self.downloads) or '/' in row[0]:
                    return False
                target = self.downloads / (row[0][:48] + '.' + key[:8] + '.blocked')
                payload.chmod(0o600)
                os.link(payload, target, follow_symlinks=False)
            payload.unlink()
            if action == 'restore':
                # Exempt only this inert copy, and only from the background sweep.
                db.execute('INSERT OR REPLACE INTO restored VALUES(?,?)', (repr(revision(target)), target.name))
            db.execute('UPDATE history SET result=? WHERE id=?',
                       ('restored' if action == 'restore' else 'deleted', key))
            db.commit()
            folder.rmdir()
            return True

    def _checked_while_busy(self, db, selected):
        """Only reuse an unchanged clean result. A miss needs the engine lock."""
        if selected.is_relative_to(self.state):
            return 'blocked'
        before = revision(selected)
        if not before:
            return 'changed'
        _, _, generation = definitions(self.database, self.scanner)
        if not generation:
            return None
        # Check both tables in one snapshot while the other scanner can write.
        hit = db.execute("""SELECT 1 FROM checks WHERE token=? AND result='clean'
                            AND NOT EXISTS (SELECT 1 FROM denied WHERE token=?)""",
                         (check_token(generation, before), repr(before))).fetchone()
        if not hit:
            return None
        state, _, latest = definitions(self.database, self.scanner)
        if revision(selected) != before:
            return 'changed'
        if generation != latest:
            return None
        return 'clean' if state == 'current' else state

    def scan(self, selected=None):
        """Scan one reviewed path or the next batch in Downloads. Never launch anything."""
        with closing(self.connect()) as db, (self.state / 'scan.lock').open('a') as lock:
            # One signature database in memory per user, even during concurrent launches.
            deadline = time.monotonic() + 125
            checked = False
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if selected is None or time.monotonic() >= deadline:
                        return 'busy'
                    if not checked:
                        result = self._checked_while_busy(db, selected)
                        if result is not None:
                            return result
                        checked = True
                    time.sleep(.2)
            return self._scan(db, selected)

    def _scan(self, db, selected):
        # A previous detection must not become an overridable warning if definitions
        # disappear or a new engine fails. Only a successful rescan clears it.
        denied = False
        if selected is not None:
            if selected.is_relative_to(self.state):
                return 'blocked'
            current = revision(selected)
            if not current:
                return 'changed'
            denied = db.execute('SELECT 1 FROM denied WHERE token=?', (repr(current),)).fetchone() is not None
        state, _, generation = definitions(self.database, self.scanner)
        if not generation:
            return 'blocked' if denied else state
        with ExitStack() as stack:
            if selected is not None:
                files, limited = [(selected, current)], False
            else:
                if self.state.is_relative_to(self.downloads) or self.downloads.is_relative_to(self.state):
                    raise ValueError('Unsafe download directory')
                files, limited = candidates(self.downloads)
                for token, name in db.execute('SELECT token,name FROM restored'):
                    if repr(revision(self.downloads / name)) != token:
                        db.execute('DELETE FROM restored WHERE token=?', (token,))
                files.sort(key=lambda pair: pair[1][-1], reverse=True)
            batch = {}
            pending = incomplete = detections = 0
            failed = False
            for path, before, token, cached in cached_files(db, generation, files):
                if (selected is None and path.parent == self.downloads and path.name.endswith('.blocked')
                        and db.execute('SELECT 1 FROM restored WHERE token=? AND name=?',
                                       (repr(before), path.name)).fetchone()):
                    continue
                if cached is not None:
                    if selected is not None:
                        if denied:
                            return 'blocked'
                        return state if cached == 'clean' and state == 'stale' else cached
                    incomplete += cached != 'clean'
                    continue
                if before[2] > LIMIT or not before[2]:
                    if selected is not None:
                        return 'incomplete'
                    incomplete += 1
                    continue
                if len(batch) >= BATCH or selected is None and time.time_ns() - before[-1] < 3_000_000_000:
                    pending += 1
                    continue
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    stack.callback(os.close, fd)
                    if identity(os.fstat(fd)) != before or path.resolve() != path:
                        raise ValueError('File changed')
                except (OSError, ValueError):
                    if selected is not None:
                        return 'changed'
                    incomplete += 1
                    continue
                batch[fd] = (path, before, token)
            results = verdicts(self.scanner, self.database, batch) if batch else {}
            cleared, updates = [], []
            answer = 'error'
            for fd, (path, before, token) in batch.items():
                answer, signature = results.get(fd, ('error', ''))
                if revision(path) != before or identity(os.fstat(fd)) != before:
                    answer = 'changed'
                if answer == 'blocked':
                    answer = self.isolate(db, path, fd, before, signature)
                    detections += 1
                    if answer == 'blocked':
                        db.execute('INSERT OR IGNORE INTO denied VALUES(?)', (repr(before),))
                elif answer == 'clean':
                    cleared.append((repr(before),))
                elif denied:
                    return 'blocked'
                if answer in ('clean', 'incomplete', 'blocked'):
                    updates.append((token, answer, int(time.time())))
                failed |= answer == 'error'
                incomplete += answer in ('changed', 'incomplete', 'blocked', 'error')
            # Quarantine and denials are persisted immediately above. Publish successful
            # rescans and clear their previous denials in the same short transaction.
            if updates:
                with db:
                    db.execute('BEGIN')
                    db.executemany('INSERT OR REPLACE INTO checks VALUES(?,?,?)', updates)
                    db.executemany('DELETE FROM denied WHERE token=?', cleared)
            if selected is not None:
                return state if answer == 'clean' and state == 'stale' else answer
            db.execute('DELETE FROM checks WHERE timestamp < ?', (int(time.time()) - 7 * 86400,))
            db.execute("""DELETE FROM history WHERE result!='quarantined' AND id NOT IN
                          (SELECT id FROM history ORDER BY timestamp DESC LIMIT 100)""")
            db.execute('INSERT OR REPLACE INTO sweep VALUES(1,?,?,?,?)',
                       (int(time.time() * 1000), 'error' if failed else 'limited' if limited else 'active', pending, incomplete))
            return 'detected' if detections else 'error' if failed else state
