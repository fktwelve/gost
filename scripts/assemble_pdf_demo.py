"""Reassemble an offline deploy folder with the separate PDF demo entrypoint.

This never uploads anything or changes a live site. The duplicate runtime
is stored once in the handoff ZIP and copied for a self-contained folder.
"""
import argparse
from pathlib import Path
import shutil
from .audit_release import DISTRIBUTION, verify_contents

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT/'dist-pdf-demo'
SHARED = ROOT/'dist'
REQUIRED = (
    'index.html',
    'runtime-0.27.0/pyodide.mjs',
    'runtime-0.27.0/pyodide.asm.wasm',
    'runtime-0.27.0/python_stdlib.zip',
    'runtime-0.27.0/pyodide-lock.json',
    'licenses/NOTICE.txt',
)

def inventory():
    selected={}
    for root,dirs in ((ASSET,('assets',)),(SHARED,('runtime-0.27.0','licenses'))):
        files=[f for d in dirs for f in (root/d).rglob('*') if f.is_file() or f.is_symlink()]
        if root==ASSET:files.append(ASSET/'index.html')
        for f in files:
            key=f.relative_to(root).as_posix()
            if f.is_symlink() or root not in f.resolve().parents or not DISTRIBUTION.fullmatch(key):
                raise ValueError(f'Некорректный элемент сборки: {key}')
            if f.suffix not in ('.wasm','.zip'):
                verify_contents(key,f.read_bytes())
            selected[key]=f
    if not all(key in selected for key in REQUIRED) or not any(k.startswith('assets/') for k in selected):
        raise ValueError('Не найдены все компоненты сборки. Распакуйте весь архив.')
    return selected

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,nargs='?',default=Path('deploy-pdf-demo'))
    a=p.parse_args()
    try:
        selected=inventory()
        a.folder.mkdir()
    except (ValueError,OSError) as exc:
        p.exit(2, f'Не удалось подготовить новую папку: {exc}\n')
    try:
        for name,f in selected.items():
            dest=a.folder/name;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
    except OSError:
        # Keep existing user files untouched; only remove files created by us.
        for name in selected:
            (a.folder/name).unlink(missing_ok=True)
        for folder in sorted((p for p in a.folder.rglob('*') if p.is_dir()),reverse=True):
            try:folder.rmdir()
            except OSError:pass
        try:a.folder.rmdir()
        except OSError:pass
        p.exit(2,'Не удалось подготовить все файлы. Ничего не опубликовано.\n')
    print(f'Готовая папка для локальной проверки: {a.folder}. Ничего не опубликовано.')

if __name__=='__main__':main()
