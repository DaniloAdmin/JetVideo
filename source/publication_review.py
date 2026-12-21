from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Callable

from i18n import tr
from media_files import VIDEO_EXTS


class ReviewError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReviewItem:
    id: str
    profile_id: str
    part: int
    filename: str
    fingerprint: str
    channel_id: str
    channel: str
    timezone: str
    due_at: datetime
    caption: str


@dataclass(frozen=True)
class ApprovalRequest:
    profile_id: str
    item_id: str
    caption: str
    due_at: datetime
    callback: Callable[[str | None], None]
    consent: dict | None = None


def validate_review_fields(caption: str, due_at: datetime) -> tuple[str, datetime]:
    if not isinstance(caption, str):
        raise ReviewError(tr('Подпись должна быть текстом.'))
    if not isinstance(due_at, datetime) or due_at.utcoffset() is None:
        raise ReviewError(tr('Укажи дату, время и часовой пояс публикации.'))
    return caption, due_at.astimezone(timezone.utc)


def review_video(folder: Path, filename: str) -> Path:
    validate_review_filename(filename)
    video = folder / filename
    if video.suffix.lower() not in VIDEO_EXTS or not video.is_file() or video.resolve().parent != folder.resolve():
        raise ReviewError(tr('Видео на одобрение больше не найдено в папке ready.'))
    return video


def validate_review_filename(filename: str) -> None:
    if not isinstance(filename, str) or any(character in filename for character in '/\\:'):
        raise ReviewError(tr('Имя файла на одобрение недействительно.'))


class ReviewQueue:
    def __init__(self, workspace: Path):
        self.path = Path(workspace) / 'publication-review.sqlite3'

    @contextmanager
    def _connect(self):
        connection = None
        try:
            connection = sqlite3.connect(self.path, timeout=3)
            with connection:
                connection.execute(
                    'CREATE TABLE IF NOT EXISTS settings (enabled INTEGER NOT NULL,'
                    ' id INTEGER PRIMARY KEY CHECK(id = 1))'
                )
                connection.execute(
                    'CREATE TABLE IF NOT EXISTS pending ('
                    'id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, part TEXT NOT NULL,'
                    ' filename TEXT NOT NULL, fingerprint TEXT NOT NULL, channel_id TEXT NOT NULL,'
                    ' channel TEXT NOT NULL, timezone TEXT NOT NULL, due_at TEXT NOT NULL, caption TEXT NOT NULL,'
                    ' UNIQUE(profile_id, part))'
                )
                connection.execute(
                    'CREATE TABLE IF NOT EXISTS paused_ready (profile_id TEXT, path TEXT, revision TEXT,'
                    ' PRIMARY KEY(profile_id, path))'
                )
                yield connection
        except (OSError, sqlite3.Error) as exc:
            raise ReviewError(tr('Не удалось открыть или сохранить очередь одобрения.')) from exc
        finally:
            if connection is not None:
                connection.close()

    def enabled(self) -> bool:
        if not self.path.exists():
            return False
        with self._connect() as connection:
            row = connection.execute('SELECT enabled FROM settings WHERE id = 1').fetchone()
        return bool(row and row[0])

    def set_enabled(self, enabled: bool):
        with self._connect() as connection:
            connection.execute(
                'INSERT INTO settings (id, enabled) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET enabled = excluded.enabled',
                (int(bool(enabled)),),
            )

    @contextmanager
    def automatic_submission(self):
        """Concurrent readers can submit while a policy change waits for them."""
        with self._connect() as connection:
            # In rollback mode a read transaction blocks writers from committing.
            # WAL allows writers during reads, so retain a write lock there.
            wal = connection.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
            connection.execute('BEGIN IMMEDIATE' if wal else 'BEGIN')
            row = connection.execute('SELECT enabled FROM settings WHERE id = 1').fetchone()
            yield not bool(row and row[0])

    @staticmethod
    def _item(row) -> ReviewItem:
        try:
            key, profile, part, filename, digest, channel_id, channel, tz, due, caption = row
            caption, due_at = validate_review_fields(caption, datetime.fromisoformat(due))
            return ReviewItem(key, profile, int(part), filename, digest, channel_id, channel, tz, due_at, caption)
        except (TypeError, ValueError) as exc:
            raise ReviewError(tr('Не удалось прочитать сохранённое видео на одобрение.')) from exc

    def list(self, profile_id: str | None = None) -> list[ReviewItem]:
        if not self.path.exists():
            return []
        with self._connect() as connection:
            if profile_id is None:
                rows = connection.execute('SELECT * FROM pending ORDER BY due_at, filename, id').fetchall()
            else:
                rows = connection.execute(
                    'SELECT * FROM pending WHERE profile_id = ? ORDER BY due_at, filename, id', (profile_id,),
                ).fetchall()
        return [self._item(row) for row in rows]

    def get(self, profile_id: str, item_id: str) -> ReviewItem:
        if self.path.exists():
            with self._connect() as connection:
                row = connection.execute(
                    'SELECT * FROM pending WHERE profile_id = ? AND id = ?', (profile_id, item_id),
                ).fetchone()
            if row is not None:
                return self._item(row)
        raise ReviewError(tr('Видео больше не ожидает одобрения. Обнови журнал.'))

    def stage(self, item: ReviewItem) -> bool:
        caption, due = validate_review_fields(item.caption, item.due_at)
        with self._connect() as connection:
            changed = connection.execute(
                'INSERT INTO pending VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'
                ' ON CONFLICT(profile_id, part) DO UPDATE SET'
                ' id = excluded.id, filename = excluded.filename, fingerprint = excluded.fingerprint,'
                ' channel_id = excluded.channel_id, channel = excluded.channel, timezone = excluded.timezone,'
                ' due_at = excluded.due_at, caption = excluded.caption'
                ' WHERE pending.fingerprint != excluded.fingerprint OR pending.filename != excluded.filename'
                ' OR pending.channel_id != excluded.channel_id',
                (item.id, item.profile_id, str(item.part), item.filename, item.fingerprint,
                 item.channel_id, item.channel, item.timezone, due.isoformat(), caption),
            ).rowcount
        return bool(changed)

    def save(self, profile_id: str, item_id: str, caption: str, due_at: datetime):
        caption, due = validate_review_fields(caption, due_at)
        if self.path.exists():
            with self._connect() as connection:
                changed = connection.execute(
                    'UPDATE pending SET caption = ?, due_at = ? WHERE profile_id = ? AND id = ?',
                    (caption, due.isoformat(), profile_id, item_id),
                ).rowcount
            if changed:
                return
        raise ReviewError(tr('Видео больше не ожидает одобрения. Обнови журнал.'))

    def remove(self, profile_id: str, item_id: str):
        with self._connect() as connection:
            connection.execute('DELETE FROM pending WHERE profile_id = ? AND id = ?', (profile_id, item_id))

    @staticmethod
    def revision(path: Path) -> str:
        info = path.stat()
        return f'{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}'

    def paused(self, profile_id: str) -> dict[Path, str]:
        if not self.path.exists():
            return {}
        with self._connect() as connection:
            rows = connection.execute('SELECT path, revision FROM paused_ready WHERE profile_id=?', (profile_id,))
            return {Path(path): revision for path, revision in rows}

    @contextmanager
    def discard_file(self, profile_id: str, filename: str, *, path=None, pause=False):
        """Roll back the draft removal if moving the ready file fails."""
        if not self.path.exists() and not pause:
            yield
            return
        # Use the same platform filename semantics as the ready directory.
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            if path is not None:
                key = (profile_id, str(path).lower())
                connection.execute('DELETE FROM paused_ready WHERE profile_id=? AND path=?', key)
                if pause:
                    connection.execute('INSERT INTO paused_ready VALUES (?,?,?)', (*key, self.revision(path)))
            rows = connection.execute('SELECT id, filename FROM pending WHERE profile_id = ?', (profile_id,))
            matches = [(profile_id, item_id) for item_id, name in rows if Path(name) == Path(filename)]
            connection.executemany('DELETE FROM pending WHERE profile_id = ? AND id = ?', matches)
            yield
