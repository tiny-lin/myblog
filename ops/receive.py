"""Root-owned SSH forced command. Run as the unprivileged blog publisher."""
import fcntl
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

BASE = Path('/data/apps/blog')
CURRENT = BASE / 'current'
RELEASES = BASE / 'releases'
LIMIT = 128 * 1024 * 1024
KEEP = 5


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unpack(data, stage):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        check(len(entries) <= 10000 and sum(e.file_size for e in entries) <= LIMIT, 'site too large')
        for entry in entries:
            path = entry.filename
            check(all(part and not part.startswith('.') for part in path.split('/')), 'invalid path')
            check('\\' not in path and path == entry.orig_filename, 'invalid file name')
            check(entry.compress_type == zipfile.ZIP_STORED and
                  stat.S_ISREG(entry.external_attr >> 16), 'regular stored files required')
            dest = stage / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as output:
                output.write(archive.read(entry))
    for name in ['index.html', 'css/main.css', 'js/boot.js']:
        check((stage / name).is_file() and (stage / name).stat().st_size > 0, 'missing ' + name)


def switch(target):
    temp = BASE / ('.switch-' + str(os.getpid()))
    temp.symlink_to(target)
    try:
        os.replace(temp, CURRENT)
    finally:
        temp.unlink(missing_ok=True)


def verify(target):
    for name, port, path in [('www.tinylin.com', 443, 'index.html'),
                             ('tinylin.com', 443, 'index.html'),
                             ('www.tinylin.com', 443, 'css/main.css'),
                             ('tinylin.com', 8080, 'index.html')]:
        scheme = 'https' if port == 443 else 'http'
        uri = '/' if path == 'index.html' else '/' + path
        actual = subprocess.check_output([
            '/usr/bin/curl', '-q', '--noproxy', '*', '-fsS', '--max-time', '6',
            '--resolve', f'{name}:{port}:127.0.0.1', '-A', 'Mozilla/5.0',
            f'{scheme}://{name}:{port}{uri}'
        ], stdin=subprocess.DEVNULL)
        check(actual == (target / path).read_bytes(), 'health check failed: ' + name + uri)


def publish(data, commit):
    with tempfile.TemporaryDirectory(dir=RELEASES, prefix='.build-') as tmp:
        stage = Path(tmp)
        unpack(data, stage)
        stage.chmod(0o755)
        release = RELEASES / f'{time.time_ns()}-{commit}'
        previous = CURRENT.resolve(strict=True)
        stage.rename(release)
        switch(release)
        try:
            verify(release)
        except BaseException:
            switch(previous)
            shutil.rmtree(release)
            verify(previous)
            raise
    print('Published and verified', commit, flush=True)
    old = sorted((p for p in RELEASES.iterdir()
                  if re.fullmatch(r'[0-9]+-[0-9a-f]{40}', p.name)
                  and not p.is_symlink() and p.is_dir()), reverse=True)
    for item in old[KEEP:]:
        if item != release and item != previous:
            shutil.rmtree(item)


def main():
    os.umask(0o022)
    signal.alarm(150)
    request = re.fullmatch(r'publish ([0-9a-f]{40}) ([0-9a-f]{64})',
                           os.environ.get('SSH_ORIGINAL_COMMAND', ''))
    check(request, 'only blog publication is allowed')
    commit, expected = request.groups()
    data = sys.stdin.buffer.read(LIMIT + 1)
    check(len(data) <= LIMIT and hashlib.sha256(data).hexdigest() == expected, 'bad archive')
    with (BASE / '.publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        signal.alarm(0)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        publish(data, commit)


if __name__ == '__main__':
    main()
