from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from subprocess import TimeoutExpired
import unicodedata
from uuid import uuid4

import requests

from episode_similarity import repeated_intro_start, repeated_prefix_end
from i18n import tr
from media_files import commit_new_file
from video_ad_inserter_core import PAD_TO_EVEN, run_capture
from video_splitter import _write_plain, available_path


@dataclass(frozen=True)
class Interval:
    start: float
    end: float


@dataclass
class EpisodeAnalysis:
    duration: float
    confirmed: dict[str, Interval]
    suggested: dict[str, Interval]
    audio: list[dict]
    notice: str = ''

    @property
    def needs_review(self):
        return len(self.confirmed) != 2 or bool(self.suggested)


class EpisodeTrimError(ValueError):
    pass


CHAPTER_NAMES = {
    'op': {'op', 'opening', 'intro', 'opening credits', 'опенинг', 'опенінг', 'вступление'},
    'ed': {'ed', 'ending', 'outro', 'end credits', 'ending credits', 'эндинг', 'ендинг', 'титры', 'титри'},
    'recap': {'recap', 'previously', 'previously on', 'в предыдущих сериях', 'у попередніх серіях'},
}
INTERVAL_LABELS = {'recap': 'Повтор предыдущей серии', 'op': 'Опенинг', 'ed': 'Эндинг'}
EPISODE_NAME = re.compile(
    r'^(?P<title>.+?)(?:\s+S(?P<season>\d{1,2})\s*E|\s+-\s+|\s+(?:ep(?:isode)?|серия|серія)\s*)(?P<episode>\d{1,4})(?=\b|v\d)',
    re.IGNORECASE,
)
ANILIST_QUERY = '''query($title: String) {
  Page(perPage: 12) { media(search: $title, type: ANIME) {
    idMal episodes title { romaji english native } synonyms
  } }
}'''
BLACK_FRAME = re.compile(r'black_start:(\S+)\s+black_end:(\S+)')
SCENE_FRAME = re.compile(r'pts_time:\s*([0-9.]+)')


def _title_key(title):
    normalized = unicodedata.normalize('NFKD', title.casefold()).replace('ou', 'o')
    return ''.join(character for character in normalized if character.isalnum())


def find_typed_anime(session, title, episode):
    key = _title_key(title)
    if key in _TV_ALIASES:
        return _TV_ALIASES[key]
    if re.search('[а-яёіїє]', title, re.I):
        try:
            response = session.get('https://shikimori.one/api/animes',
                                   params={'search': title, 'limit': 12},
                                   headers={'User-Agent': 'JetVideo Next (+https://github.com/DaniloAdmin/JetVideo)'},
                                   timeout=(4, 8))
            response.raise_for_status()
            matches = {row['id'] for row in response.json()
                       if row.get('kind') in ('tv','ona','ova')
                       and (not row.get('episodes') or episode <= row['episodes'])
                       and any(key == _title_key(name) for name in (row.get('russian'),row.get('name')) if name)}
            if len(matches)==1:
                return matches.pop()
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass
    try:
        return _find_anime(session, title, episode)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        raise EpisodeTrimError('Каталоги не подтвердили название. Укажи точное название сезона или номер серии.') from None


def _episode_parts(source):
    name = re.sub(r'\[[^\]]*\]', ' ', Path(source).stem).replace('_', ' ')
    match = EPISODE_NAME.match(' '.join(name.split()))
    if not match or int(match['episode']) < 1:
        raise EpisodeTrimError(tr('Не удалось определить название и номер серии из имени файла.'))
    season = int(match['season']) if match['season'] else None
    return match['title'].strip(), season, int(match['episode'])


def episode_identity(source):
    title, _, number = _episode_parts(source)
    return title, number


def _previous_episode(source, other_sources):
    try:
        title, season, number = _episode_parts(source)
    except EpisodeTrimError:
        return None
    if number <= 1:
        return None
    source = Path(source)
    title_key = _title_key(title)
    allowed = {'.mp4', '.mkv', '.mov', '.webm', '.m4v', '.avi'}
    peers = [Path(path) for path in other_sources] + sorted(source.parent.iterdir())
    for candidate in peers:
        if (candidate.suffix.lower() not in allowed or not candidate.is_file()
                or '_no_intro_outro' in candidate.stem.casefold()):
            continue
        try:
            other_title, other_season, other_number = _episode_parts(candidate)
        except EpisodeTrimError:
            continue
        if other_season == season and other_number == number - 1 and _title_key(other_title) == title_key:
            return candidate
    return None


def _find_anime(session, title, number):
    title_key = _title_key(title)
    searches = (title, ' '.join(title.split()[-2:]))
    for search in dict.fromkeys(searches):
        response = session.post('https://graphql.anilist.co', json={
            'query': ANILIST_QUERY, 'variables': {'title': search},
        }, timeout=(4, 8))
        response.raise_for_status()
        matches = set()
        for series in response.json()['data']['Page']['media']:
            if not series.get('idMal') or (series.get('episodes') and number > series['episodes']):
                continue
            names = list(series['title'].values()) + (series.get('synonyms') or [])
            if any(title_key == _title_key(name) for name in names if name):
                matches.add(series['idMal'])
        if len(matches) == 1:
            return matches.pop()
        if matches:
            break
    raise EpisodeTrimError(tr('AniList не распознал название однозначно. Укажи ID сериала из MyAnimeList или сравни несколько серий.'))


# The 2012 TV adaptation shares its Japanese name with an OVA. Match only
# exact localized TV titles, first season, TV-length episodes and its numbering.
_TV_ALIASES = {_title_key(name): 14719 for name in (
    'Неймовірні пригоди Джоджо', 'Химерні пригоди Джоджо',
    'Невероятные приключения ДжоДжо', 'JoJo no Kimyou na Bouken (TV)',
)}

def _catalog_intervals(session, source, duration, *, mal_id=None, episode_number=None, approximate=None):
    if episode_number is not None:
        title, season, number = '', None, episode_number
    else:
        try:
            title, season, number = _episode_parts(source)
        except EpisodeTrimError:
            stem = Path(source).stem.strip()
            if not mal_id or not re.fullmatch(r'[0-9]{1,4}', stem) or int(stem) < 1:
                raise
            title, season, number = '', None, int(stem)
    anime = mal_id
    if not anime and season in (None, 1) and number <= 26 and 1200 <= duration <= 1620:
        anime = _TV_ALIASES.get(_title_key(title))
    service = 'AniList'
    try:
        if not anime:
            anime = _find_anime(session, title, number)
        service = 'AniSkip'
        response = session.get(f'https://api.aniskip.com/v2/skip-times/{anime}/{number}',
                               params=[('types', 'op'), ('types', 'ed'), ('types', 'recap'),
                                       ('episodeLength', '0' if approximate is not None else f'{duration:.3f}')], timeout=(4, 8))
        if response.status_code == 404:
            return {}
        response.raise_for_status()
        rows = response.json().get('results') or []
        matches = {'op': [], 'ed': [], 'recap': []}
        rough = {'op': [], 'ed': []}
        for row in rows:
            kind = row.get('skipType')
            if kind not in matches:
                continue
            media_length = float(row['episodeLength'])
            start, end = float(row['interval']['startTime']), float(row['interval']['endTime'])
            distance = abs(media_length - duration)
            if _valid_interval(start, end, duration, kind):
                interval = Interval(start, min(end, duration))
                if distance <= 6:
                    matches[kind].append((distance, interval))
                elif approximate is not None and kind in rough:
                    rough[kind].append((distance, interval))
        if approximate is not None:
            approximate.update((kind, min(rows,key=lambda v:v[0])[1])
                               for kind, rows in rough.items() if rows and not matches[kind])
    except EpisodeTrimError:
        raise
    except (requests.RequestException, ValueError, KeyError, AttributeError, TypeError) as exc:
        raise EpisodeTrimError(f'{service} · Не удалось получить ответ. Повтори позже.') from exc
    return {kind: min(options, key=lambda match: match[0])[1] for kind, options in matches.items() if options}


def _valid_interval(start, end, duration, kind):
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + .25):
        return False
    if kind == 'recap':
        return 5 <= end - start <= 240 and end <= duration * .36
    if not 20 <= end - start <= min(240, duration * .28):
        return False
    return end <= duration * .5 if kind == 'op' else start >= duration * .65


def _chapter_intervals(chapters, duration):
    result = {}
    for kind, names in CHAPTER_NAMES.items():
        hits = []
        for chapter in chapters:
            tag = str(chapter.get('tags', {}).get('title', '')).strip().casefold()
            if tag not in names:
                continue
            start, end = float(chapter['start_time']), float(chapter['end_time'])
            if _valid_interval(start, end, duration, kind):
                hits.append(Interval(start, min(end, duration)))
        if len(hits) == 1:
            result[kind] = hits[0]
    return result


def _transitions(ffmpeg, source, at, duration, radius):
    start = max(0, at - radius)
    sample_length = min(duration, at + radius) - start
    process = run_capture([
        ffmpeg, '-hide_banner', '-nostdin', '-threads', '2', '-filter_threads', '1',
        '-ss', f'{start:.6f}', '-t', f'{sample_length:.6f}', '-i', source,
        '-map', '0:V:0', '-an', '-sn', '-vf', r'scale=320:-2,blackdetect=d=0.12:pix_th=0.06,select=gt(scene\,0.22),showinfo',
        '-f', 'null', '-',
    ])
    if process.returncode:
        raise EpisodeTrimError(tr('Не удалось проверить переходы в исходном видео.'))
    cuts = [start + float(t) for t in SCENE_FRAME.findall(process.stderr)]
    gaps = [Interval(start + float(a), start + float(b)) for a, b in BLACK_FRAME.findall(process.stderr)]
    return cuts, [gap for gap in gaps if gap.end - gap.start <= 2 and 0 <= gap.start - start < sample_length - .1]


def _verify_interval(ffmpeg, source, duration, kind, candidate, *, aligned_start=False):
    # Some editions include the next-episode preview in the catalog ending.
    # Prefer the earlier boundary only with a scene change at the start,
    # a short blackout at 90 s and a separate sequence after the blackout.
    if (kind == 'ed' and not aligned_start and 94 <= candidate.end-candidate.start <= 115
            and 8 <= duration-(candidate.start+90) <= 40):
        starts, _ = _transitions(ffmpeg, source, candidate.start, duration, 1.25)
        start = min(starts, key=lambda n:abs(n-candidate.start), default=None)
        if start is not None and abs(start-candidate.start) <= .35:
            cuts, gaps = _transitions(ffmpeg, source, start+90, duration, 6)
            breaks = [gap for gap in gaps if abs(gap.start-(start+90)) <= .30
                      and .2 <= gap.end-gap.start <= 1.2 and candidate.end-gap.end >= 3
                      and sum(cut > gap.end+.2 for cut in cuts) >= 2]
            if len(breaks) == 1 and _valid_interval(start, breaks[0].end, duration, kind):
                return Interval(start, breaks[0].end)
    end_cuts, gaps = _transitions(ffmpeg, source, candidate.end, duration, 6)
    end_gap = min(gaps, key=lambda gap: abs(gap.start - candidate.end), default=None)
    end_cut = min(end_cuts, key=lambda cut: abs(cut - candidate.end), default=None)
    if end_gap and abs(end_gap.start - candidate.end) <= 4.5:
        shift = end_gap.start - candidate.end
        end = end_gap.end
    elif kind == 'ed' and abs(duration - candidate.end) <= .35:
        shift, end = 0, duration
    elif end_cut is not None and abs(end_cut - candidate.end) <= .24:
        shift, end = end_cut - candidate.end, end_cut
    else:
        return None
    expected = candidate.start + shift if kind == 'op' and not aligned_start else candidate.start
    if kind == 'op' and candidate.start <= .25 and abs(shift) <= .45:
        start = 0.0
    else:
        cuts, _ = _transitions(ffmpeg, source, expected, duration, 1.25)
        cut = min(cuts, key=lambda t: abs(t - expected), default=None)
        if cut is None or abs(cut - expected) > (.45 if kind == 'op' else .60):
            return None
        start = cut
    # A black frame before later content belongs to the transition, not the preview.
    return Interval(start, min(end, duration)) if _valid_interval(start, end, duration, kind) else None


def _read_media(ffprobe, source):
    probe = run_capture([ffprobe, '-v', 'error', '-show_streams', '-show_format', '-show_chapters',
                         '-of', 'json', str(source)])
    if probe.returncode:
        raise EpisodeTrimError(tr('FFprobe не смог прочитать файл.'))
    media = json.loads(probe.stdout)
    duration = float(media.get('format', {}).get('duration', 0))
    streams = media['streams']
    if (not math.isfinite(duration) or duration <= 0
            or sum(s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic', 0)
                   for s in streams) != 1):
        raise EpisodeTrimError(tr('Для удаления заставок нужен файл с одним видеопотоком и известной длительностью.'))
    return media, duration


def _reference_intro(session, ffmpeg, previous, media, duration):
    chapter = _chapter_intervals(media.get('chapters', []), duration).get('op')
    if chapter:
        return chapter
    candidate = _catalog_intervals(session, previous, duration).get('op')
    return _verify_interval(ffmpeg, str(previous), duration, 'op', candidate) if candidate else None


def analyse_episode(ffmpeg, ffprobe, source, cancel, other_sources=(), *,
                    inspected_media=None, matches=None, compare_previous=True, session=None, mal_id=None, local_only=False,
                    episode_number=None):
    from contextlib import nullcontext

    media, duration = inspected_media or _read_media(ffprobe, source)
    streams = media['streams']
    if any(s['codec_type'] == 'subtitle' for s in streams):
        raise EpisodeTrimError(tr('В файле есть встроенные дорожки субтитров. Этот режим пока не переносит их в результат.'))
    intervals = _chapter_intervals(media.get('chapters', []), duration)
    marked_recap = intervals.pop('recap', None)
    for kind, span in (matches or {}).items():
        intervals.setdefault(kind, span)
    audio = [stream for stream in streams if stream['codec_type'] == 'audio']
    analysis = EpisodeAnalysis(duration, intervals, {}, audio)
    candidates = {}
    previous = _previous_episode(source, other_sources) if compare_previous and not cancel.is_set() else None
    previous_duration = None
    try:
        with (nullcontext(session) if session is not None else requests.Session()) as catalog:
            if len(intervals) < 2 and not local_only and not cancel.is_set():
                try:
                    options = {'mal_id': mal_id} if mal_id else {}
                    rough = {}
                    if episode_number is not None:
                        options.update(episode_number=episode_number,approximate=rough)
                    candidates = _catalog_intervals(catalog, source, duration, **options)
                    analysis.suggested.update((kind,span) for kind,span in rough.items() if kind not in intervals)
                    if rough:
                        analysis.notice = 'В AniSkip есть таймкоды другой версии серии. Проверь предложенные границы.'
                    elif not candidates:
                        analysis.notice = tr('В AniSkip нет подходящей разметки для этой версии серии.')
                except EpisodeTrimError as error:
                    analysis.notice = str(error)
                marked_recap = marked_recap or candidates.pop('recap', None)
                for kind, candidate in candidates.items():
                    if kind not in intervals and not cancel.is_set():
                        confirmed = _verify_interval(ffmpeg, source, duration, kind, candidate)
                        if confirmed:
                            intervals[kind] = confirmed
            if previous and not cancel.is_set():
                previous_media, previous_duration = _read_media(ffprobe, previous)
                if not mal_id and 'op' in candidates and 'op' not in intervals:
                    reference = _reference_intro(catalog, ffmpeg, previous, previous_media, previous_duration)
                    if reference:
                        start = repeated_intro_start(ffmpeg, source, candidates['op'], previous, reference, cancel)
                        if start is not None and not cancel.is_set():
                            estimate = Interval(start, start + reference.end - reference.start)
                            verified = _verify_interval(ffmpeg, source, duration, 'op', estimate, aligned_start=True)
                            if verified:
                                intervals['op'] = verified
                            else:
                                candidates['op'] = estimate
    except (OSError, EpisodeTrimError, TimeoutExpired) as error:
        analysis.notice = str(error)
    analysis.suggested.update((kind, span) for kind, span in candidates.items() if kind not in intervals)
    opening = intervals.get('op') or analysis.suggested.get('op')
    if marked_recap:
        analysis.suggested['recap'] = marked_recap
    elif previous_duration and opening and not cancel.is_set():
        try:
            end = repeated_prefix_end(ffmpeg, source, previous, previous_duration, opening.start, cancel)
            if end is not None:
                analysis.suggested['recap'] = Interval(0, end)
        except OSError:
            pass
    if 'op' in intervals and 'ed' in intervals and intervals['op'].end > intervals['ed'].start:
        analysis.suggested.update(intervals)
        intervals.clear()
    return analysis


def validate_removals(intervals, duration):
    position = 0.0
    kept = []
    for span in sorted(intervals.values(), key=lambda item: item.start):
        if not position <= span.start < span.end <= duration:
            raise EpisodeTrimError(tr('Проверь границы. Отрезки должны быть внутри видео и не перекрываться.'))
        if span.start - position >= .02:
            kept.append(Interval(position, span.start))
        position = span.end
    if duration - position >= .02:
        kept.append(Interval(position, duration))
    if not kept:
        raise EpisodeTrimError(tr('После вырезания должен остаться хотя бы один фрагмент.'))
    return kept


def _export_args(ffmpeg, source, duration, intervals, audio, crf):
    kept = validate_removals(intervals, duration)
    args = [ffmpeg, '-hide_banner', '-nostdin', '-y', '-filter_complex_threads', '2']
    tracks = len(audio)
    inputs = []
    filters = []
    for i, span in enumerate(kept):
        args += ['-threads', '2', '-ss', f'{span.start:.6f}', '-t', f'{span.end - span.start:.6f}', '-i', source]
        filters.append(f'[{i}:V:0]setpts=PTS-STARTPTS,{PAD_TO_EVEN},format=yuv420p[v{i}]')
        inputs.append(f'[v{i}]')
        for j in range(tracks):
            filters.append(f'[{i}:a:{j}]aresample=async=1:first_pts=0[a{i}_{j}]')
            inputs.append(f'[a{i}_{j}]')
    labels = ['[video]'] + [f'[audio{j}]' for j in range(tracks)]
    filters.append(''.join(inputs) + f'concat=n={len(kept)}:v=1:a={tracks}' + ''.join(labels))
    args += ['-filter_complex', ';'.join(filters)]
    for label in labels:
        args += ['-map', label]
    args += ['-map_chapters', '-1', '-c:v', 'libx264', '-threads:v', '4', '-fps_mode', 'vfr',
             '-preset', 'veryfast', '-crf', str(crf)]
    if audio:
        args += ['-c:a', 'aac', '-b:a', '192k']
    for j, stream in enumerate(audio):
        args += [f'-disposition:a:{j}', 'default' if stream.get('disposition', {}).get('default') else '0']
        for key in ('language', 'title'):
            if value := stream.get('tags', {}).get(key):
                args += [f'-metadata:s:a:{j}', f'{key}={value}']
    return args, sum(span.end - span.start for span in kept)


def run_episode_trim(owner, videos, output, ffmpeg, ffprobe, crf, reviewer=None, *, force_review=False, cache_path=None):
    from season_matching import SeasonCache
    from season_workflow import analyse_season

    cancel = owner.cancel_event
    successes = failures = 0
    analysis_errors = []

    def failed(source, error):
        analysis_errors.append(str(error))
        owner.events.put(('log', tr('ОШИБКА для {0}: {1}').format(Path(source).name, error)))

    try:
        output.mkdir(parents=True, exist_ok=True)
        with SeasonCache(cache_path) as cache:
            episodes = analyse_season(ffmpeg, ffprobe, videos, cache, cancel,
                                      lambda message: owner.events.put(('status', message)), failed)
            failures = len(analysis_errors)
            if not episodes and analysis_errors and not cancel.is_set():
                owner.events.put(('fatal', analysis_errors[0]))
                return
            pending = [(episode.source, episode.analysis) for episode in episodes
                       if episode.analysis.needs_review or force_review]
            decisions = reviewer(pending, ffmpeg) if pending and reviewer and not cancel.is_set() else None
            decisions = decisions or {}
            for i, episode in enumerate(episodes, start=1):
                if cancel.is_set():
                    break
                source, analysis = episode.source, episode.analysis
                intervals = decisions.get(source, analysis.confirmed)
                staging = output / f'.jetvideo-trim-{uuid4().hex}.tmp'
                try:
                    if not intervals:
                        owner.events.put(('log', tr('Пропущено: {0}').format(Path(source).name)))
                        continue
                    if (stat := Path(source).stat()).st_mtime_ns != episode.modified or stat.st_size != episode.size:
                        raise EpisodeTrimError(tr('Файл изменился во время анализа. Добавь его заново.'))
                    for kind, span in sorted(intervals.items(), key=lambda item: item[1].start):
                        owner.events.put(('log', f'{Path(source).name} · {tr(INTERVAL_LABELS[kind])} · {span.start:.2f}–{span.end:.2f} s'))
                    args, length = _export_args(ffmpeg, source, analysis.duration, intervals, analysis.audio, crf)
                    _write_plain(owner, args, str(staging), length, i, len(episodes),
                                 status=tr('Удаляю заставки {0}/{1}: {2}%'))
                    if cancel.is_set():
                        break
                    suffix = '_no_intro_outro' if {'op', 'ed'} <= intervals.keys() else '_trimmed'
                    destination = available_path(output, f'{Path(source).stem}{suffix}.mp4')
                    commit_new_file(staging, destination)
                    successes += 1
                    owner.events.put(('rendered', str(destination)))
                    owner.events.put(('log', tr('Готово: {0}').format(destination)))
                    for kind in ('op', 'ed'):
                        if kind in intervals and intervals[kind] != analysis.confirmed.get(kind):
                            episode.remember(kind, intervals[kind])
                except (ValueError, RuntimeError, OSError) as error:
                    if cancel.is_set():
                        break
                    failures += 1
                    failed(source, error)
                    if len(videos) == 1:
                        owner.events.put(('fatal', str(error)))
                        return
                finally:
                    staging.unlink(missing_ok=True)
                    owner.events.put(('progress', i * 100))
        owner.events.put(('cancelled', successes, failures) if cancel.is_set()
                         else ('done', successes, failures, str(output)))
    except Exception as error:
        owner.events.put(('cancelled', successes, failures) if cancel.is_set() else ('fatal', str(error)))
