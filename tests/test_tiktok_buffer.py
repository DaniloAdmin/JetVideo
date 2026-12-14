from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

import tiktok_buffer as route
from bot import BotError


@pytest.fixture
def setup(tmp_path, monkeypatch):
    credentials = tmp_path / '.env'
    credentials.write_text(
        'BUFFER_API_KEY=test\nR2_ENDPOINT=https://s3.example.invalid\n'
        'R2_ACCESS_KEY_ID=test\nR2_SECRET_ACCESS_KEY=test\n'
        'R2_BUCKET_NAME=test\nR2_PUBLIC_BASE_URL=https://cdn.example.invalid\n',
        encoding='utf-8',
    )
    video = tmp_path / 'clip.mp4'
    video.write_bytes(b'video test')
    account = route.BufferAccount('org-a', 'First organization', 'channel-a', 'alpha', 'Alpha', 'tt-id-a')
    records = {
        'org-a': [dict(id='channel-a', organizationId='org-a', serviceId='tt-id-a',
                       name='@alpha', displayName='Alpha', service='tiktok',
                       isDisconnected=False, isLocked=False, isQueuePaused=False, hasActiveMemberDevice=True)],
        'org-b': [dict(id='channel-b', organizationId='org-b', serviceId='tt-id-b',
                       name='beta', displayName=None, service='tiktok',
                       isDisconnected=False, isLocked=False, isQueuePaused=False)],
    }
    reply = {'__typename': 'PostActionSuccess', 'post': {
        'id': 'post-a', 'status': 'SCHEDULED', 'channelId': 'channel-a', 'schedulingType': 'automatic',
    }}
    seen = []

    def graphql(query, variables=None):
        if query == route.ORG_QUERY:
            return {'account': {'organizations': [{'id': 'org-a', 'name': 'First organization'},
                                                   {'id': 'org-b', 'name': 'Second organization'}]}}
        if query == route.CHANNELS_QUERY:
            return {'channels': records[variables['org']]}
        if query == route.CREATE_QUERY:
            seen.append(variables['input'])
            return {'createPost': reply}
        if query == route.POST_QUERY:
            return {'post': reply['post']}
        raise AssertionError(query)

    buffer = Mock()
    buffer.gql.side_effect = graphql
    storage = Mock(bucket='test')
    storage.upload.return_value = ('https://cdn.example.invalid/test.mp4', 'test-object')
    monkeypatch.setattr(route, 'BufferClient', Mock(return_value=buffer))
    monkeypatch.setattr(route, 'R2Client', Mock(return_value=storage))
    return credentials, video, account, records, reply, seen, buffer, storage


def send(setup, **kwargs):
    credentials, video, account, *_ = setup
    return route.publish_buffer_video(credentials, account, video, title='Description #test',
                                      thumbnail_ms=kwargs.pop('thumbnail_ms', None),
                                      confirmed=kwargs.pop('confirmed', True), **kwargs)


def test_lists_real_tiktok_accounts_across_organizations(setup):
    credentials, _, _, records, _, seen, _, storage = setup
    row = records['org-a'][0]
    records['org-a'].extend([
        dict(row, id='channel-c', service='instagram'),
        dict(row, id='channel-d', isDisconnected=True),
        dict(row, id='channel-e', isLocked=True),
        dict(row, id='channel-f', serviceId=None),
        dict(row, id='channel-g', organizationId='org-b'),
    ])
    assert [(a.username, a.channel_id) for a in route.list_buffer_accounts(credentials)] == [
        ('alpha', 'channel-a'), ('beta', 'channel-b')]
    assert not seen
    storage.upload.assert_not_called()


def test_confirmation_is_required_before_provider_calls(setup):
    *_, buffer, storage = setup
    with pytest.raises(route.BufferPublishError) as error:
        send(setup, confirmed=False)
    assert error.value.code == 'confirmation'
    buffer.gql.assert_not_called()
    storage.upload.assert_not_called()


def test_uses_exact_channel_and_cover_and_blocks_duplicate_after_restart(setup):
    credentials, _, account, _, _, seen, _, storage = setup
    progress = Mock()
    before = datetime.now(timezone.utc)
    result = send(setup, thumbnail_ms=123, on_progress=progress)
    assert result == route.BufferPublishResult('post-a', 'scheduled', None, 'automatic')
    assert [call.args for call in progress.call_args_list] == [('uploading',), ('submitting',)]
    record, = seen
    assert record['channelId'] == 'channel-a'
    assert record['text'] == 'Description #test'
    assert record['mode'] == 'customScheduled'
    assert record['assets'] == [{'video': {'url': 'https://cdn.example.invalid/test.mp4',
                                           'metadata': {'thumbnailOffset': 123}}}]
    remaining = datetime.fromisoformat(record['dueAt'].replace('Z', '+00:00')) - before
    assert timedelta(seconds=179) <= remaining <= timedelta(seconds=181)
    assert route.fetch_buffer_status(credentials, account, result.post_id) == result
    storage.s3.delete_object.assert_not_called()
    with pytest.raises(route.BufferPublishError) as duplicate:
        send(setup)
    assert duplicate.value.code == 'duplicate'
    assert duplicate.value.post_id == 'post-a'
    storage.upload.assert_called_once()


def test_rechecks_connection_after_upload(setup):
    _, _, _, records, _, seen, _, storage = setup

    def mutate(*_args):
        records['org-a'][0]['serviceId'] = 'reconnected-as-other'
        return 'https://cdn.example.invalid/test.mp4', 'test-object'

    storage.upload.side_effect = mutate
    with pytest.raises(route.BufferPublishError) as error:
        send(setup)
    assert error.value.code == 'target_changed'
    assert not seen
    storage.s3.delete_object.assert_called_once_with(Bucket='test', Key='test-object')


def test_explicit_rejection_allows_retry_and_cleans_only_its_own_upload(setup):
    _, _, _, _, reply, seen, _, storage = setup
    post = reply['post']
    reply.clear()
    reply.update(__typename='SomeMutationError', message='sensitive provider response')
    with pytest.raises(route.BufferPublishError) as error:
        send(setup)
    assert error.value.code == 'rejected' and not error.value.outcome_unknown
    assert 'sensitive' not in str(error.value)
    storage.s3.delete_object.assert_called_once_with(Bucket='test', Key='test-object')
    reply.update(__typename='PostActionSuccess', post=post)
    assert send(setup).post_id == 'post-a'
    assert seen[-1]['assets'] == [{'video': {'url': 'https://cdn.example.invalid/test.mp4'}}]


def test_ambiguous_result_keeps_object_and_never_sends_again(setup):
    *_, buffer, storage = setup
    original = buffer.gql.side_effect

    def graphql(query, variables=None):
        if query == route.CREATE_QUERY:
            raise BotError('sensitive provider response')
        return original(query, variables)

    buffer.gql.side_effect = graphql
    with pytest.raises(route.BufferPublishError) as first:
        send(setup)
    assert first.value.outcome_unknown and 'sensitive' not in str(first.value)
    with pytest.raises(route.BufferPublishError) as second:
        send(setup)
    assert second.value.outcome_unknown
    storage.upload.assert_called_once()
    storage.s3.delete_object.assert_not_called()


def test_wrong_channel_status_refused(setup):
    credentials, _, account, _, reply, *_ = setup
    reply['post']['channelId'] = 'channel-b'
    with pytest.raises(route.BufferPublishError) as error:
        route.fetch_buffer_status(credentials, account, 'post-a')
    assert error.value.code == 'status'


def test_exact_time_and_notification_status(setup):
    credentials, _, account, _, reply, seen, _, _ = setup
    plus_two = timezone(timedelta(hours=2))
    desired = (datetime.now(plus_two) + timedelta(days=1)).replace(hour=18, minute=35, second=0, microsecond=0)
    reply['post'].update(schedulingType='notification', dueAt=route.iso_utc(desired))
    result = send(setup, due_at=desired, scheduling_type='notification')
    record, = seen
    assert record['dueAt'] == route.iso_utc(desired)
    assert record['schedulingType'] == 'notification'
    assert result.scheduling_type == 'notification'
    assert result.notification_status is None

    reply['post'].update(status='sent', notificationStatus='notified')
    status = route.fetch_buffer_status(credentials, account, result.post_id)
    assert status.status == 'sent'
    assert status.scheduling_type == 'notification'
    assert status.notification_status == 'notified'


@pytest.mark.parametrize(('options', 'code'), [
    ({'due_at': datetime(2020, 1, 1)}, 'schedule_timezone'),
    ({'due_at': datetime(2020, 1, 1, tzinfo=timezone.utc)}, 'schedule_past'),
    ({'scheduling_type': 'private'}, 'scheduling_type'),
])
def test_invalid_schedule_rejected_before_provider(setup, options, code):
    *_, buffer, storage = setup
    with pytest.raises(route.BufferPublishError) as error:
        send(setup, **options)
    assert error.value.code == code
    buffer.gql.assert_not_called()
    storage.upload.assert_not_called()


def test_time_expiring_during_transfer_prevents_post_and_cleans_r2(setup, monkeypatch):
    _, _, _, _, _, seen, _, storage = setup
    now = datetime.now(timezone.utc)
    elapsed = iter((now, now, now + timedelta(minutes=2)))
    monkeypatch.setattr(route, '_now_utc', lambda: next(elapsed))
    with pytest.raises(route.BufferPublishError) as error:
        send(setup, due_at=now + timedelta(minutes=1))
    assert error.value.code == 'schedule_expired'
    assert not seen
    storage.upload.assert_called_once()
    storage.s3.delete_object.assert_called_once_with(Bucket='test', Key='test-object')


def test_notification_requires_registered_buffer_device(setup):
    _, _, _, records, _, seen, _, storage = setup
    records['org-a'][0]['hasActiveMemberDevice'] = False
    with pytest.raises(route.BufferPublishError) as error:
        send(setup, scheduling_type='notification')
    assert error.value.code == 'notification_device'
    assert not seen
    storage.upload.assert_not_called()
