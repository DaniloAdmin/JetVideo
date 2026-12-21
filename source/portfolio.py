from __future__ import annotations

from dataclasses import dataclass
from i18n import tr
import os
from queue import Empty, Queue
import stat
import time
from pathlib import Path
from threading import Event, RLock
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict, deque
from typing import Callable

import bot
from media_files import VIDEO_EXTS, commit_new_file, fingerprint, validate_folders
from music_check import MusicCheckCancelled
from music_preflight import MusicPreflightBlocked
from profiles import ProfileStore
from process_lock import exclusive_workspace
from publication_review import ApprovalRequest, ReviewQueue, review_video, validate_review_filename


class PortfolioError(RuntimeError):
    pass


@dataclass(frozen=True)
class ReadyRemoval:
    profile_id: str
    filename: str
    folder: Path
    identity: tuple[int, int, int, int, int] | None = None
    item_id: str | None = None
    mode: str = "archive"


@dataclass(frozen=True)
class RemovalRequest:
    selection: ReadyRemoval
    callback: Callable[[str | None], None]


def ready_file_identity(video: Path) -> tuple[int, int, int, int, int]:
    info = video.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PortfolioError(tr('Можно убрать только обычный видеофайл из папки ready.'))
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _move_ready_file(source: Path, target: Path):
    commit_new_file(source, target)
    if os.name != 'nt':
        try:
            source.unlink()
        except OSError:
            target.unlink()
            raise


def _archive_video(video: Path) -> Path:
    folder = video.parent / 'removed'
    folder.mkdir(exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PortfolioError(tr('Папка removed должна быть обычной папкой внутри папки с видео.'))
    destination = folder / video.name
    index = 1
    while True:
        try:
            _move_ready_file(video, destination)
        except FileExistsError:
            index += 1
            destination = folder / f'{video.stem}_{index}{video.suffix}'
        else:
            return destination


def _remove_ready_video(store: ProfileStore, selection: ReadyRemoval):
    ready, _, _ = store.check_folders_unique()[selection.profile_id]
    if ready != selection.folder:
        raise PortfolioError(tr('Папка ready изменилась. Выбери видео заново.'))
    validate_review_filename(selection.filename)
    video = ready / selection.filename
    if video.suffix.lower() not in VIDEO_EXTS:
        raise PortfolioError(tr('Можно убрать только обычный видеофайл из папки ready.'))

    reviews = ReviewQueue(store.workspace)
    item = reviews.get(selection.profile_id, selection.item_id) if selection.item_id else None
    if item and Path(item.filename) != Path(selection.filename):
        raise PortfolioError(tr('Видео изменилось. Выбери его заново.'))
    try:
        identity = ready_file_identity(video)
    except FileNotFoundError:
        if item is None:
            raise PortfolioError(tr('Видео уже отсутствует в папке ready.')) from None
        reviews.remove(selection.profile_id, item.id)
        return
    if item:
        unchanged = fingerprint(video) == item.fingerprint and ready_file_identity(video) == identity
    else:
        unchanged = identity == selection.identity
    if not unchanged:
        raise PortfolioError(tr('Видео изменилось. Выбери его заново.'))

    destination = None
    try:
        if selection.mode not in ('archive', 'pause', 'ready'):
            raise PortfolioError('Неизвестное действие с очередью')
        with reviews.discard_file(selection.profile_id, selection.filename,
                                  path=video, pause=selection.mode == 'pause'):
            if ready_file_identity(video) != identity:
                raise PortfolioError(tr('Видео изменилось. Выбери его заново.'))
            if selection.mode == 'archive':
                destination = _archive_video(video)
    except Exception:
        if destination is not None:
            _move_ready_file(destination, video)
        raise


def remove_ready_video(workspace: Path, selection: ReadyRemoval):
    with exclusive_workspace(workspace):
        _remove_ready_video(ProfileStore(workspace), selection)


def cancel_watch_request(request: ApprovalRequest | RemovalRequest):
    reason = (tr('WATCH остановлен. Повтори удаление видео.') if isinstance(request, RemovalRequest)
              else tr('WATCH остановлен. Подтверди видео ещё раз.'))
    request.callback(reason)


def scheduled_folders(store: ProfileStore, ids: list[str]) -> dict[str, Path]:
    folders = store.check_folders_unique()
    profile_roots = {profile.root for profile in store.list()}
    selected = {}
    profiles_dir = (store.workspace / 'profiles').resolve()
    for profile_id in ids:
        profile = store.get(profile_id)
        _, folder, _ = folders[profile.id]
        in_profiles = folder == profiles_dir or profiles_dir in folder.parents
        in_own_profile = profiles_dir in profile.root.parents and profile.root in folder.parents
        if (in_profiles and not in_own_profile
                or any(folder == root or folder in root.parents for root in profile_roots)):
            raise PortfolioError(tr('Папка scheduled пересекается со служебными данными профилей: {0}').format(folder))
        selected[profile.id] = folder
    return selected


def scheduled_plan(store, folders):
    plan = {}
    for pid, folder in folders.items():
        records = bot.load_json(store.get(pid).root/'state.json', {}).get('items', {})
        known = {(row.get('filename'), row.get('sha256')) for row in records.values() if row.get('sha256')}
        for name, digest in known:
            if not name or Path(name).name != name or Path(name).suffix.lower() not in VIDEO_EXTS:
                continue
            path = folder/name
            try:
                identity = ready_file_identity(path)
            except (FileNotFoundError, PortfolioError):
                continue
            plan[path] = (identity, digest)
    return plan


def clear_scheduled_files(workspace, confirmed_folders, plan):
    removed, errors = 0, []
    with exclusive_workspace(workspace):
        store = ProfileStore(workspace)
        if scheduled_folders(store, list(confirmed_folders)) != confirmed_folders:
            raise PortfolioError(tr('Папки scheduled изменились. Запусти очистку заново.'))
        current = scheduled_plan(store, confirmed_folders)
        for path, (identity, digest) in plan.items():
            try:
                if (current.get(path) != (identity, digest) or fingerprint(path) != digest
                        or ready_file_identity(path) != identity):
                    raise PortfolioError('Файл изменился или отличается от истории')
                _archive_video(path)
                removed += 1
            except (OSError, PortfolioError) as exc:
                errors.append(f'{path.name}: {exc}')
    return removed, errors


def run_profiles(workspace: Path, ids: list[str], job: str, *, require_review: bool = False) -> dict[str, str | None]:
    if job not in ('check', 'plan', 'fill', 'sync','queueStatus'):
        raise ValueError(tr('Неизвестная операция'))
    if len(ids) != len(set(ids)):
        raise PortfolioError(tr('Аккаунт повторяется в списке обработки'))
    with exclusive_workspace(workspace):
        store = ProfileStore(workspace)
        selected = [store.get(i) for i in ids]
        if any(not p.active for p in selected):
            raise PortfolioError(tr('Архивные аккаунты нельзя публиковать'))
        store.check_channels_unique(ids)
        results = {}
        prepared = {}
        if len(selected) > 1 and job == 'fill':
            used_channel_ids = {}
            for profile in selected:
                bot.set_log_context(profile.name)
                try:
                    instance = bot.Bot(profile.root, credentials_path=store.workspace / '.env', profile_id=profile.id)
                    instance.resolve()
                    channel_id = instance.channel['id']
                    if channel_id in used_channel_ids:
                        earlier = used_channel_ids[channel_id]
                        msg = tr('Два профиля ссылаются на один TikTok-канал: {0} и {1}. Отправка заблокирована.').format(earlier.name, profile.name)
                        results[earlier.id] = msg
                        results[profile.id] = msg
                        prepared.pop(earlier.id, None)
                    else:
                        used_channel_ids[channel_id] = profile
                        prepared[profile.id] = instance
                except Exception as exc:
                    results[profile.id] = f'{type(exc).__name__}: {exc}'
                    bot.log(tr('✕ Ошибка проверки канала: ') + results[profile.id])
                finally:
                    bot.set_log_context('')
        for profile in selected:
            if profile.id in results:
                continue
            bot.set_log_context(profile.name)
            try:
                instance = prepared.get(profile.id) or bot.Bot(profile.root, credentials_path=store.workspace / '.env', profile_id=profile.id)
                if job == 'fill' and require_review:
                    instance.fill(force_review=True)
                else:
                    getattr(instance, job)()
                results[profile.id] = None
            except Exception as exc:
                results[profile.id] = f'{type(exc).__name__}: {exc}'
                bot.log(tr('✕ Ошибка: ') + results[profile.id])
            finally:
                bot.set_log_context('')
        return results


def restore_profile_parts(workspace: Path, profile_id: str, parts: list[int]) -> dict[str, list[int]]:
    with exclusive_workspace(workspace):
        store = ProfileStore(workspace)
        profile = store.get(profile_id)
        bot.set_log_context(profile.name)
        try:
            instance = bot.Bot(profile.root, credentials_path=store.workspace / '.env', profile_id=profile.id)
            return instance.restore_deleted_from_buffer(parts)
        finally:
            bot.set_log_context('')


def review_video_path(workspace: Path, profile_id: str, item_id: str) -> Path:
    profile = ProfileStore(workspace).get(profile_id)
    review = ReviewQueue(workspace).get(profile_id, item_id)
    ready, _, _ = validate_folders(profile.root, bot.load_json(profile.root / 'config.json', {}))
    return review_video(ready, review.filename)


def _approve_pending(store, profile_id, item_id, caption, due_at, *, stop_event=None, guard=None, consent=None):
    profile = store.get(profile_id)
    if not profile.active:
        raise PortfolioError(tr('Архивные аккаунты нельзя публиковать'))
    store.check_folders_unique()
    store.check_channels_unique([row.id for row in store.list(active_only=True)])
    bot.set_log_context(profile.name)
    try:
        instance = bot.Bot(profile.root, credentials_path=store.workspace / '.env', profile_id=profile.id,
                           stop_event=stop_event)
        instance.check_watch_channel = guard
        instance.approve_review(item_id, caption, due_at, consent=consent)
    finally:
        bot.set_log_context('')


def approve_pending(workspace: Path, profile_id: str, item_id: str, caption: str, due_at, *, consent=None):
    with exclusive_workspace(workspace):
        _approve_pending(ProfileStore(workspace), profile_id, item_id, caption, due_at, consent=consent)


class WatchGroup:
    """An independent cancellation token per profile, owned by one workspace."""
    def __init__(self, ids, save=None, *, restore=None):
        self.lock = RLock()
        self.tokens = {pid: Event() for pid in ids}
        self.save = save
        self.restore = restore
        self.started = False
        self.closed = False

    def snapshot(self):
        with self.lock:
            return self.tokens.copy()

    def update(self, ids, enable):
        with self.lock:
            if self.closed:
                return False
            for pid in ids:
                if enable:
                    self.tokens.setdefault(pid, Event())
                elif token := self.tokens.pop(pid, None):
                    token.set()
            if self.started and self.save:
                self.save(list(self.tokens))
            return True

    def close(self):
        with self.lock:
            self.closed = True
            for token in self.tokens.values():
                token.set()
            self.tokens.clear()
            if self.started and self.save:
                self.save([])


def watch_profiles(workspace: Path, ids: list[str], stop_event: Event, *,
                   review_requests: Queue[ApprovalRequest | RemovalRequest] | None = None,
                   group=None) -> None:
    control = group or WatchGroup(ids)
    if group is None and len(ids) == 1:
        control.tokens[ids[0]] = stop_event
    try:
        if len(ids) != len(set(ids)) or not ids:
            raise PortfolioError(tr('Аккаунт повторяется в WATCH'))
        with exclusive_workspace(workspace):
            try:
                # The session may have been stopped or changed since the UI read it.
                if control.restore and not set(ids).issubset(control.restore()):
                    raise PortfolioError(tr('Проверь папку, привязки аккаунтов и одобрение. WATCH не восстановлен.'))
                _watch_profiles(workspace, ids, stop_event, review_requests, control)
            finally:
                control.close()
    finally:
        if review_requests is not None:
            while not review_requests.empty():
                cancel_watch_request(review_requests.get_nowait())


def _watch_profiles(workspace, ids, stop_event, requests, group):
    store = ProfileStore(workspace)
    profiles = {p.id: p for p in store.list(active_only=True)}
    if not set(ids) <= profiles.keys():
        raise PortfolioError(tr('Архивные аккаунты нельзя включать в WATCH'))
    store.check_channels_unique(list(profiles))
    channels = {}
    channel_lock = RLock()

    def reserve(pid, channel):
        with channel_lock:
            if any(key != pid and value == channel for key, value in channels.items()):
                raise PortfolioError(tr('TikTok-канал уже используется другим профилем. Отправка заблокирована.'))
            channels[pid] = channel

    # Resolve legacy names before publishing. Accounts with stable IDs need no
    # network preflight, so a slow connection does not delay other channels.
    legacy = []
    for pid, profile in profiles.items():
        cfg = bot.load_json(profile.root / 'config.json', {})
        channel = str(cfg.get('target_tiktok_channel_id') or '').strip()
        if channel:
            reserve(pid, channel)
        elif pid in ids and len(ids) > 1:
            legacy.append(profile)
    for profile in legacy:
        if stop_event.is_set():
            return
        bot.set_log_context(profile.name)
        try:
            instance = bot.Bot(profile.root, credentials_path=store.workspace / '.env', profile_id=profile.id)
            instance.resolve()
            reserve(profile.id, instance.channel['id'])
        except PortfolioError:
            raise
        except Exception as exc:
            bot.log(tr('✕ Не удалось проверить канал; повторим в следующем цикле WATCH: {0}').format(exc))
        finally:
            bot.set_log_context('')

    with group.lock:
        group.started = True
        group.update([], True)
    bot.log(tr('WATCH: независимое наблюдение за аккаунтами · {0}').format(len(ids)))

    def cycle(pid, token, request):
        profile = profiles[pid]
        bot.set_log_context(profile.name)
        interval = 60
        try:
            if token.is_set() or stop_event.is_set():
                if request:
                    cancel_watch_request(request)
                return interval
            if isinstance(request, RemovalRequest):
                _remove_ready_video(store, request.selection)
                request.callback(None)
            elif request:
                _approve_pending(store, pid, request.item_id, request.caption, request.due_at,
                                 stop_event=token, guard=reserve, consent=request.consent)
                request.callback(None)
            else:
                instance = bot.Bot(profile.root, credentials_path=store.workspace / '.env',
                                   profile_id=pid, stop_event=token)
                interval = max(1, int(instance.config.get('watch_interval_minutes', 60))) * 60
                instance.check_watch_channel = reserve
                if pid not in channels and len(profiles) > 1:
                    instance.resolve()
                    reserve(pid, instance.channel['id'])
                if not token.is_set() and not stop_event.is_set():
                    instance.fill()
                    if getattr(instance, 'waiting_for_copy', False):
                        interval = 20
        except MusicPreflightBlocked as exc:
            if request:
                request.callback(bot.redact(exc))
            bot.log(tr('⚠ WATCH остановлен проверкой музыки.') + ' ' + str(exc))
            raise
        except MusicCheckCancelled:
            if request:
                cancel_watch_request(request)
        except Exception as exc:
            if request:
                request.callback(bot.redact(exc) or tr('Не удалось одобрить видео.'))
            bot.log(tr('✕ Ошибка WATCH: {0}: {1}').format(type(exc).__name__, exc))
        finally:
            bot.set_log_context('')
        return interval

    running, due = {}, {}
    queued = defaultdict(deque)
    with ThreadPoolExecutor(max_workers=min(len(profiles), 8), thread_name_prefix='jetvideo-watch') as pool:
        try:
            while not stop_event.is_set():
                for pid, (future, token, request) in list(running.items()):
                    if not future.done():
                        continue
                    del running[pid]
                    try:
                        interval = future.result()
                    except MusicPreflightBlocked:
                        with group.lock:
                            if group.tokens.get(pid) is token:
                                group.update([pid], False)
                            if not group.tokens:
                                stop_event.set()
                                raise
                        bot.log(tr('⚠ {0}: WATCH выключен только для этого профиля.').format(profiles[pid].name))
                        continue
                    if request is None:
                        due[pid] = (token, time.monotonic() + interval)
                with group.lock:
                    active = group.snapshot()
                    if not active:
                        group.closed = True
                        break
                if not active.keys() <= profiles.keys():
                    raise PortfolioError(tr('Архивные аккаунты нельзя включать в WATCH'))
                if requests is not None:
                    while True:
                        try:
                            request = requests.get_nowait()
                        except Empty:
                            break
                        pid = request.selection.profile_id if isinstance(request, RemovalRequest) else request.profile_id
                        if pid not in profiles:
                            cancel_watch_request(request)
                        else:
                            queued[pid].append(request)
                # No two tasks on the same profile may write its state concurrently.
                for pid in dict.fromkeys([*active, *queued]):
                    if pid in running or stop_event.is_set():
                        continue
                    request = queued[pid].popleft() if queued.get(pid) else None
                    token = active.get(pid)
                    if not request:
                        last, deadline = due.get(pid, (None, 0))
                        if not token or (token is last and time.monotonic() < deadline):
                            continue
                    token = token or Event()
                    running[pid] = (pool.submit(cycle, pid, token, request), token, request)
                stop_event.wait(.1)
        finally:
            for _, token, _ in running.values():
                token.set()
            for pending in queued.values():
                for request in pending:
                    cancel_watch_request(request)
    bot.log(tr('WATCH для аккаунтов остановлен.'))
