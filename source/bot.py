from __future__ import annotations

from i18n import tr
import argparse
import hashlib
from itertools import groupby
import json
import os
import random
import re
import shutil
import sys
import time
import uuid
import threading
from media_files import (SERIES_CAPTION, SERIES_FILE, series_part_id, video_id,
                         video_number, fingerprint, stable_file, validate_folders)
from music_check import MusicCheckCancelled
from music_preflight import MusicPreflightBlocked, preflight_music
from profiles import DEFAULT_PROFILE_ID
from publication_review import ReviewError, ReviewItem, ReviewQueue, review_video, validate_review_fields
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path
from typing import Any

import mimetypes
from urllib.parse import quote

import requests
from botocore.exceptions import (
    BotoCoreError, ClientError, ConnectTimeoutError, EndpointConnectionError,
    NoCredentialsError, PartialCredentialsError, ProxyConnectionError, ReadTimeoutError, SSLError,
)
from credential_store import CredentialError, load_env
from threading import Event
from typing import Callable

BUFFER_API = "https://api.buffer.com"
VIDEO_EXTS = {".mp4", ".mov", ".webm"}
_log_callback: Callable[[str], None] | None = None
_log_context = threading.local()

def set_log_context(name: str = "") -> None:
    _log_context.name = name


def set_log_callback(callback: Callable[[str], None] | None) -> None:
    global _log_callback
    _log_callback = callback


PART_PATTERNS = [
    re.compile(r"\b(?:част[ьи]|частина|part)[ _-]*(\d+)\b", re.I),
    re.compile(r"\b(\d+)[ _-]*(?:част[ьи]|частина|part)\b", re.I),
]

class BotError(RuntimeError):
    pass

class PostRejected(BotError):
    pass

_secrets: set[str] = set()

def redact(value) -> str:
    text = str(value)
    hidden = tr('[скрыто]')
    for secret in sorted(_secrets, key=len, reverse=True):
        if secret:
            text = text.replace(secret, hidden)
    return re.sub(r'Bearer\s+[^\s"\']+', f'Bearer {hidden}', text, flags=re.I)

def log(msg: str) -> None:
    msg = redact(msg)
    prefix = f"[{_log_context.name}] " if getattr(_log_context, "name", "") else ""
    text = f"[{datetime.now().astimezone():%Y-%m-%d %H:%M:%S}] {prefix}{msg}"
    if _log_callback is not None:
        _log_callback(text + "\n")
    else:
        print(text, flush=True)

def load_json(path: Path, default: Any) -> Any:
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise BotError(
            tr('Повреждён JSON-файл: {0}. Операция остановлена. Восстанови файл из проверенной резервной копии. Не заменяй историю state.json пустой: это может привести к повторным публикациям.').format(path.resolve())
        ) from exc

def save_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open('w', encoding='utf-8') as stream:
        stream.write(json.dumps(data, ensure_ascii=False, indent=2))
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)

def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def part_from_text(text: str) -> int | None:
    series = SERIES_CAPTION.search(text or "")
    if series:
        return series_part_id(series[1], int(series[2]))
    for pattern in PART_PATTERNS:
        m = pattern.search(text or "")
        if m:
            return int(m.group(1))
    return None

def _video_order(row):
    part, path = row
    name = path.name.casefold()
    natural = tuple(int(s) if i % 2 else s for i, s in enumerate(re.split(r'(\d+)', name)))
    series = SERIES_FILE.fullmatch(path.stem)
    if series:
        return (1, series[1].lower(), int(series[2]), part, natural, name, path.name)
    return (0, '', min(part, 10**18), part if part < 10**18 else 0, natural, name, path.name)


def list_videos(folder: Path, *, include_originals=False) -> list[tuple[int, Path]]:
    if not folder.exists():
        return []
    rows = sorted(((video_id(p), p) for p in folder.iterdir()
                   if p.suffix.lower() in VIDEO_EXTS and p.is_file()), key=_video_order)
    if include_originals:
        return rows
    return [(n, p) for n, paths in video_groups(rows) for p in paths]


def video_groups(rows):
    """Keep every collision visible, except for an exact original/banner pair."""
    for part, group in groupby(rows, key=lambda row: row[0]):
        paths = [p for _, p in group]
        if len(paths) == 2 and video_number(paths[0]) is not None:
            plain, ad = sorted(paths, key=lambda p: len(p.stem))
            if ad.name.casefold() == f'{plain.stem}_with_ad{plain.suffix}'.casefold():
                paths = [ad]
        yield part, paths


def conflict_message(part, paths):
    number = video_number(paths[0]) if paths else None
    return tr('Конфликт номера {0}: {1}. Убери лишнее видео или измени номер.').format(
        number if number is not None else part, ', '.join(p.name for p in paths))


def file_revision(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

def episode_for(config: dict[str, Any], part: int) -> tuple[int, int]:
    for row in config.get("episode_ranges", []):
        if int(row["from"]) <= part <= int(row["to"]):
            return int(row["season"]), int(row["episode"])
    default = config.get("default_episode")
    if default:
        return int(default["season"]), int(default["episode"])
    raise BotError(tr('Для части {0} не указан сезон/серия в config.json').format(part))

DEFAULT_CAPTION_TEMPLATES = ["{filename}\n\n{hashtags}"]

DEFAULT_HASHTAG_SETS = [[]]

def series_caption(text: str, filename: str) -> str:
    series = SERIES_FILE.fullmatch(Path(filename).stem)
    if not series:
        return text
    text = SERIES_CAPTION.sub('', text).rstrip()
    reference = f'[{series[1]} / {int(series[2])}]'
    return f'{text}\n\n{reference}' if text else reference


def caption_for(config: dict[str, Any], part: int, filename: str = '') -> str:
    series = SERIES_FILE.fullmatch(Path(filename).stem)
    if series:
        part = int(series[2])
    templates = config.get("caption_templates") or DEFAULT_CAPTION_TEMPLATES
    tag_sets = config.get("hashtag_sets") or [config.get('hashtags', [])]

    override = (config.get("part_overrides") or {}).get(str(part), {})
    template = override.get("caption_template") or random.choice(templates)
    season, episode = ('', '')
    if re.search(r'\{(?:season|episode)(?:[!:}]|$)', template):
        season, episode = episode_for(config, part)
    tags = override.get("hashtags") or random.choice(tag_sets)
    if isinstance(tags, str):
        tags_text = tags.strip()
    else:
        tags_text = " ".join(tags)

    text = template.format(
        part=part if part < 10**18 else '', season=season, episode=episode,
        filename=Path(filename).stem if filename else str(part), hashtags=tags_text
    ).strip()
    return series_caption(text, filename)

def buffer_disclosure(enabled):
    if enabled is True:
        return {'metadata': {'tiktok': {'isBrandOrganic': True, 'isBrandedContent': False}}}
    return {}


class BufferClient:
    brand_organic = False

    def __init__(self, key: str):
        self.key = key

    def gql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            r = requests.post(
            BUFFER_API,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            json={"query": query, "variables": variables or {}},
            timeout=45,
            )
        except requests.RequestException as exc:
            raise BotError(tr('Нет ответа Buffer. Проверь сеть; результат отправки будет сверен перед повтором.')) from exc
        if r.status_code in (401, 403):
            raise BotError(tr('Buffer: проверь API-ключ и права доступа (HTTP 401/403).'))
        if r.status_code == 429:
            raise BotError(tr('Buffer: лимит запросов. Повтори позже; Retry-After: ') + str(r.headers.get('Retry-After', tr('не указан'))))
        try:
            payload = r.json()
        except Exception:
            raise BotError(tr('Buffer HTTP {0}: некорректный ответ сервиса').format(r.status_code))
        if r.status_code >= 400 or payload.get("errors"):
            raise BotError(tr('Buffer: ошибка запроса (HTTP {0}); проверь права, параметры и лимиты в Buffer.').format(r.status_code))
        return payload.get("data", {})

    def organizations(self):
        q = """query { account { organizations { id name ownerEmail } } }"""
        return self.gql(q)["account"]["organizations"]

    def channels(self, org_id: str):
        q = """query($org: OrganizationId!) { channels(input:{organizationId:$org}) { id name displayName service isQueuePaused } }"""
        return self.gql(q, {"org": org_id})["channels"]

    def posts_paginated(self, org_id: str, channel_id: str, statuses: list[str],
                        *, include_metrics: bool = False, max_pages: int = 100):
        allowed = {'draft', 'needs_approval', 'scheduled', 'sending', 'sent', 'error'}
        if not statuses or set(statuses) - allowed:
            raise BotError(tr('Неподдерживаемые статусы Buffer'))
        status_expr = ','.join(statuses)
        extra = 'metrics { type name value unit } metricsUpdatedAt' if include_metrics else ''
        q = f"""
        query($org: OrganizationId!, $channel: ChannelId!, $after: String) {{
          posts(first:100, after:$after, input:{{organizationId:$org,
            sort:[{{field:dueAt,direction:desc}},{{field:createdAt,direction:desc}}],
            filter:{{status:[{status_expr}], channelIds:[$channel]}}}}) {{
            edges {{ node {{ id text status dueAt sentAt createdAt channelId {extra} }} }}
            pageInfo {{ hasNextPage endCursor }}
          }}
        }}"""
        posts = []
        cursor = None
        seen = set()
        for _ in range(max_pages):
            data = self.gql(q, {'org': org_id, 'channel': channel_id, 'after': cursor})['posts']
            if not isinstance(data.get('edges'), list) or not isinstance((data.get('pageInfo') or {}).get('hasNextPage'), bool):
                raise BotError(tr('Buffer вернул неполный список; вывод об отсутствии постов запрещён.'))
            nodes = [e['node'] for e in data['edges']]
            if any(not p.get('id') or not p.get('status') for p in nodes):
                raise BotError(tr('Buffer вернул неполные записи; сверка отменена.'))
            posts.extend(nodes)
            page = data.get('pageInfo') or {}
            if not page.get('hasNextPage'):
                return posts
            next_cursor = page.get('endCursor')
            if not next_cursor or next_cursor in seen:
                raise BotError(tr('Buffer вернул зацикленную или неполную пагинацию. Синхронизация отменена'))
            seen.add(next_cursor)
            cursor = next_cursor
        raise BotError(tr('Слишком много страниц Buffer. Увеличь лимит в настройках разработчика: результаты не полные'))

    def posts(self, org_id: str, channel_id: str, statuses: list[str]):
        return self.posts_paginated(org_id, channel_id, statuses)

    def create_video_post(self, channel_id: str, text: str, url: str, due_at: datetime, thumb_ms: int):
        q = """
        mutation($input: CreatePostInput!) {
          createPost(input:$input) {
            __typename
            ... on PostActionSuccess { post { id text status dueAt channelId } }
            ... on MutationError { message }
          }
        }"""
        inp = {
            "text": text,
            "channelId": channel_id,
            "schedulingType": "automatic",
            "mode": "customScheduled",
            "dueAt": iso_utc(due_at),
            **buffer_disclosure(self.brand_organic),
            "assets": [{"video": {"url": url, "metadata": {"thumbnailOffset": int(thumb_ms)}}}],
        }
        result = self.gql(q, {"input": inp})["createPost"]
        if result.get("__typename") != "PostActionSuccess":
            if result.get('__typename') and result.get('message'):
                raise PostRejected(tr('Buffer отклонил пост: ') + redact(result['message']))
            raise BotError(tr('Buffer не подтвердил результат createPost.'))
        return result["post"]

class StorageError(BotError):
    pass


def r2_list_error(exc):
    prefix = 'R2 · проверка объёма (ListObjectsV2)'
    if isinstance(exc, ClientError):
        status = exc.response.get('ResponseMetadata', {}).get('HTTPStatusCode')
        code = exc.response.get('Error', {}).get('Code')
        hints = {
            'AccessDenied': 'доступ к списку файлов запрещён. Проверь, что ключ R2 разрешён для этого бакета.',
            'InvalidAccessKeyId': 'R2 не узнаёт Access Key ID. Сверь, что ключ и endpoint относятся к одному аккаунту Cloudflare.',
            'SignatureDoesNotMatch': 'R2 отклонил подпись. Сверь пару Access Key ID и Secret Access Key и адрес S3.',
            'NoSuchBucket': 'бакет не найден. Сверь имя бакета и адрес S3 в Cloudflare.',
            'RequestTimeTooSkewed': 'время компьютера отличается от времени сервера. Синхронизируй часы Windows.',
            'ExpiredToken': 'срок действия токена истёк.',
            'SlowDown': 'R2 ограничил частоту запросов. Повтори проверку чуть позже.',
            'PermanentRedirect': 'R2 требует другой адрес S3. Скопируй endpoint из настроек бакета, включая регион, если он указан.',
            'AuthorizationHeaderMalformed': 'R2 отклонил параметры авторизации. Сверь адрес S3 и регион бакета.',
        }
        details = [f'HTTP {status}'] if type(status) is int else []
        if isinstance(code, str) and code in hints:
            details.append(code)
            hint = hints[code]
        else:
            hint = 'сервер отклонил запрос. Проверь S3 endpoint и параметры подключения.'
        suffix = ' · '.join([prefix, *details])
        return f'{suffix}. {hint}'
    if isinstance(exc, SSLError):
        detail = 'не удалось проверить TLS-сертификат или установить защищённое соединение.'
    elif isinstance(exc, ProxyConnectionError):
        detail = 'не удалось подключиться через прокси.'
    elif isinstance(exc, (ConnectTimeoutError, ReadTimeoutError)):
        detail = 'истекло время ожидания ответа от R2.'
    elif isinstance(exc, EndpointConnectionError):
        detail = 'не удалось подключиться к S3 endpoint. Проверь адрес и доступ к сети.'
    elif isinstance(exc, (NoCredentialsError, PartialCredentialsError)):
        detail = 'отсутствует или неполная пара ключей R2.'
    else:
        detail = 'клиент R2 не смог выполнить запрос.'
    return f'{prefix}. {detail}'


class R2Client:
    cleanup_root = None
    limit = 10_000_000_000
    upload_lock = threading.Lock()

    def usage(self):
        try:
            pages = self.s3.get_paginator('list_objects_v2').paginate(Bucket=self.bucket)
            return sum(obj['Size'] for page in pages for obj in page.get('Contents', []))
        except (BotoCoreError, ClientError, OSError) as exc:
            raise StorageError(r2_list_error(exc)) from exc

    def check_space(self, size=0):
        used = self.usage()
        if size and used + size > self.limit and self.cleanup_root is not None:
            from r2_cleanup import run_automatic
            run_automatic(self.cleanup_root, self)
            used = self.usage()
        info = f'R2 · {used / 1e9:.3f} из 10 ГБ'
        if used >= self.limit:
            raise StorageError(info + ' · Достигнут порог. Освободи место в бакете.')
        if used + size > self.limit:
            raise StorageError(info + f' · Для видео нужно {size / 1e6:.1f} МБ. Загрузка остановлена.')
        if used + size >= self.limit * 0.9:
            log('⚠ ' + info + ' · Осталось мало места')
        return used


    def __init__(
        self,
        endpoint: str,
        access_key_id: str,
        secret_access_key: str,
        bucket: str,
        public_base_url: str,
        namespace: str = "default",
    ):
        import boto3
        from boto3.s3.transfer import TransferConfig
        from botocore.config import Config

        self.bucket = bucket
        self.namespace = re.sub(r"[^A-Za-z0-9_-]", "_", namespace)[:64] or "default"
        self.public_base_url = public_base_url.rstrip("/")
        self.s3 = boto3.session.Session().client(
            "s3",
            endpoint_url=endpoint.rstrip("/"),
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
            config=Config(
                connect_timeout=15, read_timeout=60, retries={'max_attempts': 3},
                request_checksum_calculation='when_required', response_checksum_validation='when_required'),
        )
        self.transfer = TransferConfig(
            multipart_threshold=64 * 1024 * 1024,
            multipart_chunksize=16 * 1024 * 1024,
            max_concurrency=4,
            use_threads=True,
        )

    def public_url(self, key: str) -> str:
        return f"{self.public_base_url}/{quote(key, safe='/')}"

    def upload(self, path: Path, part: int) -> tuple[str, str]:
        with self.upload_lock:
            self.check_space(path.stat().st_size)
            return self._upload(path, part)

    def _upload(self, path: Path, part: int):
        ext = path.suffix.lower() or ".mp4"
        key = f"multibott/{self.namespace}/jojo_part_{part}_{uuid.uuid4().hex[:12]}{ext}"
        size = path.stat().st_size
        mime = mimetypes.guess_type(path.name)[0] or "video/mp4"

        log(f"R2: {path.name} ({size/1024/1024:.1f} MB)")

        try:
            self.s3.upload_file(
                str(path),
                self.bucket,
                key,
                ExtraArgs={"ContentType": mime},
                Config=self.transfer,
            )
        except (BotoCoreError, ClientError) as exc:
            raise BotError(tr('R2: не удалось загрузить видео. Проверь сеть, ключи и права на bucket.')) from exc

        url = self.public_url(key)

        try:
            r = requests.head(url, allow_redirects=True, timeout=30)
            if r.status_code >= 400:
                r = requests.get(
                    url,
                    headers={"Range": "bytes=0-0"},
                    stream=True,
                    allow_redirects=True,
                    timeout=30,
                )
            if r.status_code >= 400:
                raise BotError(
                    tr('R2 файл загрузился, но публичный URL недоступен (HTTP {0}): {1}').format(r.status_code, url)
                )
        except requests.RequestException as exc:
            raise BotError(tr('Не удалось проверить публичный R2 URL: {0}').format(exc)) from exc

        log(tr('✓ Загружено в R2: {0}').format(path.name))
        return url, key

    def delete(self, key: str) -> bool:
        try:
            self.s3.delete_object(Bucket=self.bucket, Key=key)
            return True
        except Exception as exc:
            log(tr('Не удалось удалить R2-копию {0}: {1}').format(key, exc))
            return False

    def check_access(self) -> None:
        key = f"multibott/__check_{int(time.time())}.txt"
        body = b"multibott-r2-check"
        try:
            self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType="text/plain",
            )
        except (BotoCoreError, ClientError) as exc:
            raise BotError(f"R2 credentials/bucket error: {exc}") from exc

        url = self.public_url(key)
        try:
            r = requests.get(url, timeout=30)
            if r.status_code != 200 or r.content != body:
                raise BotError(
                    tr('R2 API работает, но публичный URL не работает: HTTP {0}, {1}').format(r.status_code, url)
                )
        finally:
            try:
                self.s3.delete_object(Bucket=self.bucket, Key=key)
            except Exception:
                pass

        log(tr('R2 OK: запись, публичное чтение и удаление работают.'))


_queue_samples = {}

def queue_key(root, config):
    return (Path(root).resolve(), *(config.get(k) for k in (
        'buffer_id','target_tiktok_channel','target_tiktok_channel_id','buffer_organization_name')))

def queue_sample(root, config):
    return _queue_samples.get(queue_key(root, config))


class Bot:
    def __init__(self, root: Path, *, credentials_path: Path | None = None, profile_id: str = "default",
                 stop_event: Event | None = None):
        self.root = Path(root)
        self.profile_id = profile_id
        credentials_path = credentials_path or self.root / '.env'
        self.reviews = ReviewQueue(credentials_path.parent)
        self.review_profile_id = DEFAULT_PROFILE_ID if profile_id == 'default' else profile_id
        try:
            credentials = load_env(credentials_path)
        except CredentialError as exc:
            raise BotError(str(exc)) from None
        self.stop_event = stop_event
        self.check_music = (credentials.get('ACR_CHECK_WATCH') or '').strip() == '1'
        self.music_credentials = {
            key: credentials.get(key) for key in ('ACRCLOUD_TOKEN', 'ACRCLOUD_REGION', 'ACRCLOUD_CONTAINER_ID')
        }
        token = (self.music_credentials['ACRCLOUD_TOKEN'] or '').strip()
        if token:
            _secrets.add(token)
        self.config = load_json(root / "config.json", {})
        if not self.config:
            raise BotError(tr('Нет config.json'))
        if not isinstance(self.config, dict):
            raise BotError(tr('Некорректная структура config.json: {0}').format(self.root / 'config.json'))

        self.state_path = root / "state.json"
        self.state = load_json(self.state_path, {"items": {}})
        if (not isinstance(self.state, dict)
                or not isinstance(self.state.get('items'), dict)
                or any(not isinstance(item, dict) for item in self.state['items'].values())):
            raise BotError(
                tr('Некорректная структура истории: {0}. Операция остановлена. Восстанови историю из проверенной резервной копии.').format(self.state_path.resolve())
            )

        self.ready, self.scheduled, self.posted = validate_folders(root, self.config)
        for d in (self.ready, self.scheduled, self.posted):
            d.mkdir(parents=True, exist_ok=True)

        connection=self.config.get('buffer_id','main')
        self.zernio = connection == 'zernio'
        self.direct_upload = connection in ('pfm','zernio')
        self.provider = {'pfm':'Post for Me','zernio':'Zernio'}.get(connection,'Buffer')
        if self.direct_upload:
            import zernio, postforme
            self.buffer = zernio.Client(credentials) if self.zernio else postforme.Client(credentials, self.config.get('pfm_privacy'))
            self.r2 = None
            self.org = self.channel = None
            return
        from credential_store import buffer_key
        vals = {
            "BUFFER_API_KEY": buffer_key(credentials, self.config.get('buffer_id', 'main')),
            "R2_ENDPOINT": (credentials.get("R2_ENDPOINT") or "").strip(),
            "R2_ACCESS_KEY_ID": (credentials.get("R2_ACCESS_KEY_ID") or "").strip(),
            "R2_SECRET_ACCESS_KEY": (credentials.get("R2_SECRET_ACCESS_KEY") or "").strip(),
            "R2_BUCKET_NAME": (credentials.get("R2_BUCKET_NAME") or "").strip(),
            "R2_PUBLIC_BASE_URL": (credentials.get("R2_PUBLIC_BASE_URL") or "").strip(),
        }
        missing = [k for k, v in vals.items() if not v]
        if missing:
            raise BotError(tr('Не заполнены в .env: ') + ", ".join(missing))

        _secrets.update(vals[k] for k in ('BUFFER_API_KEY', 'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY'))

        self.buffer = BufferClient(vals["BUFFER_API_KEY"])
        self.buffer.brand_organic = self.config.get("buffer_brand_organic") is True
        self.r2 = R2Client(
            vals["R2_ENDPOINT"],
            vals["R2_ACCESS_KEY_ID"],
            vals["R2_SECRET_ACCESS_KEY"],
            vals["R2_BUCKET_NAME"],
            vals["R2_PUBLIC_BASE_URL"],
            namespace=self.profile_id,
        )
        self.r2.cleanup_root = credentials_path.parent
        self.org = None
        self.channel = None

    def resolve(self, *, allow_paused: bool = False):
        orgs = self.buffer.organizations()
        wanted_org_id = str(self.config.get("buffer_organization_id", "")).strip()
        wanted_org = self.config.get("buffer_organization_name", "").strip().lower()
        if wanted_org_id:
            matches = [o for o in orgs if o["id"] == wanted_org_id]
            if not matches:
                raise BotError(tr('Организация Buffer с ID {0} не найдена. Проверь аккаунт.').format(wanted_org_id))
            self.org = matches[0]
        elif wanted_org:
            matches = [o for o in orgs if o["name"].strip().lower() == wanted_org]
            if not matches:
                raise BotError(tr('Organization не найдена. Доступно: {0}').format([o['name'] for o in orgs]))
            self.org = matches[0]
        elif len(orgs) == 1:
            self.org = orgs[0]
        else:
            raise BotError(tr('Укажи buffer_organization_name. Доступно: {0}').format([o['name'] for o in orgs]))

        channels = self.buffer.channels(self.org["id"])
        tt = [c for c in channels if str(c.get("service", "")).lower() == "tiktok"]
        wanted_id = str(self.config.get("target_tiktok_channel_id", "")).strip()
        wanted = self.config.get("target_tiktok_channel", "").strip().lower().lstrip("@")
        if self.direct_upload and not wanted_id:
            raise BotError('Выбери канал из списка в параметрах профиля')
        if wanted_id:
            matches = [c for c in tt if str(c.get("id")) == wanted_id]
            if not matches:
                raise BotError(tr('TikTok-канал с ID {0} больше не доступен. Проверь привязку профиля.').format(wanted_id))
            self.channel = matches[0]
        elif wanted:
            matches = [c for c in tt if wanted in {str(c.get("name","")).lower().lstrip("@"), str(c.get("displayName", "")).lower().lstrip("@")}]
            if not matches:
                raise BotError(tr("TikTok '{0}' не найден. Доступно: {1}").format(wanted, [(c.get('name'), c.get('displayName')) for c in tt]))
            self.channel = matches[0]
        else:
            raise BotError(tr('TikTok-канал не привязан. Открой «Аккаунты» → «Привязать Buffer» и выбери канал.'))

        if self.channel.get("isQueuePaused") and not allow_paused:
            raise BotError(tr('Очередь TikTok-канала в Buffer стоит на паузе'))
        if getattr(self, 'check_watch_channel', None):
            self.check_watch_channel(self.profile_id, self.channel['id'])
        log(f"{self.provider} OK: {self.org['name']} -> {self.channel.get('displayName') or self.channel.get('name')}")

    def all_posts(self):
        posts = self.buffer.posts(self.org["id"], self.channel["id"], ["scheduled", "sending", "sent", "error", "draft", "needs_approval"])
        _queue_samples[queue_key(self.root,self.config)] = dict(
            count=sum(p.get('status') in ('scheduled','sending') for p in posts),
            at=datetime.now(timezone.utc).isoformat(),service=self.provider)
        return posts

    def queueStatus(self):
        self.resolve(allow_paused=True)
        self.all_posts()

    def _sync_file(self, item, status, part, *, manual_sync):
        """Never claim a file from ready by its name alone."""
        name = Path(item.get('filename') or '').name
        source_name = Path(item.get('source_filename') or name).name
        if not name or not source_name:
            return
        scheduled = self.scheduled / name
        source = scheduled
        if not scheduled.is_file():
            if status == 'error' or item.get('ready_pending') is False:
                return
            source = self.ready / source_name
            if not source.is_file():
                return
        if status == 'sent':
            target = self.posted / source.name
            if target.exists():
                target = self.posted / f'{source.stem}_{uuid.uuid4().hex[:8]}{source.suffix}'
        elif status == 'error':
            target = self.ready / source_name
        elif status in ('scheduled', 'sending', 'draft', 'needs_approval') and source != scheduled:
            target = scheduled
        else:
            return
        if target.exists():
            log(tr('⚠ {0}: файл назначения уже существует. Перемещение отменено.').format(target.name))
            return
        try:
            with stable_file(source, 0):
                revision = file_revision(source)
                # Explicit sync supports old scheduled archives without hashes.
                # This exception must never apply to the input folder.
                digest = item.get('sha256')
                legacy = manual_sync and source == scheduled and not digest
                if not legacy and (not digest or fingerprint(source) != digest):
                    log(tr('⚠ {0}: содержимое не подтверждено историей. Файл оставлен на месте.').format(source.name))
                    return
            if file_revision(source) != revision or target.exists():
                raise OSError(tr('Файл изменился во время проверки.'))
            shutil.move(str(source), str(target))
        except OSError as exc:
            log(f'⚠ {source.name}: {exc}')
            return
        item['ready_pending'] = False
        if status == 'sent':
            log(tr('✓ Часть {0} опубликована -> posted/').format(part) + f' · {target.name}')
        elif status == 'error':
            log(tr('⚠ Часть {0}: Buffer error, файл возвращён в ready/').format(part))
        return True

    def reconcile(self, posts, *, manual_sync=False):
        for key, item in self.state.get('items', {}).items():
            if item.get('status') not in ('submitting', 'uncertain'):
                continue
            matches = [p for p in posts if p.get('text') == item.get('caption')
                       and parse_dt(p.get('dueAt')) == parse_dt(item.get('due_at'))
                       and p.get('channelId', self.channel['id']) == self.channel['id']]
            if len(matches) == 1:
                item['buffer_post_id'] = matches[0]['id']
                item['status'] = matches[0]['status']
                log(tr('✓ Восстановлен ответ сервиса для {0}').format(item.get('filename', key)))
            else:
                item['status'] = 'uncertain'
                log(tr('⚠ {0}: результат отправки не подтверждён. Автоповтор заблокирован; проверь сервис и TikTok.').format(item.get('filename', key)))
            save_json(self.state_path, self.state)
        by_id = {p["id"]: p for p in posts}
        changed = False
        for part, item in list(self.state.get("items", {}).items()):
            post = by_id.get(item.get("buffer_post_id"))
            if not post:
                continue
            status = post.get("status")
            if item.get("status") == "sent" and status != "sent":
                log(tr('⚠ Часть {0}: локально уже опубликована, сервис показывает {1}. Не меняю статус опубликованного ролика автоматически').format(part, status))
                continue
            if item.get("status") != status:
                item["status"] = status
                changed = True
            if self._sync_file(item, status, part, manual_sync=manual_sync):
                changed = True
            if status == "sent":
                if post.get('sentAt') and item.get('sent_at') != post['sentAt']:
                    item['sent_at'] = post['sentAt']
                    changed = True
                if self.r2 and self.config.get("cleanup_r2_after_sent", True) and item.get("r2_key") and not item.get("r2_cleaned"):
                    if self.r2.delete(item["r2_key"]) is not False:
                        item["r2_cleaned"] = True
                        changed = True
        if changed:
            save_json(self.state_path, self.state)

    def restore_deleted_from_buffer(self, parts: list[int]) -> dict[str, list[int]]:
        self.resolve(allow_paused=True)
        if not parts:
            raise BotError(tr('Выбери хотя бы одну часть в истории публикаций'))
        if len(parts) != len(set(parts)) or any(not isinstance(n, int) or n <= 0 for n in parts):
            raise BotError(tr('Некорректный список частей для возврата'))

        all_live = self.buffer.posts(self.org["id"], self.channel["id"],
                                     ["scheduled", "sending", "sent", "error", "draft", "needs_approval"])
        self.reconcile(all_live)
        active = [p for p in all_live if p.get('status') in ('scheduled', 'sending', 'draft', 'needs_approval')]
        sent = [p for p in all_live if p.get('status') == 'sent']
        by_id = {str(p.get("id")): p for p in all_live}
        active_parts = {n for p in active if (n := part_from_text(p.get("text", ""))) is not None}
        sent_parts = {n for p in sent if (n := part_from_text(p.get("text", ""))) is not None}

        results: dict[str, list[int]] = {"restored": [], "skipped": []}
        for part in parts:
            key = str(part)
            item = self.state.get("items", {}).get(key)
            if not item or item.get("status") not in ("scheduled", "sending", "submitting", "uncertain", "error"):
                log(tr('Часть {0}: возврат доступен только для статуса «Запланировано/Отправка»').format(part))
                results["skipped"].append(part)
                continue
            original = by_id.get(str(item.get("buffer_post_id")))
            if original is not None:
                log(tr('⛔ Часть {0}: пост всё ещё в сервисе (статус {1}). Ничего не изменено').format(part, original.get('status')))
                results["skipped"].append(part)
                continue
            if part in active_parts or part in sent_parts:
                log(tr('⛔ Часть {0}: найден другой действующий или опубликованный пост с этим номером. Ничего не изменено').format(part))
                results["skipped"].append(part)
                continue

            original_name = Path(str(item.get("filename", ""))).name
            if not original_name or original_name in (".", ".."):
                log(tr('⚠ Часть {0}: имя исходного файла отсутствует').format(part))
                results["skipped"].append(part)
                continue
            scheduled_file = self.scheduled / original_name
            ready_matches = [path for n, path in list_videos(self.ready) if n == part]
            if len(ready_matches) > 1:
                log('⚠ ' + conflict_message(part, ready_matches))
                results["skipped"].append(part)
                continue
            existing_ready = next(iter(ready_matches), None)
            if not scheduled_file.is_file() and existing_ready is None:
                log(tr('⚠ Часть {0}: файл не найден ни в scheduled, ни в ready').format(part))
                results["skipped"].append(part)
                continue
            if scheduled_file.is_file():
                if existing_ready is None and not (self.ready / original_name).exists():
                    shutil.move(str(scheduled_file), str(self.ready / original_name))
                else:
                    backup_dir = self.root / "recovery_backups"
                    backup_dir.mkdir(exist_ok=True)
                    dest = backup_dir / original_name
                    if dest.exists():
                        dest = backup_dir / f"{Path(original_name).stem}_{uuid.uuid4().hex[:8]}{Path(original_name).suffix}"
                    shutil.move(str(scheduled_file), str(dest))
                    log(tr('Часть {0}: дубль из scheduled сохранён в recovery_backups/').format(part))
            now = datetime.now(timezone.utc).isoformat()
            self.state.setdefault("recovery_history", []).append({
                "part": part, "old_buffer_post_id": item.get("buffer_post_id"),
                "old_status": item.get("status"), "recovered_at": now,
                "reason": "Manual recovery: Buffer post not found in queried statuses",
            })
            item["status"] = "returned"
            item["returned_at"] = now
            save_json(self.state_path, self.state)
            results["restored"].append(part)
            log(tr('↩ Часть {0}: возвращена в ready; теперь её можно снова поставить в очередь').format(part))
        log(tr('Возврат завершён: {0} возвращено, {1} пропущено. Публикации не создавались.').format(len(results['restored']), len(results['skipped'])))
        return results

    def sync(self):
        self.resolve(allow_paused=True)
        self.reconcile(self.all_posts())
        log(tr('Сверка очереди завершена. Новые публикации не создавались.'))

    def occupied_parts(self, posts):
        out = set()
        for p in posts:
            n = part_from_text(p.get("text", ""))
            if n is not None:
                out.add(n)
        for k, v in self.state.get("items", {}).items():
            if v.get("status") in {"uploaded", "submitting", "uncertain", "scheduled", "sending", "sent", "draft", "needs_approval", "error"}:
                try: out.add(int(k))
                except ValueError: pass
        return out

    def local_tz(self):
        name = str(self.config.get("timezone", "Europe/Kyiv")).strip()
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            raise BotError(tr('Неизвестный часовой пояс: {0}. Укажи IANA-имя, например Europe/Kyiv.').format(name))

    @staticmethod
    def _hm(value: str) -> tuple[int, int]:
        try:
            h, m = value.split(":", 1)
            h, m = int(h), int(m)
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
            return h, m
        except Exception:
            raise BotError(tr('Некорректное время окна: {0!r}. Нужно HH:MM').format(value))

    def daily_windows(self):
        rows = self.config.get("daily_windows") or [
            {"start": "11:30", "end": "13:00"},
            {"start": "19:30", "end": "21:30"},
        ]
        windows = []
        for row in rows:
            sh, sm = self._hm(str(row["start"]))
            eh, em = self._hm(str(row["end"]))
            if (eh, em) <= (sh, sm):
                raise BotError(tr('Окна публикаций через полночь пока не поддерживаются'))
            windows.append(((sh, sm), (eh, em)))
        windows.sort(key=lambda x: x[0])
        return windows

    def _slot_key(self, dt: datetime):
        local = dt.astimezone(self.local_tz())
        for idx, (start_hm, end_hm) in enumerate(self.daily_windows()):
            start = local.replace(hour=start_hm[0], minute=start_hm[1], second=0, microsecond=0)
            end = local.replace(hour=end_hm[0], minute=end_hm[1], second=0, microsecond=0)
            if start <= local < end:
                return (local.date().isoformat(), idx)
        return None

    def used_window_slots(self, posts):
        used = set()
        for p in posts:
            if p.get("status") not in {"scheduled", "sending", "sent"}:
                continue
            dt = parse_dt(p.get("dueAt") or p.get("sentAt"))
            if dt:
                key = self._slot_key(dt)
                if key:
                    used.add(key)
        for item in self.state.get('items', {}).values():
            if item.get('status') in ('submitting', 'uncertain'):
                dt = parse_dt(item.get('due_at'))
                if dt and (key := self._slot_key(dt)):
                    used.add(key)
        return used

    def next_due(self, cursor: datetime, used_slots: set[tuple[str, int]]):
        tz = self.local_tz()
        now_local = datetime.now(tz)
        lead = timedelta(minutes=int(self.config.get("minimum_schedule_lead_minutes", 15)))
        earliest = max(cursor.astimezone(tz), now_local + lead)
        windows = self.daily_windows()

        for day_offset in range(366):
            day = earliest.date() + timedelta(days=day_offset)
            for idx, (start_hm, end_hm) in enumerate(windows):
                key = (day.isoformat(), idx)
                if key in used_slots:
                    continue

                start = datetime(day.year, day.month, day.day, start_hm[0], start_hm[1], tzinfo=tz)
                end = datetime(day.year, day.month, day.day, end_hm[0], end_hm[1], tzinfo=tz)
                lower = max(start, earliest)
                if lower > end:
                    continue

                if lower.second or lower.microsecond:
                    lower = lower.replace(second=0, microsecond=0) + timedelta(minutes=1)
                # Half-open windows share no minute. Avoid gaps and ambiguous
                # wall times when a daylight saving transition crosses a slot.
                span_minutes = int((end - lower).total_seconds() // 60)
                if span_minutes <= 0:
                    continue
                if lower.utcoffset() != end.replace(fold=1).utcoffset():
                    valid=[]
                    for n in range(span_minutes):
                        local=lower+timedelta(minutes=n)
                        if local.utcoffset()!=local.replace(fold=1).utcoffset():
                            continue
                        if local.astimezone(timezone.utc).astimezone(tz)==local:
                            valid.append(local)
                    if not valid:
                        continue
                    due=random.choice(valid)
                else:
                    due=lower+timedelta(minutes=random.randrange(span_minutes))
                used_slots.add(key)
                return due.astimezone(timezone.utc)

        raise BotError(tr('Не удалось подобрать время публикации'))

    def check(self):
        self.resolve()
        if self.r2:
            log(f'R2 · {self.r2.check_space() / 1e9:.3f} из 10 ГБ')
            self.r2.check_access()
        posts = self.all_posts()
        n = sum(1 for p in posts if p.get("status") in {"scheduled", "sending"})
        rows = list_videos(self.ready, include_originals=True)
        log(tr('Очередь публикаций: {0} пост(ов). Видео ready/: {1}.').format(n, len(rows)))
        for part, paths in video_groups(rows):
            if len(paths) > 1:
                log('⚠ ' + conflict_message(part, paths))
        log(tr('Проверка завершена успешно.'))

    def plan(self):
        log(tr('--- ПЛАН БЕЗ ЗАГРУЗКИ ---'))
        preview = {}
        self._fill(preview=preview)
        save_json(self.root / 'queue_preview.json', preview)
        log("--------------------------")

    def _refresh_queue(self, *, preview=False):
        self.resolve()
        binding = self.state.get('channel_id')
        if binding and binding != self.channel['id'] and self.state['items']:
            if binding != self.config.get('previous_binding') or any(
                item.get('status') not in ('sent','returned','rejected') for item in self.state['items'].values()
            ):
                raise BotError('История принадлежит другому каналу. Создай отдельный профиль.')
        posts = self.all_posts()
        if not preview:
            self.state['channel_id'] = self.channel['id']
            if binding != self.channel['id']:
                save_json(self.state_path, self.state)
            self.reconcile(posts)
            if not self.direct_upload:
                posts = self.all_posts()
        occupied = self.occupied_parts(posts)
        queued = sum(1 for p in posts if p.get("status") in {"scheduled", "sending"})
        maxq = int(self.config.get("max_queue_posts", 10))
        queued += sum(1 for v in self.state['items'].values() if v.get('status') in ('submitting', 'uncertain'))
        slots = max(0, maxq - queued)
        log(f'{self.provider} queue: {queued}/{maxq}; свободно {slots}.')
        return posts, occupied, slots

    def _planned_fields(self, video, part, digest, previous, cursor, used_slots, saved, settings):
        entry = saved.get(video.name)
        if entry:
            try:
                due = parse_dt(entry['due_at'])
                slot = self._slot_key(due) if due else None
            except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
                slot = None
            earliest = datetime.now(timezone.utc) + timedelta(
                minutes=int(self.config.get('minimum_schedule_lead_minutes', 15)))
            if (slot and slot not in used_slots and due >= max(earliest, cursor)
                    and entry.get('settings') == settings and entry.get('sha256') == digest
                    and isinstance(entry.get('caption'), str)):
                used_slots.add(slot)
                return due, entry['caption']
            log(tr('⚠ {0}: план устарел. Пересчитываю время и подпись.').format(video.name))
        due = self.next_due(cursor, used_slots)
        text = (previous['caption'] if previous.get('status') == 'uploaded'
                else caption_for(self.config, part, video.name))
        return due, text

    def _previous_upload(self, part, digest):
        duplicate = any(k != str(part) and v.get('sha256') == digest
                        and v.get('status') not in ('returned', 'rejected')
                        for k, v in self.state['items'].items())
        if duplicate:
            return None
        previous = self.state['items'].get(str(part), {})
        if previous.get('status') == 'uploaded' and previous.get('sha256') != digest:
            raise BotError(tr('Загруженный файл изменился. Сохрани исходный файл и проверь историю.'))
        return previous

    def _send_video(self, part, video, digest, previous, due, caption, *, automatic=False):
        from covers import prepared
        if previous.get('status') in ('submitting','uncertain'):
            raise BotError('Ответ сервиса не подтверждён. Повтор заблокирован. Сверь историю публикаций.')
        if self.zernio and automatic:
            raise BotError('Для Zernio требуется одобрение')
        offset = int(self.config.get('thumbnail_offset_ms', 1000))
        if previous.get('status') == 'uploaded':
            url, r2_key = previous['r2_url'], previous['r2_key']
            offset = previous.get('thumbnail_offset_ms', offset)
        else:
            if self.config.get('cover', {}).get('mode') in ('static', 'dynamic'):
                log(f'Подготовка обложки · {video.name}')
            with prepared(self.root, self.config, video, offset) as (upload_path, offset):
                url, r2_key = (self.buffer if self.direct_upload else self.r2).upload(upload_path, part)
        item = {'filename': video.name, 'source_filename': video.name, 'due_at': iso_utc(due),
                'ready_pending': True, 'thumbnail_offset_ms': offset,
                'r2_key': r2_key, 'r2_url': url, 'status': 'uploaded',
                'caption': caption, 'sha256': digest, 'channel_id': self.channel['id'],
                'created_at': datetime.now(timezone.utc).isoformat()}
        self.state['items'][str(part)] = item
        save_json(self.state_path, self.state)
        if self.stop_event is not None and self.stop_event.is_set():
            raise MusicCheckCancelled()
        if automatic:
            with self.reviews.automatic_submission() as allowed:
                if not allowed:
                    return None
                return self._submit_uploaded_video(part, video, item, due, caption)
        return self._submit_uploaded_video(part, video, item, due, caption)

    def _submit_uploaded_video(self, part, video, item, due, caption):
        # Acquiring the approval lock can take time after the upload finishes.
        if self.stop_event is not None and self.stop_event.is_set():
            raise MusicCheckCancelled()
        if due <= datetime.now(timezone.utc):
            raise BotError(tr('Выбранное время публикации уже прошло. Укажи будущее время.'))
        item['status'] = 'submitting'
        save_json(self.state_path, self.state)
        thumb = int(item.get('thumbnail_offset_ms', self.config.get('thumbnail_offset_ms', 1000)))
        try:
            post = self.buffer.create_video_post(self.channel['id'], caption, item['r2_url'], due, thumb)
            if not post.get('id') or not post.get('status'):
                raise BotError(tr('Buffer вернул неполное подтверждение.'))
        except PostRejected:
            item['status'] = 'rejected'
            save_json(self.state_path, self.state)
            if self.r2 and item['r2_key']:
                self.r2.delete(item['r2_key'])
            raise
        except Exception as exc:
            item['status'] = 'uncertain'
            save_json(self.state_path, self.state)
            try:
                self.reconcile(self.all_posts())
            except Exception:
                pass
            raise BotError(tr('{0}: ответ сервиса не подтверждён; повтор заблокирован. Выполни сверку. {1}').format(video.name, redact(exc))) from exc
        item.update(buffer_post_id=post['id'], status=post['status'], due_at=post.get('dueAt') or iso_utc(due))
        save_json(self.state_path, self.state)
        return item

    def _move_after_submission(self, part, video, item, revision):
        dest = self.scheduled / video.name
        if dest.exists():
            dest = self.scheduled / f"{video.stem}_{uuid.uuid4().hex[:8]}{video.suffix}"
        item['filename'] = dest.name
        save_json(self.state_path, self.state)
        try:
            if file_revision(video) != revision or dest.exists():
                raise OSError(tr('Файл изменился во время проверки.'))
            shutil.move(str(video), str(dest))
        except OSError as exc:
            log(tr('⚠ Пост создан, но видео осталось в ready: {0}. Повторно не отправлять!').format(exc))
            raise BotError(tr('Пост создан в сервисе, но файл не перемещён. История сохранена, проверь папки.')) from exc
        item['ready_pending'] = False
        save_json(self.state_path, self.state)
        log(f'✓ Часть {video_number(video) or part} добавлена в {self.provider}' + f' · {dest.name}')

    def fill(self, *, stop_event: Event | None = None, force_review: bool = False):
        self.waiting_for_copy = False
        self._fill(stop_event=stop_event, force_review=force_review)

    def _fill(self, *, stop_event=None, force_review=False, preview=None):
        stop_event = stop_event or self.stop_event or Event()
        review_mode = self.zernio or force_review or self.reviews.enabled()
        pending = {item.part: item for item in self.reviews.list(self.review_profile_id)}
        posts, occupied, slots = self._refresh_queue(preview=preview is not None)
        if slots == 0:
            return
        rows = list_videos(self.ready)
        paused = self.reviews.paused(self.review_profile_id)
        candidates = []
        remote_parts = {part_from_text(post.get('text', '')) for post in posts}
        for n, paths in video_groups(rows):
            if len(paths) > 1:
                log('⚠ ' + conflict_message(n, paths))
                if not candidates:
                    return
                break
            resume = self.state['items'].get(str(n), {}).get('status') == 'uploaded'
            if n not in occupied or (resume and n not in remote_parts):
                path = paths[0]
                if path in paused and paused[path] == self.reviews.revision(path):
                    continue
                candidates.append((n, path))
        checked = None
        pending_names = {item.filename.casefold() for item in pending.values()}
        if self.config.get('cover'):
            from covers import preflight
            preflight(self.root,self.config,[path for part,path in candidates
                      if self.state['items'].get(str(part),{}).get('status')!='uploaded'
                      and part not in pending and path.name.casefold() not in pending_names])
        if self.check_music and not review_mode and candidates and preview is None:
            to_check = [path for part, path in candidates
                        if part not in pending and path.name.casefold() not in pending_names]
            if len(to_check) == len(list_videos(self.ready, include_originals=True)):
                checked = preflight_music(self.ready, self.music_credentials, stop_event, log)
            else:
                checked = preflight_music(self.ready, self.music_credentials, stop_event, log, videos=to_check)
            if stop_event.is_set():
                raise MusicCheckCancelled()
            current = list_videos(self.ready)
            if current != rows:
                changed = next(p for _, p in set(current) ^ set(rows))
                raise MusicPreflightBlocked(
                    tr('Файл появился после проверки музыки: {0}. Запусти проверку снова.').format(changed.name))
        if not candidates:
            blocked = [(n, self.state.get("items", {}).get(str(n), {}).get("status"))
                       for n, _ in rows if n in occupied]
            if blocked:
                sample = ", ".join(f"{n} ({status or 'Buffer'})" for n, status in blocked[:12])
                log(tr('Нет новых частей: {0} файл(ов) в ready заблокированы историей или очередью: {1}').format(len(blocked), sample))
                log(tr('Для нового выпуска с повторной нумерацией выдели видео в очереди и нажми «Новый выпуск».'))
            else:
                log(tr('Новых видео для очереди нет. Поддерживаются MP4, MOV и WebM с любыми именами.'))
            return

        used_slots = self.used_window_slots(posts)
        future_times = [
            parse_dt(p.get("dueAt")) for p in posts
            if p.get("status") in {"scheduled", "sending"} and p.get("dueAt")
        ]
        future_times = [x for x in future_times if x]
        cursor = max([datetime.now(timezone.utc)] + future_times)
        pending_fingerprints = {item.fingerprint: item.part for item in pending.values()}
        settings = hashlib.sha256(json.dumps([self.config, self.channel['id']], sort_keys=True).encode()).hexdigest()
        try:
            saved = load_json(self.root / 'queue_preview.json', {}) if preview is None else {}
        except BotError:
            saved = None
        if not isinstance(saved, dict):
            raise BotError(tr('Не удалось прочитать план. Выполни предпросмотр заново.'))
        planned_digests = set()
        existing_parts = {part for part, _ in candidates}
        waiting = sum(part in existing_parts for part in pending)
        if pending:
            used_slots.update(key for item in pending.values() if (key := self._slot_key(item.due_at)))
        if checked is not None:
            for part, video in candidates:
                if part not in pending and video.name.casefold() not in pending_names and video not in checked:
                    raise MusicPreflightBlocked(
                        tr('Файл появился после проверки музыки: {0}. Запусти проверку снова.').format(video.name)
                    )
        submitted = 0
        for part, video in candidates:
            if stop_event.is_set():
                raise MusicCheckCancelled()
            collect_for_review = review_mode or self.reviews.enabled()
            previous_review = pending.get(part)
            if not collect_for_review and (previous_review or video.name.casefold() in pending_names):
                continue
            if collect_for_review and waiting >= slots and not previous_review:
                continue
            if not collect_for_review and submitted >= slots:
                break
            file_ready = False
            try:
                with stable_file(video, float(self.config.get('file_stable_seconds', 15))):
                    file_ready = True
                    revision = file_revision(video)
                    digest = fingerprint(video)
                    if digest in planned_digests:
                        continue
                    if digest in pending_fingerprints and (
                        not collect_for_review or pending_fingerprints[digest] != part
                    ):
                        continue
                    if checked is not None and digest != checked.get(video):
                        raise MusicPreflightBlocked(
                            tr('Файл изменился после проверки музыки: {0}. Запусти проверку снова.').format(video.name)
                        )
                    previous = self._previous_upload(part, digest)
                    if previous is None:
                        log(tr('↷ {0}: содержимое уже есть в истории этого аккаунта.').format(video.name))
                        continue
                    if previous_review and (previous_review.filename, previous_review.fingerprint, previous_review.channel_id) == (
                        video.name, digest, self.channel['id'],
                    ):
                        continue
                    due, text = self._planned_fields(video, part, digest, previous, cursor, used_slots, saved, settings)
                    if stop_event.is_set():
                        raise MusicCheckCancelled()
                    if preview is not None:
                        preview[video.name] = dict(sha256=digest, settings=settings, due_at=iso_utc(due), caption=text)
                        log(f"{video.name} -> {due.astimezone(self.local_tz()):%d.%m.%Y %H:%M}")
                        log(text)
                        planned_digests.add(digest)
                        if collect_for_review:
                            waiting += int(previous_review is None)
                        else:
                            submitted += 1
                        cursor = due
                        continue
                    item = None
                    if not collect_for_review and not self.reviews.enabled():
                        item = self._send_video(part, video, digest, previous, due, text, automatic=True)
                    if item is None:
                        channel = self.channel.get('displayName') or self.channel.get('name') or self.channel['id']
                        review = ReviewItem(uuid.uuid4().hex, self.review_profile_id, part, video.name, digest,
                                            self.channel['id'], channel, self.local_tz().key, due, text)
                        if self.reviews.stage(review):
                            pending_fingerprints[digest] = part
                            waiting += int(previous_review is None)
                            log(tr('На одобрение: {0}').format(video.name))
                        cursor = due
                        continue
            except OSError as exc:
                self.waiting_for_copy = not file_ready
                log(f'Очередь ждёт {video.name}. {exc} Следующие части отложены до повторной проверки.')
                break
            self._move_after_submission(part, video, item, revision)
            submitted += 1
            cursor = due

    def approve_review(self, item_id: str, caption: str, due_at: datetime, *, consent=None):
        caption, due_at = validate_review_fields(caption, due_at)
        if due_at <= datetime.now(timezone.utc):
            raise ReviewError(tr('Выбранное время публикации уже прошло. Укажи будущее время.'))
        review = self.reviews.get(self.review_profile_id, item_id)
        video = review_video(self.ready, review.filename)
        caption = series_caption(caption, video.name)
        for part, paths in video_groups(list_videos(self.ready, include_originals=True)):
            if part == review.part and paths != [video]:
                raise ReviewError(conflict_message(part, paths))
        posts, occupied, slots = self._refresh_queue()
        if self.zernio:
            self.buffer.authorize(self.channel['id'],consent)
        if self.channel['id'] != review.channel_id:
            raise ReviewError(tr('Канал профиля изменился. Проверь профиль и обнови очередь одобрения.'))
        state_item = self.state['items'].get(str(review.part), {})
        if state_item.get('status')!='uploaded' and self.config.get('cover'):
            from covers import preflight
            preflight(self.root,self.config,[video])
        if (any(part_from_text(post.get('text', '')) == review.part for post in posts)
                or review.part in occupied and state_item.get('status') != 'uploaded'):
            raise ReviewError(tr('Эта часть уже есть в истории публикаций или в очереди.'))
        if slots == 0:
            raise ReviewError(tr('В очереди нет свободных мест. Повтори, когда появится место.'))
        slot = self._slot_key(due_at)
        if ((slot is not None and slot in self.used_window_slots(posts))
                or any(parse_dt(p.get('dueAt')) == due_at for p in posts if p.get('status') in ('scheduled', 'sending'))):
            raise ReviewError(tr('Это время уже занято в очереди. Выбери другое время.'))

        stop_event = self.stop_event or Event()
        checked = None
        if self.check_music:
            checked = preflight_music(self.ready, self.music_credentials, stop_event, log, videos=[video])
        with stable_file(video, float(self.config.get('file_stable_seconds', 15))):
            revision = file_revision(video)
            digest = fingerprint(video)
            if digest != review.fingerprint or video_id(video) != review.part:
                raise ReviewError(tr('Файл изменился после предпросмотра. Проверь видео и обнови очередь одобрения.'))
            if checked is not None and digest != checked.get(video):
                raise MusicPreflightBlocked(tr('Файл изменился после проверки музыки: {0}. Запусти проверку снова.').format(video.name))
            previous = self._previous_upload(review.part, digest)
            if previous is None:
                raise ReviewError(tr('Этот файл уже есть в истории публикаций профиля.'))
            if stop_event.is_set():
                raise MusicCheckCancelled()
            self.reviews.save(review.profile_id, review.id, caption, due_at)
            if due_at <= datetime.now(timezone.utc):
                raise ReviewError(tr('Выбранное время публикации уже прошло. Укажи будущее время.'))
            item = self._send_video(review.part, video, digest, previous, due_at, caption)
        self.reviews.remove(review.profile_id, review.id)
        self._move_after_submission(review.part, video, item, revision)

    def watch(self, stop_event: Event | None = None):
        mins = max(1, int(self.config.get("watch_interval_minutes", 60)))
        stop_event = stop_event or self.stop_event or Event()
        log(tr('WATCH: пополняю очередь каждые {0} мин.').format(mins))
        try:
            while not stop_event.is_set():
                try:
                    self.fill(stop_event=stop_event)
                except MusicPreflightBlocked:
                    stop_event.set()
                    raise
                except (KeyboardInterrupt, MusicCheckCancelled):
                    break
                except Exception as exc:
                    log(tr('ОШИБКА: {0}: {1}').format(type(exc).__name__, exc))
                if stop_event.wait(20 if getattr(self, 'waiting_for_copy', False) else mins * 60):
                    break
        finally:
            log(tr('WATCH: остановлен.'))

def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--plan", action="store_true")
    g.add_argument("--watch", action="store_true")
    args = ap.parse_args()
    try:
        bot = Bot(Path(__file__).resolve().parent)
        if args.check: bot.check()
        elif args.plan: bot.plan()
        elif args.watch: bot.watch()
        else: bot.fill()
    except (BotError, MusicPreflightBlocked) as exc:
        print(tr('\nОШИБКА: {0}').format(exc))
        sys.exit(1)
    except KeyboardInterrupt:
        print(tr('\nОстановлено.'))
    except Exception as exc:
        print(tr('\nНЕОЖИДАННАЯ ОШИБКА: {0}: {1}').format(type(exc).__name__, exc))
        sys.exit(1)

if __name__ == "__main__":
    main()
