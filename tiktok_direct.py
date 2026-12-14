from __future__ import annotations

import math
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import requests


API_URL = "https://open.tiktokapis.com"
CHUNK_SIZE = 16 * 1024 * 1024
MAX_VIDEO_SIZE = 4_000_000_000
MAX_TITLE_UNITS = 2200
REQUEST_TIMEOUT = (10, 30)
UPLOAD_TIMEOUT = (10, 120)
VIDEO_MIME_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}
PRIVACY_OPTIONS = frozenset({
    "PUBLIC_TO_EVERYONE",
    "FOLLOWER_OF_CREATOR",
    "MUTUAL_FOLLOW_FRIENDS",
    "SELF_ONLY",
})
ERROR_MESSAGES = {
    "access_token_invalid": "The TikTok session expired. Reconnect your account.",
    "scope_not_authorized": "Allow video publishing when connecting your TikTok account.",
    "rate_limit_exceeded": "TikTok is receiving too many requests. Please wait and try again.",
    "privacy_level_option_mismatch": "TikTok no longer allows the selected visibility. Refresh the account details.",
    "unaudited_client_can_only_post_to_private_accounts": "An unaudited integration can only post privately to a private TikTok account.",
    "spam_risk_too_many_posts": "The TikTok account reached its daily posting limit.",
    "spam_risk_user_banned_from_posting": "TikTok restricted posting on this account.",
    "reached_active_user_cap": "This TikTok integration reached its daily limit of active accounts.",
    "invalid_param": "TikTok did not accept the selected video or post settings.",
    "invalid_publish_id": "TikTok did not recognize this publication ID.",
    "token_not_authorized_for_specified_publish_id": "This TikTok session cannot access the publication.",
    "internal_error": "TikTok returned a server error.",
}


class TikTokError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "tiktok_error",
        publish_id: str | None = None,
        outcome_unknown: bool = False,
    ):
        super().__init__(message)
        self.code = code
        self.publish_id = publish_id
        self.outcome_unknown = outcome_unknown


@dataclass(frozen=True)
class CreatorInfo:
    nickname: str
    username: str
    avatar_url: str
    privacy_options: tuple[str, ...]
    comment_disabled: bool
    duet_disabled: bool
    stitch_disabled: bool
    max_duration_seconds: int


@dataclass(frozen=True)
class PostOptions:
    title: str
    privacy_level: str
    duration_seconds: float
    allow_comment: bool = False
    allow_duet: bool = False
    allow_stitch: bool = False
    brand_content: bool = False
    brand_organic: bool = False
    cover_timestamp_ms: int | None = None
    is_aigc: bool = False
    expected_creator_username: str | None = None


@dataclass(frozen=True)
class PublishStatus:
    status: str
    fail_reason: str = ""
    public_post_ids: tuple[int, ...] = ()
    uploaded_bytes: int = 0

    @property
    def terminal(self) -> bool:
        return self.status in {"PUBLISH_COMPLETE", "FAILED"}


@dataclass(frozen=True)
class UploadPlan:
    size: int
    chunk_size: int
    count: int

    @classmethod
    def for_size(cls, size: int) -> UploadPlan:
        if not 0 < size <= MAX_VIDEO_SIZE:
            raise TikTokError("Choose a nonempty video of up to 4 GB.", code="video_size")
        if size < 2 * CHUNK_SIZE:
            return cls(size, size, 1)
        return cls(size, CHUNK_SIZE, size // CHUNK_SIZE)

    def part_sizes(self):
        for _ in range(self.count - 1):
            yield self.chunk_size
        yield self.size - self.chunk_size * (self.count - 1)


def validate_post_options(options: PostOptions, creator: CreatorInfo) -> None:
    if options.expected_creator_username and options.expected_creator_username != creator.username:
        raise TikTokError("The TikTok account changed. Review the post again.", code="creator_changed")
    if options.privacy_level not in PRIVACY_OPTIONS or options.privacy_level not in creator.privacy_options:
        raise TikTokError("Select a visibility allowed by this account.", code="privacy_required")
    if not math.isfinite(options.duration_seconds) or not 0 < options.duration_seconds <= creator.max_duration_seconds:
        raise TikTokError(
            f"Choose a video no longer than {creator.max_duration_seconds} seconds.",
            code="video_duration",
        )
    try:
        title_units = len(options.title.encode("utf-16-le")) // 2
    except UnicodeEncodeError:
        raise TikTokError("The caption contains invalid characters.", code="caption_encoding") from None
    if title_units > MAX_TITLE_UNITS:
        raise TikTokError("The caption exceeds TikTok's 2200-character limit.", code="caption_length")
    if options.cover_timestamp_ms is not None:
        if type(options.cover_timestamp_ms) is not int or not 0 <= options.cover_timestamp_ms < options.duration_seconds * 1000:
            raise TikTokError("Choose a cover frame within the video.", code="cover_timestamp")
    if (
        (options.allow_comment and creator.comment_disabled)
        or (options.allow_duet and creator.duet_disabled)
        or (options.allow_stitch and creator.stitch_disabled)
    ):
        raise TikTokError("Some interactions are disabled on this account.", code="interaction_disabled")
    if options.brand_content and options.privacy_level not in {"PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS"}:
        raise TikTokError(
            "Paid partnerships must be visible to everyone or friends.",
            code="brand_content_visibility",
        )


def _code(value, fallback: str) -> str:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}", value):
        return value
    return fallback


def _safe_upload_url(url) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.hostname.endswith(".tiktokapis.com")
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
            and bool(parsed.path)
            and not parsed.fragment
        )
    except ValueError:
        return False


def _file_state(file) -> tuple[int, int]:
    stats = os.fstat(file.fileno())
    return stats.st_size, stats.st_mtime_ns


class TikTokClient:
    def __init__(self, access_token: str, session=None):
        if not isinstance(access_token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", access_token):
            raise TikTokError("Connect a TikTok account first.", code="access_token_invalid")
        self._access_token = access_token
        self._session = session if session is not None else requests.Session()

    def _post_json(self, route: str, body: dict | None = None, *, initializing: bool = False) -> dict:
        try:
            response = self._session.post(
                f"{API_URL}/v2/post/publish/{route}",
                headers={
                    "Authorization": f"Bearer {self._access_token}",
                    "Content-Type": "application/json; charset=UTF-8",
                },
                json=body,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise TikTokError(
                "Could not reach TikTok. Check your connection.",
                code="network_error",
                outcome_unknown=initializing,
            ) from None
        try:
            content = response.json()
        except ValueError:
            content = None
        error = content.get("error") if isinstance(content, dict) else None
        code = _code(error.get("code") if isinstance(error, dict) else None, "invalid_response")
        if response.status_code == 200 and code == "ok" and isinstance(content.get("data"), dict):
            return content["data"]
        if code not in ERROR_MESSAGES:
            code = "invalid_response"
        raise TikTokError(
            ERROR_MESSAGES.get(code, f"TikTok returned an unexpected response (HTTP {response.status_code})."),
            code=code,
            outcome_unknown=initializing and (code in {"invalid_response", "internal_error"} or response.status_code >= 500),
        )

    def query_creator_info(self) -> CreatorInfo:
        data = self._post_json("creator_info/query/")
        nickname = data.get("creator_nickname")
        username = data.get("creator_username")
        options = data.get("privacy_level_options")
        max_duration = data.get("max_video_post_duration_sec")
        if (
            not isinstance(nickname, str)
            or not nickname.strip()
            or not isinstance(username, str)
            or not username.strip()
            or not isinstance(options, list)
            or type(max_duration) is not int
            or max_duration <= 0
        ):
            raise TikTokError("TikTok returned incomplete account details.", code="creator_info_incomplete")
        avail = tuple(dict.fromkeys(option for option in options if isinstance(option, str) and option in PRIVACY_OPTIONS))
        if not avail:
            raise TikTokError("TikTok did not return any available visibility options.", code="privacy_unavailable")
        return CreatorInfo(
            nickname=nickname,
            username=username,
            avatar_url=data["creator_avatar_url"] if isinstance(data.get("creator_avatar_url"), str) else "",
            privacy_options=avail,
            comment_disabled=data.get("comment_disabled") is not False,
            duet_disabled=data.get("duet_disabled") is not False,
            stitch_disabled=data.get("stitch_disabled") is not False,
            max_duration_seconds=max_duration,
        )

    def _put_part(
        self, upload_url: str, publish_id: str, data: bytes, offset: int, total: int, mime: str,
    ) -> None:
        final = offset + len(data) == total
        try:
            response = self._session.put(
                upload_url,
                headers={
                    "Content-Type": mime,
                    "Content-Length": str(len(data)),
                    "Content-Range": f"bytes {offset}-{offset + len(data) - 1}/{total}",
                },
                data=data,
                timeout=UPLOAD_TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException:
            raise TikTokError(
                "The upload connection was interrupted. Check this upload's status before trying again.",
                code="upload_network_error",
                publish_id=publish_id,
                outcome_unknown=True,
            ) from None
        with response:
            status = response.status_code
        if status != (201 if final else 206):
            if status == 403:
                message = "The TikTok upload link expired."
            else:
                message = f"TikTok could not confirm the upload (HTTP {status}). Check its status before trying again."
            raise TikTokError(
                message,
                code=f"upload_http_{status}",
                publish_id=publish_id,
                outcome_unknown=status != 403,
            )

    def upload_video(
        self,
        path: Path | str,
        options: PostOptions,
        *,
        confirmed: bool,
        on_progress: Callable[[int, int], None] | None = None,
        on_initialized: Callable[[str], None] | None = None,
    ) -> str:
        if confirmed is not True:
            raise TikTokError("Confirm the TikTok upload first.", code="confirmation_required")
        path = Path(path)
        mime = VIDEO_MIME_TYPES.get(path.suffix.lower())
        if not mime:
            raise TikTokError("Choose an MP4, MOV or WebM video.", code="video_format")
        publish_id = None
        try:
            with path.open("rb") as file:
                state = _file_state(file)
                plan = UploadPlan.for_size(state[0])
                creator = self.query_creator_info()
                validate_post_options(options, creator)
                post_info = {
                    "title": options.title,
                    "privacy_level": options.privacy_level,
                    "disable_comment": not options.allow_comment,
                    "disable_duet": not options.allow_duet,
                    "disable_stitch": not options.allow_stitch,
                    "brand_content_toggle": options.brand_content,
                    "brand_organic_toggle": options.brand_organic,
                }
                if options.is_aigc:
                    post_info["is_aigc"] = True
                if options.cover_timestamp_ms is not None:
                    post_info["video_cover_timestamp_ms"] = options.cover_timestamp_ms
                result = self._post_json(
                    "video/init/",
                    {
                        "post_info": post_info,
                        "source_info": {
                            "source": "FILE_UPLOAD",
                            "video_size": plan.size,
                            "chunk_size": plan.chunk_size,
                            "total_chunk_count": plan.count,
                        },
                    },
                    initializing=True,
                )
                raw_id = result.get("publish_id")
                upload_url = result.get("upload_url")
                if isinstance(raw_id, str) and re.fullmatch(r"[A-Za-z0-9~_.-]{1,64}", raw_id):
                    publish_id = raw_id
                if publish_id is None or not _safe_upload_url(upload_url):
                    raise TikTokError(
                        "TikTok did not return a valid upload session.",
                        code="upload_session_invalid",
                        publish_id=publish_id,
                        outcome_unknown=True,
                    )
                if on_initialized:
                    on_initialized(publish_id)
                offset = 0
                for length in plan.part_sizes():
                    chunk = file.read(length)
                    if len(chunk) != length or _file_state(file) != state:
                        raise TikTokError(
                            "The video changed during the upload. Select it again.",
                            code="video_changed",
                            publish_id=publish_id,
                        )
                    self._put_part(upload_url, publish_id, chunk, offset, plan.size, mime)
                    offset += len(chunk)
                    if on_progress:
                        on_progress(offset, plan.size)
        except OSError:
            raise TikTokError("Could not read the selected video.", code="video_read", publish_id=publish_id) from None
        return publish_id

    def fetch_status(self, publish_id: str) -> PublishStatus:
        if not isinstance(publish_id, str) or not re.fullmatch(r"[A-Za-z0-9~_.-]{1,64}", publish_id):
            raise TikTokError("The TikTok publication ID is invalid.", code="invalid_publish_id")
        data = self._post_json("status/fetch/", {"publish_id": publish_id})
        status = _code(data.get("status"), "")
        if not status:
            raise TikTokError("TikTok did not return a publication status.", code="invalid_response")
        ids = data.get("publicaly_available_post_id")
        uploaded = data.get("uploaded_bytes")
        return PublishStatus(
            status=status,
            fail_reason=_code(data.get("fail_reason"), ""),
            public_post_ids=tuple(post_id for post_id in ids if type(post_id) is int and post_id > 0) if isinstance(ids, list) else (),
            uploaded_bytes=uploaded if type(uploaded) is int and uploaded >= 0 else 0,
        )

