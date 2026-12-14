import json
import os
import shutil
import subprocess
from threading import Event

import pytest

import subtitles
from video_ad_inserter_core import probe_media


def _frame_timestamps(ffprobe, path):
    result = subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_frames',
                                      '-show_entries', 'frame=best_effort_timestamp_time,key_frame',
                                      '-of', 'json', str(path)])
    return [(float(frame['best_effort_timestamp_time']), frame['key_frame'])
            for frame in json.loads(result)['frames']]


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='FFmpeg and FFprobe required')
def test_interrupted_subtitle_export_reuses_finished_video_and_preserves_timeline(tmp_path, monkeypatch):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    use_nvenc = os.environ.get('JETVIDEO_QA_NVENC')
    if use_nvenc:
        monkeypatch.setattr(subtitles, 'resolve_subtitle_nvenc_ffmpeg', lambda default: use_nvenc)
        assert subtitles._nvenc_available(use_nvenc, (180, 320))
    source, output = tmp_path / 'Исходник.mp4', tmp_path / 'Результат.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=180x320:r=24000/1001:d=3.5',
                    '-f', 'lavfi', '-i', 'sine=f=440:d=3.5', '-c:v', 'libx264', '-c:a', 'aac', str(source)],
                   check=True)
    monkeypatch.setattr(subtitles, 'RECOVERABLE_EXPORT_CHUNK_MS', 1000)
    info = probe_media(ffprobe, str(source))
    cues = [subtitles.Cue(600, 1550, 'Її слово', (600, 1030)), subtitles.Cue(2750, 3000, 'Ёлка')]
    style = subtitles.SubtitleStyle(color='#00ff00', accent='#ff0000', highlight=True)
    messages = []
    wait = subtitles._wait_process
    seeks = []

    def run(args, *rest):
        if '-ss' in args:
            seeks.append(float(args[args.index('-ss') + 1]))
        if seeks == [0, 1]:
            (rest[0] / 'video.mp4').write_bytes(b'incomplete video')
            raise InterruptedError
        return wait(args, *rest)

    args = (ffmpeg, source, output, info, (180, 320), cues, style, 1, Event(), messages.append)
    monkeypatch.setattr(subtitles, '_wait_process', run)
    with pytest.raises(InterruptedError):
        subtitles.export_subtitled(*args, recover=True, use_nvenc=bool(use_nvenc))
    parts = list(tmp_path.glob('.jetvideo-export-recovery/*/part-*.mp4'))
    assert [part.name for part in parts] == ['part-00001.mp4']
    assert not output.exists()
    assert seeks == [0, 1]
    if use_nvenc:
        assert any('NVIDIA' in message for message in messages)

    seeks.clear()
    assert subtitles.export_subtitled(*args, recover=True, use_nvenc=bool(use_nvenc)) == output
    assert seeks == [1, 2, 3]
    assert not list(tmp_path.glob('.jetvideo-export-recovery/*/part-*.mp4'))
    actual = probe_media(ffprobe, str(output))
    assert actual.has_audio and abs(actual.duration - info.duration) < .055

    real, expected = _frame_timestamps(ffprobe, output), _frame_timestamps(ffprobe, source)
    assert len(real) == len(expected)
    assert all(abs(left[0] - right[0]) < .002 for left, right in zip(real, expected))
    assert all(any(first <= time < first + .05 and key for time, key in real) for first in range(4))
    cross_seam = subtitles.frame_at(ffmpeg, output, 1.12)
    blank = subtitles.frame_at(ffmpeg, output, 2.1)
    assert max(channel[1] for channel in cross_seam.getextrema()) > 100
    assert max(channel[1] for channel in blank.getextrema()) < 20


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='FFmpeg and FFprobe required')
def test_recoverable_export_handles_delayed_variable_rate_video_and_audio_tail(tmp_path, monkeypatch):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    source, output = tmp_path / 'source.mp4', tmp_path / 'output.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-itsoffset', '0.2', '-f', 'lavfi', '-i',
                    'color=c=blue:s=160x90:r=30:d=2.5', '-f', 'lavfi', '-i', 'sine=d=3.8',
                    '-vf', 'select=not(mod(n\\,3))+not(mod(n\\,5))', '-fps_mode', 'vfr',
                    '-c:v', 'libx264', '-c:a', 'aac', str(source)], check=True)
    info = probe_media(ffprobe, str(source))
    assert info.video_offset > .15 and info.video_duration < info.duration - 1
    monkeypatch.setattr(subtitles, 'RECOVERABLE_EXPORT_CHUNK_MS', 1000)
    assert subtitles.export_subtitled(
        ffmpeg, source, output, info, (160, 90), [subtitles.Cue(800, 1200, 'Знайомий кадр')],
        subtitles.SubtitleStyle(), 0, Event(), lambda _: None, recover=True) == output
    actual = probe_media(ffprobe, str(output))
    assert actual.has_audio and abs(actual.duration - info.duration) < .05
    real, expected = _frame_timestamps(ffprobe, output), _frame_timestamps(ffprobe, source)
    assert len(real) == len(expected)
    assert all(abs(time + info.video_offset - original) < .002
               for (time, _), (original, _) in zip(real, expected))
