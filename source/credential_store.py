from __future__ import annotations

import base64
import binascii
import ctypes
from ctypes import wintypes
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values

from i18n import tr
from process_lock import exclusive_workspace


WINDOWS_PROTECTION = os.name == 'nt'
SECRET_KEYS = {'ZERNIO_API_KEY', 'POSTFORME_API_KEY', 'BUFFER_API_KEY', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'ACRCLOUD_TOKEN'}
ENV_HEADER = b'# JetVideo DPAPI v1\n'
TIKTOK_PREFIX = 'dpapi:v1:'


class CredentialError(ValueError):
    pass


class LockedCredentials(CredentialError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.c_void_p)]


def _dpapi(data: bytes, *, decrypt: bool) -> bytes:
    if not WINDOWS_PROTECTION:
        raise OSError('Windows DPAPI is unavailable')
    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    operation = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    operation.argtypes = (ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob))
    operation.restype = wintypes.BOOL
    buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.addressof(buffer))
    result = _DataBlob()
    local_free = ctypes.WinDLL('kernel32').LocalFree
    local_free.argtypes = (ctypes.c_void_p,)
    local_free.restype = ctypes.c_void_p
    try:
        # CRYPTPROTECT_UI_FORBIDDEN. The default scope is the current Windows user.
        if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        ctypes.memset(buffer, 0, ctypes.sizeof(buffer))
        if result.pbData:
            ctypes.memset(result.pbData, 0, result.cbData)
            local_free(result.pbData)


def _seal(data: bytes) -> bytes:
    try:
        return base64.b64encode(_dpapi(data, decrypt=False))
    except OSError:
        raise CredentialError(tr('Windows не смогла зашифровать ключи. Файл настроек не изменён.')) from None


def _unseal(data: bytes) -> str:
    try:
        return _dpapi(base64.b64decode(data, validate=True), decrypt=True).decode('utf-8-sig')
    except (OSError, UnicodeError, binascii.Error):
        raise LockedCredentials(tr('Не удалось открыть защищённые ключи. Войди под прежней учётной записью Windows или введи ключи заново.')) from None


def _read_env_file(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b''
    except OSError:
        raise CredentialError(tr('Не удалось прочитать файл ключей.')) from None


def _read_env_values(raw: bytes) -> dict[str, str]:
    try:
        text = _unseal(raw.removeprefix(ENV_HEADER).strip()) if raw.startswith(ENV_HEADER) else raw.decode('utf-8-sig')
    except UnicodeError:
        raise CredentialError(tr('Не удалось прочитать файл ключей.')) from None
    values = dotenv_values(stream=StringIO(text), interpolate=False)
    return {key: value or '' for key, value in values.items()}


def _atomic_write(path: Path, data: bytes) -> None:
    stream = NamedTemporaryFile(mode='wb', dir=path.parent, prefix=f'{path.name}-', suffix='.tmp', delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def load_env(path: Path) -> dict[str, str]:
    return _read_env_values(_read_env_file(path))


def buffer_names(values):
    names = {'main': 'Основной Buffer'}
    for key, name in values.items():
        if key.startswith('JV_BUFFER_NAME_'):
            names[key.removeprefix('JV_BUFFER_NAME_')] = name
    return names


def buffer_key(values, connection='main'):
    if connection not in buffer_names(values):
        raise CredentialError('Подключение Buffer отсутствует. Проверь параметры аккаунта.')
    key = 'BUFFER_API_KEY' if connection == 'main' else 'JV_BUFFER_KEY_' + connection
    return values.get(key, '').strip()


def write_env(path: Path, values: dict[str, str]) -> None:
    lines = []
    for key, value in values.items():
        value = value.replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r').replace('\n', '\\n')
        lines.append(f'{key}="{value}"')
    raw = ('\n'.join(lines) + '\n').encode('utf-8')
    _atomic_write(path, ENV_HEADER + _seal(raw) + b'\n' if WINDOWS_PROTECTION else raw)


def protect_legacy_env(path: Path) -> None:
    if not WINDOWS_PROTECTION:
        return
    original = _read_env_file(path)
    if not original or original.startswith(ENV_HEADER):
        return
    if not any(_read_env_values(original).get(key) for key in SECRET_KEYS):
        return
    with exclusive_workspace(path.parent):
        if _read_env_file(path) == original:
            _atomic_write(path, ENV_HEADER + _seal(original) + b'\n')


def load_tiktok_settings(path: Path) -> dict:
    original = path.read_bytes()
    settings = json.loads(original.decode('utf-8-sig'))
    key = settings['backend_access_key']
    if not isinstance(key, str):
        raise CredentialError(tr('Проверь настройки авторизации TikTok.'))
    if key.startswith(TIKTOK_PREFIX):
        settings['backend_access_key'] = _unseal(key.removeprefix(TIKTOK_PREFIX).encode('utf-8'))
    elif WINDOWS_PROTECTION and key:
        with exclusive_workspace(path.parent):
            if path.read_bytes() == original:
                encrypted = dict(settings, backend_access_key=TIKTOK_PREFIX + _seal(key.encode('utf-8')).decode('ascii'))
                _atomic_write(path, (json.dumps(encrypted, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return settings
