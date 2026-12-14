import os
import shutil
import subprocess
from threading import Event

import pytest

import subtitles as s
from video_ad_inserter_core import MediaInfo, probe_media


def test_gpu_error_reuses_captions_and_retries_only_current_section(tmp_path, monkeypatch):
    source = tmp_path / 'clip.mp4'
    source.write_bytes(b'original')
    info = MediaInfo(6, 320, 240, '24/1', True, cuda_decode_candidate=True, can_copy_aac=True)
    calls = []
    monkeypatch.setattr(s, 'RECOVERABLE_EXPORT_CHUNK_MS', 2000)
    monkeypatch.setattr(s, '_nvenc_available', lambda *_: True)
    monkeypatch.setattr(s, 'resolve_subtitle_nvenc_ffmpeg', lambda default: default)

    def run(args, cwd, cancel, progress=None):
        output = cwd / args[-1]
        assert not output.exists()
        if '-ss' in args:
            start = float(args[args.index('-ss') + 1])
            graph = args[args.index('-filter_complex') + 1]
            gpu = '-hwaccel' in args
            assert ('overlay_cuda=' in graph) == gpu
            assert 'h264_nvenc' in args
            calls.append((start, gpu))
            if start == 2 and gpu:
                output.write_bytes(b'partial')
                raise RuntimeError('CUDA unavailable')
        else:
            assert args[args.index('-c:a') + 1] == 'copy'
            assert '-af' not in args
        output.write_bytes(b'complete')
        return True

    monkeypatch.setattr(s, '_wait_process', run)
    target = tmp_path / 'finished.mp4'
    messages = []
    s.export_subtitled('ffmpeg', source, target, info, (320, 240), [s.Cue(0, 6000, 'Тест')],
                       s.SubtitleStyle(), 2, Event(), messages.append, use_nvenc=True, recover=True)
    assert calls == [(0, True), (2, True), (2, False), (4, False)]
    assert target.read_bytes() == b'complete'
    assert sum('NVDEC' in text for text in messages) == 2


def test_cancel_does_not_start_fallback(tmp_path, monkeypatch):
    cancel = Event()
    calls = []
    def run(args, *_):
        calls.append(args)
        cancel.set()
        raise RuntimeError('stopped')
    monkeypatch.setattr(s, '_wait_process', run)
    output, _ = s._render_subtitles('ffmpeg', 'src', tmp_path, 0, None, s._NVENC_EXPORT,
                                   ['video.mp4'], cancel, lambda _: None, 'NVENC', 5000, 0, True)
    assert output is None and len(calls) == 1 and '-hwaccel' in calls[0]


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='FFmpeg required')
def test_export_colours_and_audio(tmp_path, monkeypatch):
    ffmpeg, probe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    src, dst = tmp_path / 'вход.mp4', tmp_path / 'выход.mp4'
    subprocess.run([ffmpeg, '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=360x640:r=25:d=3',
                    '-f', 'lavfi', '-i', 'sine=d=3', '-c:v', 'libx264', '-c:a', 'aac', str(src)], check=True)
    info = probe_media(probe, str(src))
    assert info.can_copy_aac and info.cuda_decode_candidate
    gpu = os.environ.get('JETVIDEO_QA_NVENC')
    if gpu:
        monkeypatch.setattr(s, 'resolve_subtitle_nvenc_ffmpeg', lambda _: gpu)
    style = s.SubtitleStyle(highlight=True, background=True, color='#00ff00', accent='#ff0000', size=8)
    cues = [s.Cue(400, 1400, 'Тест Тест', (400, 900), (50, 24)), s.Cue(1900, 2600, 'Слово')]
    messages = []
    s.export_subtitled(ffmpeg, src, dst, info, (360, 640), cues, style, 1, Event(), messages.append,
                       use_nvenc=bool(gpu))
    if gpu:
        assert any('NVDEC' in m for m in messages)
        assert not any('CUDA' in m and 'NVDEC' not in m for m in messages)

    def audio(path):
        return subprocess.check_output([ffmpeg, '-v', 'error', '-i', str(path), '-map', '0:a',
                                        '-c:a', 'copy', '-f', 'hash', '-hash', 'sha256', '-'])
    assert audio(src) == audio(dst)
    def red(time, box):
        image = s.frame_at(ffmpeg, dst, time).crop(box)
        return sum(r > 150 and g < 100 for r, g, _ in image.get_flattened_data())
    left, right, bottom = (0, 0, 180, 320), (180, 0, 360, 320), (0, 320, 360, 640)
    assert red(.6, left) > 50 and red(.6, right) < 5
    assert red(1.1, right) > 50 and red(1.1, left) < 5
    assert red(1.6, left) == red(1.6, right) == 0
    assert red(2.1, bottom) > 50 and red(2.8, bottom) == 0


def test_offset_aac_and_rotated_video_keep_compatible_path(monkeypatch):
    from types import SimpleNamespace
    import json
    import video_ad_inserter_core as core
    streams = [dict(codec_type='video', codec_name='h264', width=1920, height=1080,
                    pix_fmt='yuv420p', side_data_list=[{'side_data_type': 'Display Matrix'}]),
               dict(codec_type='audio', codec_name='aac', profile='LC', start_time='0.400000')]
    fmt = dict(format_name='mov,mp4', start_time='0.000000', duration='4')
    monkeypatch.setattr(core, 'run_capture', lambda _: SimpleNamespace(
        returncode=0, stdout=json.dumps(dict(streams=streams, format=fmt))))
    info = probe_media('ffprobe', 'clip')
    assert not info.cuda_decode_candidate and not info.can_copy_aac
    assert 'asetpts=PTS-STARTPTS' in s._audio_options(info)
