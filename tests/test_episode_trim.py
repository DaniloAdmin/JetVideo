import queue
from random import Random
import shutil
import subprocess
from threading import Event
from types import SimpleNamespace

import pytest

import episode_trim
from episode_similarity import _prefix_match
from episode_trim import EpisodeTrimError, Interval, episode_identity, run_episode_trim, validate_removals
from video_ad_inserter_core import probe_media


def test_episode_numbers_in_common_release_names():
    assert episode_identity('JoJo_no_Kimyo_na_Boken_Stardust_Crusaders_S02E04.mp4') == (
        'JoJo no Kimyo na Boken Stardust Crusaders', 4,
    )
    assert episode_identity('[Release] Odd Taxi - 02v2 [1080p].mkv') == ('Odd Taxi', 2)
    with pytest.raises(EpisodeTrimError):
        episode_identity('video.mp4')


def test_catalog_opening_is_shifted_by_local_transition(monkeypatch):
    transitions = iter([([], [Interval(248.02, 248.52)]), ([158.054], [])])
    monkeypatch.setattr(episode_trim, '_transitions', lambda *_: next(transitions))
    assert episode_trim._verify_interval('ffmpeg', 'episode.mp4', 1421.57, 'op', Interval(154.96, 244.96)) == (
        Interval(158.054, 248.52)
    )


def test_catalog_intervals_need_local_evidence(monkeypatch):
    monkeypatch.setattr(episode_trim, '_transitions', lambda *_: ([251.11], []))
    assert episode_trim._verify_interval('ffmpeg', 'episode.mp4', 1421.57, 'op', Interval(158, 248)) is None


def test_opening_aligned_against_previous_episode_uses_independent_start(monkeypatch):
    transitions = iter([([], [Interval(122.018, 122.518)]), ([32.053], [])])
    monkeypatch.setattr(episode_trim, '_transitions', lambda *_: next(transitions))
    assert episode_trim._verify_interval('ffmpeg', 'episode.mp4', 1422, 'op', Interval(31.949, 122.414),
                                         aligned_start=True) == Interval(32.053, 122.518)


def test_unconfirmed_opening_keeps_the_verified_ending_and_requests_review(tmp_path, monkeypatch):
    source = tmp_path / 'Series S02E06.mp4'
    media = {'streams': [{'codec_type': 'video'}]}
    opening, ending = Interval(41.949, 131.949), Interval(1319, 1405)
    verified_ending = Interval(1319.130, 1407.052)
    monkeypatch.setattr(episode_trim, '_read_media', lambda *_: (media, 1422))
    monkeypatch.setattr(episode_trim, '_catalog_intervals', lambda *_: {'op': opening, 'ed': ending})
    monkeypatch.setattr(episode_trim, '_verify_interval',
                        lambda _ff, _src, _duration, kind, _candidate: verified_ending if kind == 'ed' else None)
    analysis = episode_trim.analyse_episode('ffmpeg', 'ffprobe', str(source), Event())
    assert analysis.confirmed == {'ed': verified_ending}
    assert analysis.suggested == {'op': opening}
    assert analysis.needs_review


def test_late_repeated_shots_before_opening_can_be_reviewed_as_recap():
    random = Random(6)
    current = [random.getrandbits(128) for _ in range(96)]
    assert _prefix_match(current, current[73:96], 32.1) == 32.1
    assert _prefix_match(current, current[88:96], 32.1) is None
    assert _prefix_match(current, [current[-1]], 32.1) is None


def test_recap_can_touch_opening_but_cannot_overlap_it():
    recap, opening, ending = Interval(0, 32), Interval(32, 122), Interval(1319, 1407)
    assert validate_removals({'recap': recap, 'op': opening, 'ed': ending}, 1422) == [
        Interval(122, 1319), Interval(1407, 1422),
    ]
    with pytest.raises(EpisodeTrimError):
        validate_removals({'recap': Interval(0, 33), 'op': opening}, 1422)


def test_removes_two_chapters_and_keeps_post_credits_and_audio(tmp_path, monkeypatch):
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('External FFmpeg required')

    chapters = tmp_path / 'chapters.txt'
    chapters.write_text(''';FFMETADATA1
[CHAPTER]
TIMEBASE=1/1
START=0
END=5
title=Before opening
[CHAPTER]
TIMEBASE=1/1
START=5
END=25
title=Opening
[CHAPTER]
TIMEBASE=1/1
START=25
END=71
title=Episode
[CHAPTER]
TIMEBASE=1/1
START=71
END=91
title=Ending
[CHAPTER]
TIMEBASE=1/1
START=91
END=100
title=Next episode
''', encoding='utf-8')
    source = tmp_path / 'episode.mp4'
    args = [ffmpeg, '-v', 'error']
    for color, duration in [('red', 5), ('green', 20), ('blue', 46), ('yellow', 20), ('magenta', 9)]:
        args += ['-f', 'lavfi', '-i', f'color=c={color}:s=64x64:r=4:d={duration}']
    args += ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=100',
             '-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=16000:duration=100',
             '-i', str(chapters), '-map_chapters', '7',
             '-filter_complex', '[0:v][1:v][2:v][3:v][4:v]concat=n=5:v=1:a=0[v]',
             '-map', '[v]', '-map', '5:a', '-map', '6:a', '-c:v', 'libx264', '-c:a', 'aac', str(source)]
    subprocess.run(args, capture_output=True, check=True, timeout=30)
    original = source.read_bytes()

    def unexpected_lookup(*_):
        pytest.fail('Chapters should work offline')

    monkeypatch.setattr(episode_trim, '_catalog_intervals', unexpected_lookup)
    owner = SimpleNamespace(events=queue.Queue(), cancel_event=Event(), _monitor_cancel=lambda _: None)
    run_episode_trim(owner, [str(source)], tmp_path, ffmpeg, ffprobe, 19)
    result = tmp_path / 'episode_no_intro_outro.mp4'
    assert owner.events.queue[-1] == ('done', 1, 0, str(tmp_path)), list(owner.events.queue)[-4:]
    assert probe_media(ffprobe, str(result)).duration == pytest.approx(60, abs=.15)
    assert source.read_bytes() == original
    assert not list(tmp_path.glob('.jetvideo-trim-*'))
    assert subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'a',
                                    '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', str(result)]).splitlines() == [b'audio', b'audio']
    for timestamp, rgb_channel in [(1, 0), (9, 2)]:
        sample = subprocess.check_output([ffmpeg, '-v', 'error', '-ss', str(timestamp), '-i', str(result),
                                          '-frames:v', '1', '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
        assert sample[rgb_channel] > 200 and sample[(rgb_channel + 1) % 3] < 40
    last = subprocess.check_output([ffmpeg, '-v', 'error', '-ss', '58', '-i', str(result), '-frames:v', '1',
                                    '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
    assert last[0] > 200 and last[1] < 40 and last[2] > 200
