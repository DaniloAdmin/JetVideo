from pathlib import Path
from queue import Queue
from threading import Event, Thread
import sys
import time
from unittest.mock import MagicMock

import pytest

import background
import bot
import portfolio
import publisher_ui
from profiles import ProfileStore
from publication_review import ReviewQueue


@pytest.fixture
def pair(tmp_path):
    root = tmp_path / 'workspace'
    publisher_ui.initialize_workspace(root)
    (root / '.env').write_bytes(b'test')
    store = ProfileStore(root)
    first = store.selected()
    store.save_channel(first.id, channel_name='a', channel_id='a', org_name='org', org_id='org')
    second = store.create('second', channel_name='b', channel_id='b', org_name='org', org_id='org')
    return store, first, second


def test_restore_requires_opt_in_and_same_channel(pair, tmp_path):
    store, first, second = pair
    resume = background.WatchRecovery(tmp_path, store)
    resume.save([first.id])
    assert resume.restore() == [] and not resume.path.exists()
    background.configure(tmp_path, False, True)
    resume.save([first.id, second.id])
    store.select(second.id)
    assert background.WatchRecovery(tmp_path, ProfileStore(store.workspace)).restore() == [first.id, second.id]
    store.save_channel(second.id, channel_name='c', channel_id='c', org_name='org', org_id='org')
    assert resume.restore() == [first.id]
    ReviewQueue(store.workspace).set_enabled(True)
    assert resume.restore() == []
    resume.save([first.id])
    assert resume.restore() == [first.id]
    (store.workspace / 'state.json').write_bytes(b'{"items":')
    assert not resume.restore()
    (store.workspace / 'state.json').unlink()
    assert not resume.restore()
    resume.save([])
    assert not resume.path.exists()


def test_cancelled_checkpoint_cannot_restart_watch(pair, tmp_path, monkeypatch):
    store, first, _ = pair
    background.configure(tmp_path, False, True)
    recovery = background.WatchRecovery(tmp_path, store)
    recovery.save([first.id])
    ids = recovery.restore()
    group = portfolio.WatchGroup(ids, recovery.save, restore=recovery.restore)
    recovery.save([])
    run = MagicMock()
    monkeypatch.setattr(portfolio, '_watch_profiles', run)
    with pytest.raises(portfolio.PortfolioError):
        portfolio.watch_profiles(store.workspace, ids, Event(), group=group)
    run.assert_not_called()
    assert not recovery.path.exists()


def test_recovery_fails_closed_on_invalid_data(pair, tmp_path, monkeypatch):
    store, first, _ = pair
    background.configure(tmp_path, True, True)
    resume = background.WatchRecovery(tmp_path, store)
    resume.save([first.id])
    with monkeypatch.context() as ctx:
        ctx.setattr(background, '_owner', lambda: 'different')
        assert resume.restore() == []
    resume.path.write_bytes(b'{"profiles":')
    assert not resume.restore()


def test_windows_startup_quoted_and_owned(monkeypatch):
    registry = MagicMock()
    registry.HKEY_CURRENT_USER = 1
    monkeypatch.setitem(sys.modules, 'winreg', registry)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(Path('Program Files') / 'JetVideo.exe'))
    monkeypatch.setattr(background, '_read_run', lambda: None)
    background.set_startup(True)
    command = registry.SetValueEx.call_args.args[-1]
    assert command.startswith('"') and command.endswith('JetVideo.exe" --windows-startup')
    monkeypatch.setattr(background, '_read_run', lambda: 'other copy')
    with pytest.raises(ValueError):
        background.set_startup(False)
    registry.DeleteValue.assert_not_called()
    monkeypatch.setattr(background, '_read_run', lambda: command)
    background.set_startup(False)
    registry.DeleteValue.assert_called_once()


def test_parallel_automatic_submission_reads_one_policy(tmp_path):
    reviews = ReviewQueue(tmp_path)
    reviews.set_enabled(False)
    with reviews.automatic_submission() as first:
        with ReviewQueue(tmp_path).automatic_submission() as second:
            assert first and second
    reviews.set_enabled(True)
    with reviews.automatic_submission() as allowed:
        assert not allowed


def _wait(check):
    end = time.monotonic() + 4
    while not check():
        assert time.monotonic() < end
        time.sleep(.02)


def test_profiles_independent_and_only_active_ids_saved(pair, tmp_path, monkeypatch):
    store, first, second = pair
    background.configure(tmp_path, False, True)
    recovery = background.WatchRecovery(tmp_path, store)
    stop, slow, other, released = Event(), Event(), Event(), Event()
    class Fake:
        config = {'watch_interval_minutes': 60}
        def __init__(self, root, **kwargs):
            self.pid = kwargs['profile_id']
            self.stop = kwargs['stop_event']
        def fill(self):
            if self.pid == first.id:
                slow.set()
                self.stop.wait(5)
                released.set()
            else:
                other.set()
    monkeypatch.setattr(bot, 'Bot', Fake)
    group = portfolio.WatchGroup([first.id], recovery.save)
    runner = Thread(target=portfolio.watch_profiles, args=(store.workspace, [first.id], stop),
                    kwargs={'group': group})
    runner.start()
    try:
        assert slow.wait(2) and recovery.restore() == [first.id]
        group.update([second.id], True)
        assert other.wait(2) and not released.is_set()
        group.update([first.id], False)
        assert released.wait(1) and not stop.is_set()
        assert recovery.restore() == [second.id]
        group.update([second.id], False)
        assert not recovery.path.exists()
    finally:
        stop.set()
        runner.join(3)
    assert not runner.is_alive()


def test_music_hold_does_not_stop_other_profiles(pair, tmp_path, monkeypatch):
    store, first, second = pair
    background.configure(tmp_path, False, True)
    resume = background.WatchRecovery(tmp_path, store)
    stop, events = Event(), Queue()
    class Fake:
        config = {'watch_interval_minutes': 30}
        def __init__(self, root, **kwargs):
            self.pid = kwargs['profile_id']
        def fill(self):
            if self.pid == first.id:
                raise bot.MusicPreflightBlocked('music')
            events.put(self.pid)
    monkeypatch.setattr(bot, 'Bot', Fake)
    ids = [first.id, second.id]
    group = portfolio.WatchGroup(ids, resume.save)
    thread = Thread(target=portfolio.watch_profiles, args=(store.workspace, ids, stop), kwargs={'group': group})
    thread.start()
    try:
        assert events.get(timeout=3) == second.id
        _wait(lambda: resume.restore() == [second.id])
        assert not stop.is_set() and thread.is_alive()
        assert list(group.snapshot()) == [second.id]
    finally:
        stop.set()
        thread.join(2)
    assert not resume.path.exists()


def test_stop_after_upload_does_not_submit_until_resumed(pair, monkeypatch):
    store, first, _ = pair
    stop = Event()
    credentials = {key: 'MOCK_' + key for key, _ in publisher_ui.ENV_KEYS}
    monkeypatch.setattr(bot, 'load_env', lambda p: credentials)
    cloud, buffer = MagicMock(), MagicMock()
    monkeypatch.setattr(bot, 'R2Client', lambda *a, **kw: cloud)
    monkeypatch.setattr(bot, 'BufferClient', lambda *a: buffer)
    def upload(*args):
        stop.set()
        return 'https://example.invalid/video', 'object'
    cloud.upload.side_effect = upload
    buffer.organizations.return_value = [dict(id='org', name='org')]
    buffer.channels.return_value = [dict(id='a', service='tiktok', name='a')]
    buffer.posts.return_value = []
    buffer.create_video_post.return_value = dict(id='p', status='scheduled')
    ready = first.root / 'ready' / '1.mp4'
    ready.write_bytes(b'video')
    engine = bot.Bot(first.root, stop_event=stop)
    engine.config['file_stable_seconds'] = 0
    with pytest.raises(bot.MusicCheckCancelled):
        engine.fill()
    assert ready.exists() and not buffer.create_video_post.called
    stop.clear()
    restarted = bot.Bot(first.root, stop_event=stop)
    restarted.config['file_stable_seconds'] = 0
    restarted.fill()
    cloud.upload.assert_called_once()
    buffer.create_video_post.assert_called_once()
    assert not ready.exists()
