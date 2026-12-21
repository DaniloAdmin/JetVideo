"""Only install versioned update bundles from the project's public stable releases."""
import ctypes
import ssl
import certifi
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from app_info import EXE_NAME, VERSION
from process_lock import exclusive_workspace, WorkspaceBusy

REPO = 'DaniloAdmin/JetVideo'
LATEST = f'https://api.github.com/repos/{REPO}/releases/latest'
DOWNLOAD = f'https://github.com/{REPO}/releases/download'
LIMIT = 256 * 1024**2
PREFIX = '.jetvideo-update-'

def version(s):
    m = re.fullmatch(r'(\d{1,5})\.(\d{1,5})\.(\d{1,5})(-dev)?', s)
    if not m:
        raise ValueError('Неизвестный формат версии.')
    return (*map(int, m.groups()[:3]), not m[4])

def filename(v):
    return f'JetVideo-Next-{v}-update-x64.zip'

def candidate(release, current):
    tag = release['tag_name']
    if release.get('draft') or release.get('prerelease') or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        return None
    v = tag[1:]
    if version(v) <= version(current):
        return None
    asset = next((a for a in release['assets'] if a['name'] == filename(v)), None)
    if not asset:
        return dict(version=v, manual=True)
    digest = asset.get('digest') or ''
    if not re.fullmatch('sha256:[a-f0-9]{64}', digest) or not 0 < asset['size'] <= LIMIT:
        raise ValueError('Не удалось проверить данные пакета. Установка заблокирована.')
    return dict(version=v, digest=digest[7:], size=asset['size'])

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent':'JetVideo-Next-Updater'})
    response = urllib.request.urlopen(req, timeout=20, context=ssl.create_default_context(cafile=certifi.where()))
    if not response.url.startswith('https://'):
        response.close()
        raise ValueError('Небезопасное соединение.')
    return response

def unpack(stream, info, stage, progress):
    path = stage/'package.zip'
    digest = hashlib.sha256()
    count = 0
    with path.open('xb') as f:
        while block := stream.read(256*1024):
            count += len(block)
            if count > info['size']:
                raise ValueError('Неверный размер обновления.')
            f.write(block)
            digest.update(block)
            progress(max(1, min(99, count*100//info['size'])))
    if count != info['size'] or digest.hexdigest() != info['digest']:
        raise ValueError('Проверка SHA-256 не пройдена. Скачай обновление ещё раз.')
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if (EXE_NAME not in names or len(names) != len(set(names))
                or sum(x.file_size for x in z.infolist()) > LIMIT
                or any(n != EXE_NAME and not re.fullmatch(r'tools/balls/[0-9]{2}\.mp4', n) for n in names)):
            raise ValueError('Неверный состав пакета обновления.')
        for name in names:
            dst = stage/'new'/name
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as src, dst.open('xb') as out:
                shutil.copyfileobj(src, out)
    path.unlink()

def replace_files(root, stage):
    fresh = stage/'new'
    files = sorted(fresh.rglob('*.mp4')) + [fresh/EXE_NAME]
    done = []
    try:
        for src in files:
            rel = src.relative_to(fresh)
            dst, backup = root/rel, stage/'old'/rel
            if dst.resolve() != dst:
                raise OSError('Путь обновления перенаправлен.')
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, backup)
            for attempt in range(60):
                try:
                    os.replace(src, dst)
                    break
                except PermissionError:
                    if attempt == 59:
                        raise
                    time.sleep(.25)
            done.append((dst, backup))
    except Exception:
        for dst, backup in reversed(done):
            if backup.exists():
                os.replace(backup, dst)
            else:
                dst.unlink()
        raise

def run_exe(path, *args):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
    return subprocess.Popen([str(path), *args], cwd=path.parent, env=env)

def apply():
    stage = Path(sys.executable).resolve().parent
    if not stage.name.startswith(PREFIX) or not (stage/'new'/EXE_NAME).is_file():
        return
    root = stage.parent
    try:
        for attempt in range(120):
            try:
                with exclusive_workspace(root/'JetVideo Data'/'next-instance'):
                    replace_files(root, stage)
                break
            except WorkspaceBusy:
                if attempt == 119:
                    raise
                time.sleep(.25)
        run_exe(root/EXE_NAME, '--updated', stage.name)
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, 'Не удалось завершить обновление. Открой JetVideo снова.\n'+str(exc), 'JetVideo Next', 16)

def cleanup(root, name):
    if not re.fullmatch(re.escape(PREFIX)+r'[a-z0-9_]{8}', name):
        return
    stage = root/name
    if stage.resolve() != stage or not (stage/'helper.exe').is_file():
        return
    for _ in range(30):
        try:
            shutil.rmtree(stage)
            return
        except OSError:
            time.sleep(.5)

class Updates:
    def __init__(self, root):
        self.root = root
        self.lock = threading.Lock()
        self.info = None
        self.stage = None
        self.percent = 0
        self.restart = False

    def check(self):
        with self.lock:
            if not self.stage:
                with fetch(LATEST) as r:
                    self.info = candidate(json.loads(r.read(2**20)), VERSION)
            return dict(current=VERSION, latest=self.info, ready=bool(self.stage))

    def download(self):
        if not getattr(sys,'frozen',False) or Path(sys.executable).name != EXE_NAME:
            raise ValueError('Для установки запусти JetVideo Next.exe.')
        with self.lock:
            if self.stage:
                return True
            a = self.info
            if not a or a.get('manual'):
                raise ValueError('Сначала проверь обновления.')
            d = Path(tempfile.mkdtemp(prefix=PREFIX, dir=self.root))
            self.percent = 1
            try:
                v = a['version']
                with fetch(f'{DOWNLOAD}/v{v}/{filename(v)}') as r:
                    unpack(r, a, d, lambda n: setattr(self,'percent',n))
                shutil.copyfile(sys.executable, d/'helper.exe')
                self.stage = d
                self.percent = 100
                return True
            except Exception:
                self.percent = 0
                shutil.rmtree(d, ignore_errors=True)
                raise

    def finish(self):
        if self.stage:
            if self.restart:
                run_exe(self.stage/'helper.exe', '--apply-update')
            else:
                shutil.rmtree(self.stage, ignore_errors=True)



