from unittest.mock import Mock, call

import pytest
import requests

import tiktok_direct
from tiktok_direct import CreatorInfo, PostOptions, TikTokClient, TikTokError, UploadPlan, validate_post_options


UPLOAD_URL = "https://open-upload.tiktokapis.com/video/?upload_id=abc&upload_token=unit-test-only"
PUBLISH_ID = "v_pub_file~v2-1.123456"
CREATOR = {
    "creator_nickname": "Test creator",
    "creator_username": "test-creator",
    "creator_avatar_url": "",
    "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
    "comment_disabled": False,
    "duet_disabled": True,
    "stitch_disabled": True,
    "max_video_post_duration_sec": 180,
}


def json_response(data=None, *, code="ok", status=200, message=""):
    response = Mock()
    response.status_code = status
    response.json.return_value = {"data": data, "error": {"code": code, "message": message}}
    return response


def upload_response(status):
    response = requests.Response()
    response.status_code = status
    response._content = b""
    response._content_consumed = True
    return response


@pytest.mark.parametrize("size,expected_parts_count", [(1, 1), (6000000, 1), (33554431, 1), (33554432, 2), (33554433, 2), (4000000000, 238)])
def test_chunk_plan_boundaries(size, expected_parts_count):
    plan = UploadPlan.for_size(size)
    parts = list(plan.part_sizes())
    assert len(parts) == plan.count == expected_parts_count
    assert sum(parts) == size
    assert all(length == plan.chunk_size for length in parts[:-1])
    assert plan.count == size // plan.chunk_size
    assert 0 < parts[-1] < 2 * tiktok_direct.CHUNK_SIZE


def test_explicit_confirmation_is_required(tmp_path):
    session = Mock()
    client = TikTokClient("demo", session=session)
    with pytest.raises(TikTokError, match="Confirm") as caught:
        client.upload_video(tmp_path / "video.mp4", PostOptions("", "SELF_ONLY", 10), confirmed=False)
    assert caught.value.code == "confirmation_required"
    session.post.assert_not_called()
    session.put.assert_not_called()


def test_upload_uses_sequential_ranges_and_returns_id(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok_direct, "CHUNK_SIZE", 8)
    video = tmp_path / "export.mov"
    source = bytes(range(22))
    video.write_bytes(source)
    session = Mock()
    session.post.side_effect = [
        json_response(CREATOR),
        json_response({"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL}),
    ]
    session.put.side_effect = [upload_response(206), upload_response(201)]
    on_initialized = Mock()
    on_progress = Mock()
    options = PostOptions(
        "Готово #монтаж",
        "PUBLIC_TO_EVERYONE",
        10,
        allow_comment=True,
        brand_content=True,
        cover_timestamp_ms=1000,
        is_aigc=True,
        expected_creator_username=CREATOR["creator_username"],
    )

    assert TikTokClient("test-token", session=session).upload_video(
        video, options, confirmed=True, on_initialized=on_initialized, on_progress=on_progress,
    ) == PUBLISH_ID

    _, init_request = session.post.call_args_list
    assert init_request.args[0].endswith("/video/init/")
    assert init_request.kwargs["headers"]["Authorization"] == "Bearer test-token"
    assert init_request.kwargs["allow_redirects"] is False
    assert init_request.kwargs["json"] == {
        "post_info": {
            "title": "Готово #монтаж",
            "privacy_level": "PUBLIC_TO_EVERYONE",
            "disable_comment": False,
            "disable_duet": True,
            "disable_stitch": True,
            "brand_content_toggle": True,
            "brand_organic_toggle": False,
            "video_cover_timestamp_ms": 1000,
            "is_aigc": True,
        },
        "source_info": {"source": "FILE_UPLOAD", "video_size": 22, "chunk_size": 8, "total_chunk_count": 2},
    }

    first, second = session.put.call_args_list
    assert first.args[0] == second.args[0] == UPLOAD_URL
    assert first.kwargs["headers"] == {"Content-Type": "video/quicktime", "Content-Length": "8", "Content-Range": "bytes 0-7/22"}
    assert second.kwargs["headers"] == {"Content-Type": "video/quicktime", "Content-Length": "14", "Content-Range": "bytes 8-21/22"}
    assert first.kwargs["data"] + second.kwargs["data"] == source
    assert first.kwargs["allow_redirects"] is False
    on_initialized.assert_called_once_with(PUBLISH_ID)
    assert on_progress.call_args_list == [call(8, 22), call(22, 22)]


@pytest.mark.parametrize("options,expected_code", [
    (PostOptions("", "", 10), "privacy_required"),
    (PostOptions("", "SELF_ONLY", 181), "video_duration"),
    (PostOptions("🙂" * 1101, "SELF_ONLY", 10), "caption_length"),
    (PostOptions("", "SELF_ONLY", 10, cover_timestamp_ms=10000), "cover_timestamp"),
    (PostOptions("", "SELF_ONLY", 10, allow_duet=True), "interaction_disabled"),
    (PostOptions("", "SELF_ONLY", 10, brand_content=True), "brand_content_visibility"),
    (PostOptions("", "SELF_ONLY", 10, expected_creator_username="other"), "creator_changed"),
])
def test_invalid_post_settings(options, expected_code):
    creator = CreatorInfo("Test creator", "test-creator", "", ("SELF_ONLY",), False, True, True, 180)
    with pytest.raises(TikTokError) as caught:
        validate_post_options(options, creator)
    assert caught.value.code == expected_code


def test_network_failure_during_initialization_has_no_retry(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"file")
    session = Mock()
    session.post.side_effect = [json_response(CREATOR), requests.Timeout("access-token-and-signed-URL")]
    with pytest.raises(TikTokError) as caught:
        TikTokClient("demo", session=session).upload_video(
            video, PostOptions("", "SELF_ONLY", 5), confirmed=True,
        )
    assert caught.value.outcome_unknown
    assert "access-token-and-signed-URL" not in str(caught.value)
    assert session.post.call_count == 2
    session.put.assert_not_called()


@pytest.mark.parametrize("upload_url", [
    "https://tiktokapis.com.attacker.invalid/upload",
    "https://open-upload.tiktokapis.com@attacker.invalid/upload",
    "http://open-upload.tiktokapis.com/upload",
    "https://open-upload.tiktokapis.com:444/upload",
])
def test_upload_rejects_unexpected_destination(tmp_path, upload_url):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    session = Mock()
    session.post.side_effect = [json_response(CREATOR), json_response({
        "publish_id": PUBLISH_ID,
        "upload_url": upload_url,
    })]
    with pytest.raises(TikTokError, match="valid upload session"):
        TikTokClient("demo", session=session).upload_video(video, PostOptions("", "SELF_ONLY", 10), confirmed=True)
    session.put.assert_not_called()


def test_last_chunk_timeout_returns_id_for_status_check(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    session = Mock()
    session.post.side_effect = [
        json_response(CREATOR),
        json_response({"publish_id": PUBLISH_ID, "upload_url": UPLOAD_URL}),
        json_response({"status": "PUBLISH_COMPLETE", "uploaded_bytes": 5, "publicaly_available_post_id": [123]}),
    ]
    session.put.side_effect = requests.Timeout(f"Timed out using {UPLOAD_URL}")
    client = TikTokClient("demo", session=session)
    with pytest.raises(TikTokError) as caught:
        client.upload_video(video, PostOptions("", "SELF_ONLY", 10), confirmed=True)
    assert caught.value.outcome_unknown and caught.value.publish_id == PUBLISH_ID
    assert UPLOAD_URL not in str(caught.value)
    assert session.put.call_count == 1
    status = client.fetch_status(caught.value.publish_id)
    assert session.post.call_args.kwargs["json"] == {"publish_id": PUBLISH_ID}
    assert status.terminal and status.status == "PUBLISH_COMPLETE"
    assert status.public_post_ids == (123,) and status.uploaded_bytes == 5


def test_provider_messages_are_kept_out_of_errors():
    session = Mock()
    session.post.return_value = json_response(code="access_token_invalid", status=401, message="sensitive-response-text")
    with pytest.raises(TikTokError) as caught:
        TikTokClient("demo", session=session).query_creator_info()
    assert caught.value.code == "access_token_invalid"
    assert "sensitive-response-text" not in str(caught.value)

