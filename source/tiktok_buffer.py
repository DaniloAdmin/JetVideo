from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from unicodedata import category
from urllib.parse import urlsplit

from bot import buffer_disclosure, StorageError, BotError, BufferClient, R2Client, iso_utc, load_json, save_json
from credential_store import CredentialError, load_env
from i18n import tr
from media_files import VIDEO_EXTS, fingerprint, stable_file, video_id
from process_lock import WorkspaceBusy, exclusive_workspace


ORG_QUERY = 'query { account { organizations { id name } } }'
CHANNELS_QUERY = '''
query($org: OrganizationId!) {
  channels(input:{organizationId:$org}) {
    id organizationId serviceId name displayName service isDisconnected isLocked isQueuePaused hasActiveMemberDevice
  }
}'''
CREATE_QUERY = '''
mutation($input: CreatePostInput!) {
  createPost(input:$input) {
    __typename
    ... on PostActionSuccess { post { id status dueAt channelId schedulingType notificationStatus } }
    ... on MutationError { message }
  }
}'''
POST_QUERY = '''
query($id: PostId!) {
  post(input:{id:$id}) { id status dueAt channelId schedulingType notificationStatus }
}'''
R2_KEYS = ('R2_ENDPOINT', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY',
           'R2_BUCKET_NAME', 'R2_PUBLIC_BASE_URL')


@dataclass(frozen=True)
class BufferAccount:
    organization_id: str
    organization_name: str
    channel_id: str
    username: str
    display_name: str
    service_id: str = ''


@dataclass(frozen=True)
class BufferPublishResult:
    post_id: str
    status: str
    due_at: str | None
    scheduling_type: str | None = None
    notification_status: str | None = None


class BufferPublishError(RuntimeError):
    def __init__(self, message, *, code, outcome_unknown=False, post_id=None):
        super().__init__(tr(message))
        self.code = code
        self.outcome_unknown = outcome_unknown
        self.post_id = post_id


def _credentials(path, buffer_id='main'):
    try:
        if not Path(path).is_file():
            raise FileNotFoundError()
        values = load_env(Path(path))
    except CredentialError as exc:
        raise BufferPublishError(str(exc), code='credentials') from None
    except (OSError, UnicodeError):
        raise BufferPublishError('Файл настроек Buffer недоступен.', code='credentials') from None
    from credential_store import buffer_key
    key = buffer_key(values, buffer_id)
    if not key:
        raise BufferPublishError('В рабочем .env нет ключа Buffer.', code='credentials')
    return key, values


def _name(value):
    if not isinstance(value, str):
        return ''
    return ''.join(char for char in value if category(char) not in {'Cc', 'Cf'}).strip()[:128]


def _account_from_channel(record, org_id, org_name):
    if record.get('service') != 'tiktok' or record.get('isDisconnected') or record.get('isLocked'):
        return None
    identity = (record.get('organizationId'), record.get('id'), record.get('serviceId'))
    if identity[0] != org_id or not all(isinstance(value, str) and value.strip() for value in identity):
        return None
    username = _name(record.get('name')).lstrip('@')
    if not username or any(not (char.isalnum() or char in '._') for char in username):
        return None
    return BufferAccount(org_id, org_name, identity[1], username, _name(record.get('displayName')), identity[2])


def list_buffer_accounts(credentials_path: Path, buffer_id='main') -> tuple[BufferAccount, ...]:
    key, _ = _credentials(credentials_path, buffer_id)
    client = BufferClient(key)
    accounts = {}
    try:
        orgs = client.gql(ORG_QUERY)['account']['organizations']
        for org in orgs:
            org_id = org['id']
            org_name = _name(org.get('name')) or org_id
            for record in client.gql(CHANNELS_QUERY, {'org': org_id})['channels']:
                account = _account_from_channel(record, org_id, org_name)
                if account:
                    accounts[account.organization_id, account.channel_id] = account
    except (BotError, KeyError, AttributeError, TypeError, ValueError) as exc:
        if isinstance(exc, BotError) and exc.__cause__:
            reason = exc.__cause__
            import requests
            if isinstance(reason, requests.exceptions.SSLError):
                detail = 'Не удалось проверить сертификат HTTPS при подключении к Buffer.'
            elif isinstance(reason, requests.Timeout):
                detail = 'Buffer не ответил вовремя. Повтори запрос позже.'
            elif isinstance(reason, requests.ConnectionError):
                detail = 'Не удалось подключиться к Buffer. Проверь сеть и VPN.'
                for _ in range(8):
                    if isinstance(reason, FileNotFoundError):
                        detail = 'Отсутствует файл для подключения HTTPS. Обнови сборку JetVideo.'
                        break
                    reason = reason.__cause__ or reason.__context__
                    if reason is None:
                        break
            else:
                detail = 'Нет ответа Buffer. Проверь подключение.'
        elif isinstance(exc, BotError):
            detail = str(exc)
        else:
            detail = 'Неожиданный формат ответа Buffer • ' + type(exc).__name__
        raise BufferPublishError(detail, code='channels') from None
    return tuple(sorted(accounts.values(), key=lambda item: (item.username.casefold(),
                                                             item.organization_name.casefold(), item.channel_id)))


def _verify_target(client, account, scheduling_type):
    try:
        response = client.gql(CHANNELS_QUERY, {'org': account.organization_id})
        records = [row for row in response['channels'] if row.get('id') == account.channel_id]
        current = _account_from_channel(records[0], account.organization_id, account.organization_name) if len(records) == 1 else None
    except (BotError, KeyError, AttributeError, TypeError, ValueError):
        raise BufferPublishError('Не удалось проверить выбранный аккаунт Buffer.', code='verify_target') from None
    if current is None or current.service_id != account.service_id or current.username.casefold() != account.username.casefold():
        raise BufferPublishError('Аккаунт изменился или отключён. Обнови список Buffer и выбери аккаунт заново.',
                                 code='target_changed')
    if records[0].get('isQueuePaused'):
        raise BufferPublishError('Очередь этого аккаунта приостановлена в Buffer.', code='queue_paused')
    if scheduling_type == 'notification' and records[0].get('hasActiveMemberDevice') is not True:
        raise BufferPublishError('Включи уведомления в мобильном приложении Buffer для этого аккаунта.',
                                 code='notification_device')


def _is_https(value):
    try:
        url = urlsplit(value)
        return bool(url.scheme == 'https' and url.hostname and not url.username and not url.password
                    and not url.query and not url.fragment)
    except ValueError:
        return False


def _post_result(record, channel_id, *, expected_id=None, submitted_type=None):
    if not isinstance(record, dict) or record.get('channelId') != channel_id:
        raise ValueError()
    post_id = record.get('id')
    status = record.get('status')
    if not isinstance(post_id, str) or not post_id or (expected_id is not None and post_id != expected_id):
        raise ValueError()
    if not isinstance(status, str) or not status.strip():
        raise ValueError()
    status = status.casefold()
    due_at = record.get('dueAt')
    scheduling_type = record.get('schedulingType')
    if scheduling_type not in ('automatic', 'notification'):
        scheduling_type = None
    if scheduling_type and submitted_type and scheduling_type != submitted_type:
        raise ValueError()
    notification_status = record.get('notificationStatus')
    return BufferPublishResult(post_id, 'scheduled' if status == 'buffer' else status,
                               due_at if isinstance(due_at, str) else None,
                               scheduling_type or submitted_type,
                               notification_status if notification_status in ('notified', 'markedAsPublished') else None)


def fetch_buffer_status(credentials_path: Path, account: BufferAccount, post_id: str) -> BufferPublishResult:
    key, _ = _credentials(credentials_path)
    try:
        record = BufferClient(key).gql(POST_QUERY, {'id': post_id})['post']
        return _post_result(record, account.channel_id, expected_id=post_id)
    except (BotError, KeyError, TypeError, ValueError):
        raise BufferPublishError('Buffer не подтвердил статус публикации для выбранного аккаунта.',
                                 code='status') from None


def _existing_intent(marker):
    if not marker.exists():
        return
    try:
        intent = load_json(marker, {})
    except (BotError, OSError):
        intent = {}
    if isinstance(intent, dict) and intent.get('stage') == 'accepted' and intent.get('post_id'):
        raise BufferPublishError('Это видео уже передано в Buffer для выбранного аккаунта.',
                                 code='duplicate', post_id=intent['post_id'])
    raise BufferPublishError('У этого видео уже есть неподтверждённая отправка. Проверь очередь и историю в Buffer.',
                             code='outcome_unknown', outcome_unknown=True)


def _discard_upload(storage, object_key):
    if object_key:
        try:
            storage.s3.delete_object(Bucket=storage.bucket, Key=object_key)
        except Exception:
            pass


def _submit(client, account, title, url, thumbnail_ms, due_at, scheduling_type):
    asset = {'url': url}
    if thumbnail_ms is not None:
        asset['metadata'] = {'thumbnailOffset': thumbnail_ms}
    return client.gql(CREATE_QUERY, {'input': {
        'text': title, 'channelId': account.channel_id, 'schedulingType': scheduling_type,
        **buffer_disclosure(scheduling_type == 'automatic' and getattr(client, 'brand_organic', False)),
        'mode': 'customScheduled', 'dueAt': iso_utc(due_at), 'assets': [{'video': asset}],
    }})['createPost']


def _now_utc():
    return datetime.now(timezone.utc)


def _validate_due_at(due_at):
    if due_at is None:
        return None
    if not isinstance(due_at, datetime) or due_at.utcoffset() is None:
        raise BufferPublishError('Укажи время публикации с часовым поясом.', code='schedule_timezone')
    due_at = due_at.astimezone(timezone.utc)
    if due_at <= _now_utc():
        raise BufferPublishError('Указанное время уже прошло. Выбери новое время.', code='schedule_past')
    return due_at


def _under_lock(client, account, path, title, thumbnail_ms, storage, journal, on_progress, due_at, scheduling_type, cover_profile=None):
    marker_id = sha256(f'{account.channel_id}\0{account.service_id}\0{fingerprint(path)}'.encode()).hexdigest()
    marker = journal / f'{marker_id}.json'
    _existing_intent(marker)
    _verify_target(client, account, scheduling_type)
    _validate_due_at(due_at)
    object_key = None
    entered_buffer = False
    try:
        if on_progress:
            on_progress('uploading')
        try:
            if cover_profile:
                from covers import prepared
                with prepared(*cover_profile, path, thumbnail_ms) as (upload_path, thumbnail_ms):
                    url, object_key = storage.upload(upload_path, video_id(path))
            else:
                url, object_key = storage.upload(path, video_id(path))
        except StorageError as exc:
            raise BufferPublishError(str(exc), code='upload') from None
        except (BotError, OSError, ValueError):
            raise BufferPublishError('Не удалось загрузить видео в Cloudflare R2.', code='upload') from None
        if not _is_https(url):
            raise BufferPublishError('Публичный HTTPS-адрес видео в Cloudflare R2 недоступен.', code='upload')
        _verify_target(client, account, scheduling_type)
        now = _now_utc()
        if due_at is not None and due_at <= now:
            raise BufferPublishError('Выбранное время прошло во время загрузки. Выбери новое время.',
                                     code='schedule_expired')
        if due_at is None:
            due_at = now + timedelta(minutes=3)
        if on_progress:
            on_progress('submitting')
        intent = {'stage': 'pending', 'channel_id': account.channel_id,
                  'r2_key': object_key, 'r2_url': url, 'created_at': iso_utc(now), 'due_at': iso_utc(due_at),
                  'scheduling_type': scheduling_type}
        save_json(marker, intent)
        entered_buffer = True
        try:
            data = _submit(client, account, title, url, thumbnail_ms, due_at, scheduling_type)
            if isinstance(data, dict) and data.get('__typename') not in {None, 'PostActionSuccess'} and data.get('message'):
                marker.unlink(missing_ok=True)
                entered_buffer = False
                raise BufferPublishError('Buffer отклонил публикацию. Проверь доступ, очередь и параметры ролика.',
                                         code='rejected')
            if data.get('__typename') != 'PostActionSuccess':
                raise ValueError()
            result = _post_result(data.get('post'), account.channel_id, submitted_type=scheduling_type)
        except (BotError, AttributeError, KeyError, OSError, TypeError, ValueError):
            raise BufferPublishError('Buffer не подтвердил отправку. Проверь очередь и историю перед повтором.',
                                     code='outcome_unknown', outcome_unknown=True) from None
        try:
            save_json(marker, {**intent, 'stage': 'accepted', 'post_id': result.post_id, 'buffer_post_id': result.post_id})
        except OSError:
            pass
        return result
    finally:
        if not entered_buffer:
            _discard_upload(storage, object_key)


def publish_buffer_video(credentials_path: Path, account: BufferAccount, path: Path, *, title: str,
                         thumbnail_ms: int | None, confirmed: bool, on_progress=None, buffer_id='main', cover_profile=None,
                         due_at: datetime | None = None, scheduling_type: str = 'automatic',
                         brand_organic: bool = False) -> BufferPublishResult:
    if confirmed is not True:
        raise BufferPublishError('Подтверди отправку видео на выбранный аккаунт.', code='confirmation')
    if not isinstance(account, BufferAccount) or not account.service_id:
        raise BufferPublishError('Выбери TikTok-аккаунт из списка Buffer.', code='account')
    path = Path(path)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXTS:
        raise BufferPublishError('Выбери доступное видео MP4, MOV или WebM.', code='file')
    if not isinstance(title, str) or (thumbnail_ms is not None and
                                      (type(thumbnail_ms) is not int or thumbnail_ms < 0)):
        raise BufferPublishError('Проверь подпись и кадр обложки.', code='post_fields')
    if scheduling_type not in ('automatic', 'notification'):
        raise BufferPublishError('Выбери способ публикации в Buffer.', code='scheduling_type')
    due_at = _validate_due_at(due_at)
    key, credentials = _credentials(credentials_path, buffer_id)
    settings = [(credentials.get(name) or '').strip() for name in R2_KEYS]
    if not all(settings) or not _is_https(settings[0]) or not _is_https(settings[-1]):
        raise BufferPublishError('Проверь настройки Cloudflare R2 в рабочем .env.', code='r2_settings')
    journal = Path(credentials_path).parent / '.tiktok-preview-buffer'
    try:
        with stable_file(path, age_seconds=0), exclusive_workspace(journal):
            storage = R2Client(*settings, namespace=f'tiktok-preview-{account.channel_id}')
            storage.cleanup_root = Path(credentials_path).parent
            client = BufferClient(key)
            client.brand_organic = brand_organic
            return _under_lock(client, account, path, title, thumbnail_ms, storage, journal,
                               on_progress, due_at, scheduling_type, cover_profile)
    except WorkspaceBusy:
        raise BufferPublishError('Другая публикация из предпросмотра ещё обрабатывается.', code='busy') from None
    except (OSError, ValueError):
        raise BufferPublishError('Не удалось подготовить видео и сохранить журнал отправки.', code='local') from None
