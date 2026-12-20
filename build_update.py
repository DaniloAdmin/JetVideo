"""Run after building the release executable. Never package user data."""
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root/'source'))
from updater import EXE_NAME, VERSION, filename, LIMIT

def build():
    output = root/'dist'/filename(VERSION)
    output.parent.mkdir(exist_ok=True)
    files = [root/EXE_NAME, *sorted((root/'tools/balls').glob('[0-9][0-9].mp4'))]
    if len(files) < 2 or sum(p.stat().st_size for p in files) > LIMIT:
        raise RuntimeError('Check executable and bundled loops')
    tmp = output.with_suffix('.tmp')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED) as z:
        for p in files:
            z.write(p, p.relative_to(root).as_posix())
    if tmp.stat().st_size > LIMIT:
        raise RuntimeError('Bundle too large')
    tmp.replace(output)
    print(output, output.stat().st_size)

if __name__ == '__main__':
    build()
