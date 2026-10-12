#!/usr/bin/env python3
"""Verify an immutable Release payload, then restore missing files only.

Uses only the Python standard library. Run with the research service stopped.
Existing different files are never replaced; ongoing market updates require a
separate reviewed version switch, not this first-install helper.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import uuid
import zipfile


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def relative(value):
    if not isinstance(value, str) or not value or '\\' in value or ':' in value:
        raise ValueError('Unsafe archive path')
    parts = value.split('/')
    if any(x in ('', '.', '..', '.git') or x.lower() == '.git' for x in parts):
        raise ValueError('Unsafe archive path: ' + value)
    p = PurePosixPath(value)
    if p.is_absolute():
        raise ValueError('Absolute archive path')
    return p


def target_path(root, name):
    rel = relative(name)
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError('Symlink in target: ' + name)
    if not cursor.resolve().is_relative_to(root):
        raise ValueError('Target escapes root')
    return cursor


def restore(root, manifest_path, assets_dir, verify_only=False, kind="market"):
    if kind not in ("market", "research"):
        raise ValueError("Explicit market/research payload kind required")
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError('Root must be an existing real directory')
    root = root.resolve()
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8-sig'))
    if manifest.get('schema') != 'migration-assets/v1' or manifest.get('scope') != 'tianqin-only':
        raise ValueError('Unexpected manifest schema or scope')
    tracked_run = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'],
                                 check=True, stdout=subprocess.PIPE)
    tracked = {p.decode('utf-8') for p in tracked_run.stdout.split(b'\0') if p}
    # Ensure --root is this checkout root, not a subdirectory of another repo.
    top = subprocess.check_output(['git', '-C', str(root), 'rev-parse', '--show-toplevel'], text=True).strip()
    if Path(top).resolve() != root:
        raise ValueError('Root must be the Git checkout root')
    files = manifest['files']
    assets = manifest['assets']
    def destination_name(name):
        relative(name)
        if kind == 'market':
            mapped = name.removeprefix('market-data/')
            if not mapped.startswith(('raw/tianqin/', 'curated/tianqin/')):
                raise ValueError('Not a Tianqin market member: ' + name)
            return mapped
        if not name.startswith('strategy-research-v2/'):
            raise ValueError('Not a research member: ' + name)
        return name
    if kind == 'market' and not (root / 'catalog/tianqin-index.json').is_file():
        raise ValueError('Market root must contain its Git catalog')
    if kind == 'research' and not (root / 'research-ui/server.py').is_file():
        raise ValueError('Research root must be the full source checkout')
    names = [destination_name(row['path']) for row in files]
    if len(names) != len(set(n.casefold() for n in names)):
        raise ValueError('Duplicate or case-colliding payload paths')
    asset_map = {row['name']: row for row in assets}
    if len(asset_map) != len(assets):
        raise ValueError('Duplicate asset names')
    tracked_folded = {n.casefold() for n in tracked}
    for row in files:
        name = destination_name(row['path'])
        relative(name)
        if name.casefold() in tracked_folded:
            raise ValueError('Release would overlap Git: ' + name)
        if not (name.startswith('strategy-research-v2/') or name.startswith('raw/tianqin/') or name.startswith('curated/tianqin/')):
            raise ValueError('Payload outside approved research/Tianqin roots: ' + name)
        if row['asset'] not in asset_map or int(row['bytes']) < 0:
            raise ValueError('Invalid file entry')
        dest = target_path(root, name)
        if dest.exists() and (not dest.is_file() or dest.stat().st_size != row['bytes'] or digest(dest) != row['sha256']):
            raise ValueError('Existing different file; preserved without changes: ' + name)
    checked = 0
    # Validate every asset and every decompressed member before any installation.
    for asset in assets:
        if len(relative(asset['name']).parts) != 1:
            raise ValueError('Asset name must be a basename')
        archive = Path(assets_dir) / asset['name']
        if archive.is_symlink() or archive.stat().st_size != asset['bytes'] or digest(archive) != asset['sha256']:
            raise ValueError('Asset size/hash mismatch: ' + asset['name'])
        expected = {r['path']: r for r in files if r['asset'] == asset['name']}
        with zipfile.ZipFile(archive) as z:
            members = z.infolist()
            if len(members) != len(expected) or {m.filename for m in members} != set(expected):
                raise ValueError('Archive members differ from manifest')
            for member in members:
                relative(member.filename)
                mode = member.external_attr >> 16
                if member.is_dir() or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)):
                    raise ValueError('Non-regular archive member')
                row = expected[member.filename]
                if member.file_size != row['bytes']:
                    raise ValueError('Expanded size mismatch')
                h = hashlib.sha256()
                with z.open(member) as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        h.update(chunk)
                if h.hexdigest() != row['sha256']:
                    raise ValueError('Member hash mismatch: ' + member.filename)
                checked += 1
    installed = 0
    if not verify_only:
        for asset in assets:
            with zipfile.ZipFile(Path(assets_dir) / asset['name']) as z:
                for row in (r for r in files if r['asset'] == asset['name']):
                    dest = target_path(root, destination_name(row['path']))
                    if dest.exists():
                        if digest(dest) != row['sha256']:
                            raise ValueError('Target changed during restore; stop service')
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    target_path(root, destination_name(row['path']))
                    temp = dest.with_name(dest.name + '.migration-' + uuid.uuid4().hex + '.tmp')
                    h = hashlib.sha256()
                    with z.open(row['path']) as src, temp.open('xb') as out:
                        for chunk in iter(lambda: src.read(1024 * 1024), b''):
                            out.write(chunk)
                            h.update(chunk)
                    if h.hexdigest() != row['sha256'] or dest.exists():
                        raise ValueError('Restore changed during copy; temporary file retained')
                    os.link(temp, dest)  # Atomic creation; fails if another writer created the target.
                    temp.unlink()
                    installed += 1
    return {'verified_files': checked, 'installed_files': installed, 'verify_only': verify_only}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--kind', choices=('market', 'research'), required=True)
    args = parser.parse_args()
    print(json.dumps(restore(args.root, args.manifest, args.assets, args.verify_only, args.kind), ensure_ascii=False))
