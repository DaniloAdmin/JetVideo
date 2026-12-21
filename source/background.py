"""Local startup settings and crash-only WATCH checkpoints. No credentials here."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys

from i18n import tr
from recovery_files import write_checkpoint
from publication_review import ReviewQueue


def _read(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _owner():
    identity = [os.getenv('COMPUTERNAME', ''), str(Path.home()), str(Path(sys.executable).resolve())]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def preferences(home):
    data = _read(home / 'background.json')
    if data.get('owner') != _owner():
        return {}
    return {k: data.get(k) is True for k in ('tray', 'resume')}


def configure(home, tray, resume):
    write_checkpoint(home / 'background.json', dict(owner=_owner(), tray=bool(tray), resume=bool(resume)))


def _signature(profile):
    config = _read(profile.root / 'config.json')
    if not config or not (profile.root / 'state.json').is_file():
        return None
    keys = ('buffer_id','pfm_privacy','target_tiktok_channel_id', 'target_tiktok_channel', 'buffer_organization_id',
            'buffer_organization_name', 'videos_folder', 'scheduled_folder', 'posted_folder')
    return hashlib.sha256(json.dumps([str(profile.root), *[config.get(key) for key in keys]]).encode()).hexdigest()


class WatchRecovery:
    """Called only while holding the workspace lock. Persist the exact active set."""
    def __init__(self, home, store):
        self.home = home
        self.store = store
        self.path = home / 'watch-session.json'

    def save(self, ids):
        if not ids or not preferences(self.home).get('resume'):
            self.path.unlink(missing_ok=True)
            return
        selected = {pid: _signature(self.store.get(pid)) for pid in ids}
        write_checkpoint(self.path, dict(owner=_owner(), workspace=str(self.store.workspace),
                                         review=ReviewQueue(self.store.workspace).enabled(), profiles=selected))

    def restore(self):
        saved = _read(self.path)
        rows = saved.get('profiles')
        if (not preferences(self.home).get('resume') or saved.get('owner') != _owner()
                or saved.get('workspace') != str(self.store.workspace) or not isinstance(rows, dict)
                or not (self.store.workspace / '.env').is_file()
                or saved.get('review') is not ReviewQueue(self.store.workspace).enabled()):
            return []
        restored = []
        for p in self.store.list(active_only=True):
            if rows.get(p.id) and rows[p.id] == _signature(p):
                history = _read(p.root / 'state.json').get('items')
                if isinstance(history, dict) and all(isinstance(item, dict) for item in history.values()):
                    restored.append(p.id)
        return restored


RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'


def startup_command():
    return f'"{Path(sys.executable).resolve()}" --windows-startup'


def _read_run():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, 'JetVideo Next')[0]
    except FileNotFoundError:
        return None


def startup_enabled():
    return sys.platform == 'win32' and _read_run() == startup_command()


def set_startup(enabled):
    import winreg
    if not getattr(sys, 'frozen', False):
        raise ValueError(tr('Автозапуск доступен в JetVideo Next.exe.'))
    current = _read_run()
    if current and current != startup_command():
        raise ValueError(tr('В автозагрузке уже есть другая копия JetVideo. Отключи её в той версии.'))
    if enabled and len(startup_command()) > 260:
        raise ValueError(tr('Путь к JetVideo слишком длинный для автозагрузки.'))
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, 'JetVideo Next', 0, winreg.REG_SZ, startup_command())
        elif current:
            winreg.DeleteValue(key, 'JetVideo Next')
