"""Pinned source checkout and feed installation."""
import shutil
import re
from pathlib import Path
from scripts.fwlib import ROOT, BuildError, locked_repos, run, safe_path

def local_packages():
    for parent in ['local-packages', 'themes/packages']:
        for directory in sorted((ROOT/parent).iterdir()):
            if directory.is_dir() and (directory/'Makefile').exists():
                yield directory

def validate_local_packages():
    # Pinned include/scan.mk greps each Makefile before evaluating its includes.
    for directory in local_packages():
        makefile = directory/'Makefile'
        if not re.search(r'call (Build/DefaultTargets|BuildPackage|KernelPackage)', makefile.read_text()):
            raise BuildError('Local package is invisible to OpenWrt package discovery: '+str(makefile)+
                             '; LuCI packages need the "# call BuildPackage - OpenWrt buildroot signature" marker')

def prepare_source(work):
    lock, feeds = locked_repos()
    src = work/'source'
    if src.exists():
        raise BuildError('Source already exists; use a fresh --work directory')
    work.mkdir(parents=True, exist_ok=True)
    run(['git', 'init', src])
    run(['git', 'remote', 'add', 'origin', lock['url']], src)
    run(['git', 'fetch', '--depth=1', 'origin', lock['commit']], src)
    run(['git', 'checkout', '--detach', 'FETCH_HEAD'], src)
    (work/'downloads').mkdir(exist_ok=True)
    # Copy project-owned prebuilt archives before make download checks its hashes.
    vendor = ROOT/'vendor'
    if vendor.is_dir():
        for artifact in sorted(vendor.rglob('*')):
            if artifact.is_file():
                shutil.copy2(artifact, work/'downloads'/artifact.name)
    (src/'dl').symlink_to(work/'downloads', target_is_directory=True)
    from scripts.build_accel import bind_go_cache
    bind_go_cache(src, work)
    if run(['git', 'rev-parse', 'HEAD'], src, True) != lock['commit']:
        raise BuildError('Source commit mismatch')
    (src/'feeds.conf').write_text(''.join('src-git {name} {url}^{commit}\n'.format(**f) for f in feeds))
    run(['./scripts/feeds', 'update', '-a'], src)
    for f in feeds:
        path = safe_path(src/'feeds', f['name'])
        if run(['git', 'rev-parse', 'HEAD'], path, True) != f['commit']:
            raise BuildError('Feed commit mismatch: '+f['name'])
    run(['./scripts/feeds', 'install', '-a'], src)
    return src

def apply_patches(src, p):
    targets = [(src, ROOT/'patches/common'), (src, ROOT/'patches'/p['name'])]
    _, feeds = locked_repos()
    for feed in feeds:
        directory = ROOT/'patches/feeds'/feed['name']
        for series_dir in (directory, directory/p['name']):
            if (series_dir/'series').exists():
                target = safe_path(src/'feeds', feed['name'])
                if not target.is_dir():
                    raise BuildError('Missing pinned feed patch target: '+feed['name'])
                targets.append((target, series_dir))
    for target, directory in targets:
        series = directory/'series'
        if not series.exists():
            continue
        for name in series.read_text().splitlines():
            name = name.split('#', 1)[0].strip()
            if not name:
                continue
            patch = safe_path(directory, name)
            run(['git', 'apply', '--check', patch], target)
            run(['git', 'apply', patch], target)

def install_files(src, p):
    from scripts.fwlib import scan_tree
    for directory in p['overlays']:
        overlay = ROOT/directory
        scan_tree(overlay)
        shutil.copytree(overlay, src/'files', dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('.gitkeep'))
    for directory in local_packages():
        dest = src/'package/custom'/directory.name
        if dest.exists():
            raise BuildError('Duplicate local package: '+directory.name)
        shutil.copytree(directory, dest)
