#!/usr/bin/python3 -I
"""Publish a ZIP to a versioned directory selected by YAML."""
import json
import pwd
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

import yaml

LIMIT = 128 * 1024 * 1024
RELEASE = re.compile(r'[0-9]{16,20}-[0-9a-f]{40}')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unpack(data, root):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        require(0 < len(entries) <= 10000 and sum(e.file_size for e in entries) <= LIMIT,
                'Empty or oversized ZIP')
        count = 0
        for e in entries:
            name = e.filename.rstrip('/') if e.is_dir() else e.filename
            parts = name.split('/')
            require(e.orig_filename == e.filename and '\\' not in name and
                    all(p and not p.startswith('.') for p in parts),
                    'Invalid ZIP path')
            kind = stat.S_IFMT(e.external_attr >> 16)
            require(kind in (0, stat.S_IFDIR if e.is_dir() else stat.S_IFREG),
                    'Links and special files are not supported')
            require(e.compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                    and not e.flag_bits & 1, 'Unsupported compression or encryption')
            dest = root / name
            if name == 'deploy.yml':
                require(not e.is_dir(), 'Invalid manifest')
                continue
            require(parts[0] != 'deploy.yml', 'Reserved path')
            if e.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(e) as src, dest.open('xb') as out:
                shutil.copyfileobj(src, out)
            dest.chmod(0o644)
            count += 1
        require(count > 0, 'No files to publish')


def link(target, directory):
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='.switch-') as tmp:
        path = Path(tmp) / 'link'
        path.symlink_to(directory)
        os.replace(path, target)


def hook(script, target, release, previous, sha):
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(Path.home()),
               LANG='C.UTF-8', DEPLOY_DIR=str(target), RELEASE_DIR=str(release),
               PREVIOUS_DIR=str(previous or ''), DEPLOY_SHA=sha)
    proc = subprocess.Popen(['/bin/bash', '-euo', 'pipefail', '--', str(script)],
                            env=env, cwd=release, start_new_session=True,
                            stdin=subprocess.DEVNULL)
    try:
        code = proc.wait(timeout=120)
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        raise
    require(code == 0, 'post_deploy failed: %s (exit %d)' % (script.stem, code))
    print('post_deploy OK', script.stem, flush=True)


def publish(target, data, sha, scripts, required_files):
    parent = target.parent
    require(parent.resolve() == parent and parent.stat().st_uid == os.getuid(),
            'Project directory must be owned by the publishing user')
    name = 'releases' if target.name == 'current' else '.' + target.name + '-releases'
    releases = parent / name
    releases.mkdir(exist_ok=True)
    require(not releases.is_symlink() and releases.stat().st_uid == os.getuid(),
            'Invalid releases path')
    with (parent / '.publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        require(not target.exists() or target.is_symlink(), 'Refusing to overwrite an existing directory')
        previous = target.resolve(strict=True) if target.is_symlink() else None
        with tempfile.TemporaryDirectory(dir=releases, prefix='.build-') as tmp:
            stage = Path(tmp)
            unpack(data, stage)
            for name in required_files:
                require((stage / name).is_file() and (stage / name).stat().st_size, 'Missing ' + name)
            stage.chmod(0o755)
            release = releases / f'{time.time_ns()}-{sha}'
            stage.rename(release)
        try:
            link(target, release)
            for script in scripts:
                hook(script, target, release, previous, sha)
        except BaseException:
            if target.is_symlink() and os.readlink(target) == str(release):
                if previous:
                    link(target, previous)
                else:
                    target.unlink()
            shutil.rmtree(release)
            print('Publication failed; previous target restored', file=sys.stderr)
            raise
        print('Published', sha, 'to', target, flush=True)
        old = sorted((p for p in releases.iterdir() if RELEASE.fullmatch(p.name)
                      and not p.is_symlink() and p.is_dir()), reverse=True)
        for p in old[5:]:
            if p != release and p != previous:
                shutil.rmtree(p)


class Manifest(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError('YAML aliases are not supported')
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        require(len(result) == len(node.value), 'Duplicate YAML key')
        return result


def plan(data, policy, directory):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        matches = [e for e in archive.infolist() if e.filename == 'deploy.yml']
        require(len(matches) == 1 and matches[0].file_size <= 4096,
                'Expected one deploy.yml at the ZIP root (max 4 KiB)')
        require(matches[0].compress_type in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED)
                and not matches[0].flag_bits & 1, 'Unsupported manifest compression')
        cfg = yaml.load(archive.read(matches[0]), Loader=Manifest)
    require(isinstance(cfg, dict) and set(cfg) <= {'target', 'post_deploy'},
            'Use target and optional post_deploy')
    target = cfg.get('target')
    require(isinstance(target, str) and target in policy['targets']
            and Path(target).is_absolute() and '..' not in Path(target).parts,
            'Target not allowed')
    hooks = cfg.get('post_deploy', [])
    require(isinstance(hooks, list) and len(hooks) <= len(policy['hooks'])
            and all(isinstance(h, str) and re.fullmatch(r'[a-zA-Z0-9_-]+', h)
                    and h in policy['hooks'] for h in hooks)
            and len(set(hooks)) == len(hooks), 'Hook not allowed')
    require(set(policy.get('required_hooks', [])) <= set(hooks), 'Missing required hook')
    return Path(target), [directory / (h + '.sh') for h in hooks]


def trusted(path):
    for p in (path, *path.parents):
        info = p.lstat()
        require(not stat.S_ISLNK(info.st_mode) and info.st_uid == 0
                and not info.st_mode & 0o022, 'Untrusted server policy')
    require(path.is_file(), 'Server file missing')


def main():
    os.umask(0o022)
    require(os.geteuid() != 0, 'Use the project deployment account')
    directory = Path('/etc/deploy') / pwd.getpwuid(os.geteuid()).pw_name
    policy_file = directory / 'policy.json'
    trusted(policy_file)
    policy = json.loads(policy_file.read_text())
    signal.alarm(300)
    if len(sys.argv) == 1:
        match = re.fullmatch(r'publish ([0-9a-f]{40}) ([0-9a-f]{64})',
                             os.environ.get('SSH_ORIGINAL_COMMAND', ''))
        require(match, 'Only verified publish requests are supported')
        data = sys.stdin.buffer.read(LIMIT + 1)
        sha, expected = match.groups()
        require(hashlib.sha256(data).hexdigest() == expected, 'ZIP digest mismatch')
    else:
        require(len(sys.argv) == 2 and 'SSH_ORIGINAL_COMMAND' not in os.environ,
                'Usage: deploy site.zip')
        with open(sys.argv[1], 'rb') as f:
            data = f.read(LIMIT + 1)
        sha = hashlib.sha256(data).hexdigest()[:40]
    require(len(data) <= LIMIT, 'ZIP exceeds 128 MiB')
    target, scripts = plan(data, policy, directory)
    for script in scripts:
        trusted(script)
    signal.alarm(0)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    publish(target, data, sha, scripts, policy.get('required_files', []))


if __name__ == '__main__':
    try:
        main()
    except yaml.YAMLError:
        sys.exit('deploy: invalid deploy.yml')
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        sys.exit('deploy: ' + str(exc))
