from pathlib import Path
from queue import Queue
from random import Random
import shutil
import subprocess
from threading import Event
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

import episode_trim
from episode_trim import EpisodeAnalysis, Interval, run_episode_trim
from season_matching import SeasonCache, Theme
from season_workflow import analyse_season, season_files


def test_folder_uses_episode_order_and_excludes_previous_exports(tmp_path):
    for name in ('10.mp4', '2.mkv', '1.mp4', '1_no_intro_outro.mp4', '2_trimmed_2.mp4', 'notes.txt'):
        (tmp_path / name).touch()
    assert [Path(path).name for path in season_files(tmp_path)] == ['1.mp4', '2.mkv', '10.mp4']


def _episode(ffmpeg, path, opening, ending, seed):
    def art(number):
        rng = Random(number)
        image = Image.new('RGB', (96, 54))
        canvas = ImageDraw.Draw(image)
        for row in range(6):
            for col in range(12):
                color = rng.randrange(255)
                canvas.rectangle((col * 8, row * 9, col * 8 + 7, row * 9 + 8), fill=(color,) * 3)
        return image.tobytes()

    ffmpeg_args = [ffmpeg, '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', '96x54', '-r', '3',
                   '-i', '-', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '0', '-pix_fmt', 'yuv420p', str(path)]
    with subprocess.Popen(ffmpeg_args, stdin=subprocess.PIPE) as encoder:
        for i in range(240 * 3):
            frame = art(seed + i)
            for start, base in ((opening, 1_000_000), (ending, 2_000_000)):
                offset = i - start * 3
                if 0 <= offset < 45 * 3:
                    frame = art(base + offset)
                elif 45 * 3 <= offset < 45 * 3 + 2:
                    frame = bytes(96 * 54 * 3)
            encoder.stdin.write(frame)
        encoder.stdin.close()
        assert encoder.wait(timeout=20) == 0


def test_season_learns_shared_themes_offline_and_reuses_them(tmp_path, monkeypatch):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('External FFmpeg required')
    for episode, op, ed in ((1, 14, 166), (2, 22, 170), (3, 28, 177)):
        _episode(ffmpeg, tmp_path / f'{episode:02}.mp4', op, ed, episode * 10000)
    db = tmp_path / 'samples.sqlite3'
    files = season_files(tmp_path)

    def no_catalog(*_):
        raise episode_trim.EpisodeTrimError('Offline')

    def fail(path, error):
        pytest.fail(f'{path}: {error}')

    monkeypatch.setattr(episode_trim, '_catalog_intervals', no_catalog)
    with SeasonCache(db) as cache:
        results = analyse_season(ffmpeg, ffprobe, files[:2], cache, Event(), lambda _: None, fail)
        assert len(results) == 2
        assert all(set(item.analysis.confirmed) == {'op', 'ed'} for item in results), [
            (item.analysis.confirmed, item.analysis.suggested) for item in results
        ]

    with SeasonCache(db) as cache:
        results = analyse_season(ffmpeg, ffprobe, files[2:], cache, Event(), lambda _: None, fail)
        intervals = results[0].analysis.confirmed
        assert intervals['op'].start == pytest.approx(28, abs=.35)
        assert intervals['op'].end == pytest.approx(73.667, abs=.35)
        assert intervals['ed'].start == pytest.approx(177, abs=.35)
        assert intervals['ed'].end == pytest.approx(222.667, abs=.35)


def test_cache_uses_file_revision_and_survives_reopen(tmp_path, monkeypatch):
    import season_matching

    source = tmp_path / 'source.mp4'
    source.write_bytes(b'first')
    database = tmp_path / 'cache.sqlite3'
    samples = iter([[100, 101, 102], [200, 201, 202]])
    monkeypatch.setattr(season_matching, 'sample_frames', lambda *_: next(samples))
    event = Event()
    theme = Theme(45, (10, None, 11), (1, 2))
    with SeasonCache(database) as cache:
        assert cache.frames('ffmpeg', source, 0, 1, event) == (100, 101, 102)
        cache.remember('season', 'op', theme)
    with SeasonCache(database) as cache:
        assert cache.frames('ffmpeg', source, 0, 1, event) == (100, 101, 102)
        assert cache.themes('season', 'op') == [theme]
        source.write_bytes(b'longer version')
        assert cache.frames('ffmpeg', source, 0, 1, event) == (200, 201, 202)


def test_batch_requests_one_review_and_keeps_unselected_recaps(tmp_path, monkeypatch):
    import season_workflow

    sources = [tmp_path / f'episode-{i}.mp4' for i in range(1, 4)]
    for source in sources:
        source.write_bytes(b'fixture')
    verified = {'op': Interval(35, 85), 'ed': Interval(173, 223)}
    recap = {'recap': Interval(0, 35)}
    episodes = []
    for i, source in enumerate(sources):
        info = source.stat()
        analysis = EpisodeAnalysis(240, dict(verified), recap.copy() if i else {}, [])
        episodes.append(SimpleNamespace(source=str(source), analysis=analysis, modified=info.st_mtime_ns,
                                        size=info.st_size))
    monkeypatch.setattr(season_workflow, 'analyse_season', lambda *_: episodes)
    exported = []

    def fake_render(_owner, _args, path, length, *_unused, **_options):
        exported.append(length)
        Path(path).write_bytes(b'encoded')

    monkeypatch.setattr(episode_trim, '_write_plain', fake_render)
    requests = []

    def approve(episode_checks, _ffmpeg):
        requests.append([source for source, _ in episode_checks])
        return {str(sources[1]): {**verified, **recap}, str(sources[2]): verified}

    owner = SimpleNamespace(events=Queue(), cancel_event=Event())
    run_episode_trim(owner, list(map(str, sources)), tmp_path / 'out', 'ffmpeg', 'ffprobe', 19, approve)
    assert requests == [[str(sources[1]), str(sources[2])]]
    assert exported == [140, 105, 140]
    assert owner.events.queue[-1] == ('done', 3, 0, str(tmp_path / 'out'))
