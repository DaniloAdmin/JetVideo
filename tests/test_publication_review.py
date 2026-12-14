from datetime import datetime, timedelta, timezone
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from time import monotonic

import pytest

import bot
import portfolio
from credential_store import write_env
from media_files import fingerprint
from profiles import ProfileStore
from publication_review import ApprovalRequest, ReviewError, ReviewQueue


@pytest.fixture
def pending_workspace(tmp_path, monkeypatch):
    config = bot.load_json(Path(bot.__file__).with_name('starter_config.json'), {})
    config.update(
        target_tiktok_channel_id='tt', buffer_organization_id='org',
        file_stable_seconds=0, timezone='UTC', max_queue_posts=2,
        daily_windows=[{'start': '00:00', 'end': '23:59'}],
        caption_templates=['Часть {part} · {filename}\n\n{hashtags}'],
        hashtag_sets=[['#проба']],
    )
    bot.save_json(tmp_path / 'config.json', config)
    bot.save_json(tmp_path / 'state.json', {'items': {}})
    (tmp_path / 'ready').mkdir()
    write_env(tmp_path / '.env', {
        'BUFFER_API_KEY': 'MOCK_BUFFER',
        'R2_ENDPOINT': 'https://example.invalid',
        'R2_ACCESS_KEY_ID': 'MOCK_ACCESS',
        'R2_SECRET_ACCESS_KEY': 'MOCK_SECRET',
        'R2_BUCKET_NAME': 'test',
        'R2_PUBLIC_BASE_URL': 'https://example.invalid',
    })
    profile_id = ProfileStore(tmp_path).selected().id
    uploads, posts, calls = [], [], []

    class FakeR2:
        def __init__(self, *_args, **_kwargs):
            pass

        def upload(self, video, part):
            uploads.append(video.name)
            return 'https://example.invalid/video', f'key-{part}'

        def delete(self, _key):
            return True

    class FakeBuffer:
        fail = False

        def __init__(self, _key):
            pass

        def organizations(self):
            return [{'id': 'org', 'name': 'Test'}]

        def channels(self, _org):
            return [{'id': 'tt', 'name': 'first', 'service': 'tiktok'},
                    {'id': 'other-tt', 'name': 'other', 'service': 'tiktok'}]

        def posts(self, _org_id, channel_id, statuses):
            return [post for post in posts if post['channelId'] == channel_id and post['status'] in statuses]

        def create_video_post(self, cid, text, _url, due_at, _thumb):
            calls.append(text)
            if self.fail:
                raise TimeoutError('synthetic missing acknowledgement')
            post = {'id': f'p-{len(posts)}', 'text': text, 'channelId': cid,
                    'status': 'scheduled', 'dueAt': bot.iso_utc(due_at)}
            posts.append(post)
            return post

    monkeypatch.setattr(bot, 'BufferClient', FakeBuffer)
    monkeypatch.setattr(bot, 'R2Client', FakeR2)
    return tmp_path, profile_id, uploads, posts, calls, FakeBuffer


def add_video(workspace, name, contents):
    video = workspace / 'ready' / name
    video.write_bytes(contents)
    return video


@pytest.mark.parametrize('status', ['scheduled', 'sent', 'error'])
@pytest.mark.parametrize('location', ['ready', 'scheduled'])
def test_reconciliation_never_moves_replacement(pending_workspace, status, location):
    root, profile, uploads, posts, _, _ = pending_workspace
    add_video(root, '1.mp4', b'original')
    bot.Bot(root).fill()
    old = root / 'scheduled' / '1.mp4'
    if location == 'ready':
        old.unlink()
    replacement = root / location / '1.mp4'
    replacement.write_bytes(b'replacement')
    posts[0]['status'] = status
    bot.Bot(root).fill()
    assert replacement.read_bytes() == b'replacement'
    assert not list((root / 'posted').iterdir())
    assert len(posts) == len(uploads) == 1


def test_new_file_after_sent_keeps_its_place(pending_workspace):
    root, _, uploads, posts, _, _ = pending_workspace
    add_video(root, '1.mp4', b'original')
    bot.Bot(root).fill()
    posts[0]['status'] = 'sent'
    bot.Bot(root).sync()
    fresh = add_video(root, '1.mp4', b'new video')
    bot.Bot(root).fill()
    assert fresh.read_bytes() == b'new video'
    assert [p.read_bytes() for p in (root / 'posted').iterdir()] == [b'original']
    assert len(posts) == len(uploads) == 1


@pytest.mark.parametrize('digest', [None, 'outdated'])
def test_old_history_cannot_claim_ready_by_name(pending_workspace, digest):
    root, _, uploads, posts, _, _ = pending_workspace
    fresh = add_video(root, '1.mp4', b'new video')
    posts.append(dict(id='old', channelId='tt', status='sent', text='old'))
    item = dict(filename=fresh.name, status='scheduled', buffer_post_id='old', sha256=digest)
    bot.save_json(root / 'state.json', {'items': {'1': item}})
    bot.Bot(root).fill()
    assert fresh.exists() and not uploads
    assert bot.load_json(root / 'state.json', {})['items']['1']['status'] == 'sent'


def test_number_conflict_blocks_later_parts_and_is_visible(pending_workspace):
    from publisher_ui import queue_badges
    root, _, uploads, posts, _, _ = pending_workspace
    names = ['3.mp4', 'part 02.mov', '1.mp4', '2.mp4']
    for name in names:
        add_video(root, name, name.encode())
    rows = bot.list_videos(root / 'ready')
    badges = queue_badges(rows, {})
    assert [badges[p][1] for _, p in rows] == ['ready', 'conflict', 'conflict', 'held']
    bot.Bot(root).fill()
    assert uploads == ['1.mp4']
    (root / 'ready' / 'part 02.mov').unlink()
    bot.Bot(root).fill()
    assert uploads == ['1.mp4', '2.mp4']


def test_conflict_blocks_pending_approval(pending_workspace):
    root, pid, uploads, posts, _, _ = pending_workspace
    item, = stage(root, pid, names=('1.mp4',))
    add_video(root, 'Part 1.webm', b'other')
    with pytest.raises(ReviewError, match='Конфликт'):
        portfolio.approve_pending(root, pid, item.id, item.caption, item.due_at)
    assert not uploads and not posts


def test_natural_episode_order_and_reusable_plan(pending_workspace, monkeypatch):
    root, _, uploads, posts, _, _ = pending_workspace
    for name in ['S02E10.mp4', 'S02E2.mp4', 'S02E3.mp4']:
        add_video(root, name, name.encode())
    config = bot.load_json(root / 'config.json', {})
    config.update(caption_templates=['A {filename}', 'B {filename}'], hashtag_sets=[['#one'], ['#two']])
    bot.save_json(root / 'config.json', config)
    monkeypatch.setattr(bot.random, 'randint', lambda a, b: b)
    bot.Bot(root).plan()
    plan = bot.load_json(root / 'queue_preview.json', {})
    assert list(plan) == ['S02E2.mp4', 'S02E3.mp4']
    assert not posts and not uploads
    assert bot.load_json(root / 'state.json', {}) == {'items': {}}
    monkeypatch.setattr(bot.random, 'choice', lambda *_: pytest.fail('caption re-rolled'))
    monkeypatch.setattr(bot.random, 'randint', lambda *_: pytest.fail('time re-rolled'))
    bot.Bot(root).fill()
    assert uploads == list(plan)
    assert [(r['text'], r['dueAt']) for r in posts] == [(v['caption'], v['due_at']) for v in plan.values()]


def test_preview_respects_new_remote_slot_and_changed_settings(pending_workspace):
    root, _, uploads, posts, _, _ = pending_workspace
    add_video(root, '1.mp4', b'video')
    bot.Bot(root).plan()
    slot = bot.load_json(root / 'queue_preview.json', {})['1.mp4']['due_at']
    posts.append(dict(id='other', channelId='tt', status='scheduled', text='other', dueAt=slot))
    engine = bot.Bot(root)
    engine.config['caption_templates'] = ['changed']
    engine.fill()
    assert posts[-1]['text'] == 'changed'
    assert bot.parse_dt(posts[-1]['dueAt']) > bot.parse_dt(slot)


def test_full_buffer_skips_music_preflight(pending_workspace, monkeypatch):
    root, _, uploads, posts, _, _ = pending_workspace
    add_video(root, '1.mp4', b'video')
    posts.extend(dict(id=str(i), channelId='tt', status='scheduled', text='other') for i in range(2))
    monkeypatch.setattr(bot, 'preflight_music', lambda *a, **k: pytest.fail('unnecessary scan'))
    engine = bot.Bot(root)
    engine.check_music = True
    engine.fill()
    assert not uploads


def test_resumed_upload_cannot_duplicate_a_remote_part(pending_workspace):
    root, _, uploads, posts, _, _ = pending_workspace
    video = add_video(root, '12.mp4', b'video')
    item = dict(filename=video.name, status='uploaded', sha256=fingerprint(video), caption='Часть 12',
                r2_key='key-12', r2_url='https://example.invalid/12')
    bot.save_json(root / 'state.json', {'items': {'12': item}})
    posts.append(dict(id='other', channelId='tt', status='scheduled', text='Часть 12'))
    bot.Bot(root).fill()
    assert len(posts) == 1 and not uploads and video.is_file()


def test_replacement_between_submit_and_move_is_preserved(pending_workspace, monkeypatch):
    root, _, uploads, posts, _, _ = pending_workspace
    video = add_video(root, '1.mp4', b'original')
    move = bot.Bot._move_after_submission
    def replace_before_move(self, *args):
        video.write_bytes(b'different movie')
        move(self, *args)
    monkeypatch.setattr(bot.Bot, '_move_after_submission', replace_before_move)
    with pytest.raises(bot.BotError, match='Пост создан'):
        bot.Bot(root).fill()
    bot.Bot(root).sync()
    assert video.read_bytes() == b'different movie'
    assert not list((root / 'scheduled').iterdir())
    assert len(posts) == len(uploads) == 1


def stage(workspace, profile_id, *, names=('1.mp4', '2.mp4')):
    for name in names:
        add_video(workspace, name, name.encode())
    ReviewQueue(workspace).set_enabled(True)
    assert portfolio.run_profiles(workspace, [profile_id], 'fill') == {profile_id: None}
    return ReviewQueue(workspace).list(profile_id)


def test_pending_reviews_are_local_and_saved_edits_survive_polling(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    items = stage(workspace, profile)
    assert [item.filename for item in items] == ['1.mp4', '2.mp4']
    assert items[0].due_at.date() < items[1].due_at.date()
    queue = ReviewQueue(workspace)
    assert queue.enabled()
    assert not uploads and not posts
    due = items[0].due_at + timedelta(minutes=5)
    queue.save(profile, items[0].id, 'Новая подпись\n#новый', due)
    assert portfolio.run_profiles(workspace, [profile], 'fill') == {profile: None}
    found = ReviewQueue(workspace).get(profile, items[0].id)
    assert (found.caption, found.due_at) == ('Новая подпись\n#новый', due)
    assert portfolio.review_video_path(workspace, profile, found.id) == workspace / 'ready' / '1.mp4'
    assert bot.load_json(workspace / 'state.json', {}) == {'items': {}}


def test_approving_second_item_sends_exact_file_and_edited_fields(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    first, second = stage(workspace, profile)
    edited = second.due_at + timedelta(minutes=12)
    portfolio.approve_pending(workspace, profile, second.id, 'Моя подпись\n#тэг', edited)
    assert uploads == ['2.mp4']
    assert posts[0]['text'] == 'Моя подпись\n#тэг'
    assert posts[0]['dueAt'] == bot.iso_utc(edited)
    assert (workspace / 'scheduled' / '2.mp4').is_file()
    assert (workspace / 'ready' / '1.mp4').is_file()
    assert ReviewQueue(workspace).list(profile) == [first]
    with pytest.raises(ReviewError, match='больше не ожидает'):
        portfolio.approve_pending(workspace, profile, second.id, 'повтор', edited)


def test_enabling_review_during_upload_blocks_automatic_buffer_submission(pending_workspace, monkeypatch):
    workspace, profile, uploads, posts, calls, _ = pending_workspace
    queue = ReviewQueue(workspace)
    add_video(workspace, '1.mp4', b'video already being uploaded')
    upload = bot.R2Client.upload

    def switch_during_upload(client, video, part):
        result = upload(client, video, part)
        queue.set_enabled(True)
        return result

    monkeypatch.setattr(bot.R2Client, 'upload', switch_during_upload)
    assert portfolio.run_profiles(workspace, [profile], 'fill') == {profile: None}
    item, = queue.list(profile)
    assert item.filename == '1.mp4'
    assert uploads == ['1.mp4'] and not posts and not calls
    assert bot.load_json(workspace / 'state.json', {})['items']['1']['status'] == 'uploaded'
    portfolio.approve_pending(workspace, profile, item.id, item.caption, item.due_at)
    assert uploads == ['1.mp4'] and len(posts) == len(calls) == 1
    assert queue.list(profile) == []


def test_disabling_does_not_auto_approve_existing_or_renamed_draft(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    first, = stage(workspace, profile, names=('1.mp4',))
    ReviewQueue(workspace).set_enabled(False)
    (workspace / 'ready' / '1.mp4').rename(workspace / 'ready' / '2.mp4')
    add_video(workspace, '3.mp4', b'fresh video')
    assert portfolio.run_profiles(workspace, [profile], 'fill') == {profile: None}
    assert uploads == ['3.mp4']
    assert len(posts) == 1
    assert ReviewQueue(workspace).list(profile) == [first]


def test_changed_file_requires_a_fresh_review(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    first, = stage(workspace, profile, names=('1.mp4',))
    edited = add_video(workspace, '1.mp4', b'replaced')
    with pytest.raises(ReviewError, match='Файл изменился'):
        portfolio.approve_pending(workspace, profile, first.id, first.caption, first.due_at)
    assert not uploads and not posts
    assert portfolio.run_profiles(workspace, [profile], 'fill') == {profile: None}
    replacement, = ReviewQueue(workspace).list(profile)
    assert replacement.id != first.id and replacement.fingerprint == fingerprint(edited)


def test_review_checks_current_channel_and_schedule(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    item, = stage(workspace, profile, names=('1.mp4',))
    invalid = datetime.now(timezone.utc) - timedelta(minutes=1)
    with pytest.raises(ReviewError, match='время публикации уже прошло'):
        portfolio.approve_pending(workspace, profile, item.id, item.caption, invalid)
    posts.append({'id': 'other', 'channelId': 'tt', 'status': 'scheduled',
                  'text': 'Другой пост', 'dueAt': bot.iso_utc(item.due_at)})
    with pytest.raises(ReviewError, match='время уже занято'):
        portfolio.approve_pending(workspace, profile, item.id, item.caption, item.due_at)
    posts.clear()
    store = ProfileStore(workspace)
    store.save_channel(profile, channel_name='other', channel_id='other-tt',
                       org_name='Test', org_id='org')
    with pytest.raises(ReviewError, match='Канал профиля изменился'):
        portfolio.approve_pending(workspace, profile, item.id, item.caption, item.due_at)
    assert not uploads and not posts


def test_uncertain_approval_is_not_retried(pending_workspace):
    workspace, profile, uploads, posts, calls, fake = pending_workspace
    item, = stage(workspace, profile, names=('1.mp4',))
    fake.fail = True
    with pytest.raises(bot.BotError, match='повтор заблокирован'):
        portfolio.approve_pending(workspace, profile, item.id, item.caption, item.due_at)
    with pytest.raises(ReviewError, match='уже есть в истории'):
        portfolio.approve_pending(workspace, profile, item.id, item.caption, item.due_at)
    assert uploads == ['1.mp4'] and len(calls) == 1 and not posts


def test_watch_can_process_an_approval_under_its_existing_lock(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    queue = ReviewQueue(workspace)
    queue.set_enabled(True)
    add_video(workspace, '1.mp4', b'watch test clip')
    stop = Event()
    requests, results = Queue(), Queue()
    worker = Thread(target=portfolio.watch_profiles, args=(workspace, [profile], stop),
                    kwargs={'review_requests': requests})
    worker.start()
    try:
        end = monotonic() + 5
        while not (items := queue.list(profile)) and monotonic() < end:
            stop.wait(.02)
        item, = items
        assert not uploads and not posts
        requests.put(ApprovalRequest(profile, item.id, item.caption, item.due_at, results.put))
        assert results.get(timeout=5) is None
    finally:
        stop.set()
        worker.join(5)
    assert not worker.is_alive()
    assert uploads == ['1.mp4'] and len(posts) == 1


def test_stopping_watch_returns_pending_request_without_sending(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    item, = stage(workspace, profile, names=('1.mp4',))
    stop = Event()
    stop.set()
    requests, results = Queue(), Queue()
    requests.put(ApprovalRequest(profile, item.id, item.caption, item.due_at, results.put))
    portfolio.watch_profiles(workspace, [profile], stop, review_requests=requests)
    assert 'WATCH остановлен' in results.get_nowait()
    assert ReviewQueue(workspace).list(profile) == [item]
    assert not uploads and not posts


def test_dashboard_removal_clears_matching_review_and_keeps_other_profiles(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    first, second = stage(workspace, profile)
    store = ProfileStore(workspace)
    other = store.create('Other')
    same_name = add_video(other.root, first.filename, b'other profile')
    ready = workspace / 'ready'
    video = ready / first.filename
    archived = ready / 'removed'
    archived.mkdir()
    (archived / first.filename).write_bytes(b'previously removed')
    selection = portfolio.ReadyRemoval(profile, video.name, ready.resolve(),
                                       identity=portfolio.ready_file_identity(video))

    portfolio.remove_ready_video(workspace, selection)

    assert not video.exists()
    assert (archived / first.filename).read_bytes() == b'previously removed'
    assert (archived / '1_2.mp4').read_bytes() == b'1.mp4'
    assert same_name.read_bytes() == b'other profile'
    assert portfolio.run_profiles(workspace, [profile], 'fill') == {profile: None}
    assert ReviewQueue(workspace).list(profile) == [second]
    assert not uploads and not posts


def test_review_removal_refuses_replacement_and_clears_missing_file(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    item, = stage(workspace, profile, names=('1.mp4',))
    ready = (workspace / 'ready').resolve()
    selection = portfolio.ReadyRemoval(profile, item.filename, ready, item_id=item.id)
    video = ready / item.filename
    video.write_bytes(b'replacement')
    with pytest.raises(portfolio.PortfolioError, match='Видео изменилось'):
        portfolio.remove_ready_video(workspace, selection)
    assert video.read_bytes() == b'replacement'
    assert ReviewQueue(workspace).list(profile) == [item]

    video.unlink()
    portfolio.remove_ready_video(workspace, selection)
    assert ReviewQueue(workspace).list(profile) == []
    assert not uploads and not posts


def test_watch_removal_withdraws_pending_file_under_existing_lock(pending_workspace):
    workspace, profile, uploads, posts, _, _ = pending_workspace
    item, = stage(workspace, profile, names=('1.mp4',))
    ready = (workspace / 'ready').resolve()
    selection = portfolio.ReadyRemoval(profile, item.filename, ready, item_id=item.id)
    stop = Event()
    requests, results = Queue(), Queue()
    worker = Thread(target=portfolio.watch_profiles, args=(workspace, [profile], stop),
                    kwargs={'review_requests': requests})
    worker.start()
    try:
        requests.put(portfolio.RemovalRequest(selection, results.put))
        assert results.get(timeout=5) is None
        assert not stop.is_set()
    finally:
        stop.set()
        worker.join(5)
    assert not worker.is_alive()
    assert ReviewQueue(workspace).list(profile) == []
    assert (ready / 'removed' / item.filename).read_bytes() == b'1.mp4'
    assert not uploads and not posts
