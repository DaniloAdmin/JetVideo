from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import tempfile


def file_identity(path: Path) -> dict:
    path = Path(path).resolve()
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
            'dev': stat.st_dev, 'ino': stat.st_ino}


def sync_file(path: Path) -> None:
    with Path(path).open('r+b') as stream:
        os.fsync(stream.fileno())


def _windows_move(source: Path, destination: Path, *, replace: bool) -> None:
    move = ctypes.WinDLL('kernel32', use_last_error=True).MoveFileExW
    move.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    move.restype = ctypes.c_int
    if not move(str(source), str(destination), 0x8 | int(replace)):
        raise ctypes.WinError(ctypes.get_last_error())


def _sync_parent(path: Path) -> None:
    parent = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


def publish_checkpoint_output(staged: Path, destination: Path) -> None:
    sync_file(staged)
    if os.name == 'nt':
        _windows_move(staged, destination, replace=False)
    else:
        os.link(staged, destination)
        _sync_parent(destination)


def write_checkpoint(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(data, stream, ensure_ascii=False, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == 'nt':
            _windows_move(temp, path, replace=True)
        else:
            temp.replace(path)
            _sync_parent(path)
    finally:
        temp.unlink(missing_ok=True)
