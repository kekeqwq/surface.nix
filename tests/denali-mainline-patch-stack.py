#!/usr/bin/env python3
"""Replay the daily kernel's ordered patch list on only the affected source files."""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def targets(patches, cwd):
    paths = set()
    for patch in patches:
        # Refuse malformed hunks even if GNU patch would accept them at EOF.
        stats = subprocess.check_output(['git', 'apply', '--numstat', '-z', patch], cwd=cwd)
        if not stats:
            raise ValueError(f'empty patch: {patch}')
        for entry in stats.rstrip(b'\0').split(b'\0'):
            _, _, name = entry.decode().split('\t', 2)
            path = Path(name)
            if path.is_absolute() or '..' in path.parts or str(path) != name or not path.parts:
                raise ValueError(f'unexpected path in {patch}: {name!r}')
            paths.add(path)
    return sorted(paths, key=str)


def replay(source, patches, files, root, command):
    root.mkdir()
    for name in files:
        src = source / name
        if src.is_file():
            if src.is_symlink() or not src.resolve().is_relative_to(source):
                raise ValueError(f'not a regular kernel input: {name}')
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, root / name)
    for patch in patches:
        with patch.open('rb') as stream:
            subprocess.run(command, cwd=root, stdin=stream, stdout=sys.stderr, check=True)
    actual = {p.relative_to(root) for p in root.rglob('*') if p.is_file()}
    if actual != set(files):
        raise ValueError(f'missing or unexpected patch outputs: {actual ^ set(files)}')
    return {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('patches', nargs='+', type=Path)
    args = parser.parse_args()
    patches = [p.resolve(strict=True) for p in args.patches]
    source = args.source.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        files = targets(patches, work)
        gnu = replay(source, patches, files, work / 'gnu',
                     ['patch', '--batch', '--forward', '--fuzz=0', '--no-backup-if-mismatch', '-p1'])
        git = replay(source, patches, files, work / 'git', ['git', 'apply', '--whitespace=nowarn', '-p1', '-'])
        if gnu != git:
            raise ValueError(f'GNU patch and git apply differ: {[f for f in files if gnu[f] != git[f]]}')
    print(f'{len(patches)} patches, {len(files)} identical postimages', file=sys.stderr)
    for path, digest in gnu.items():
        print(f'{digest}  {path}')


if __name__ == '__main__':
    main()
