from __future__ import annotations

from hashlib import sha256
from math import floor
import os
from pathlib import Path
import re
from subprocess import TimeoutExpired

import requests

from episode_similarity import FrameIndex, _prefix_match
from episode_trim import (EpisodeAnalysis, EpisodeTrimError, Interval, _episode_parts, _read_media, _title_key,
                          _transitions, _valid_interval, _verify_interval, analyse_episode, find_typed_anime)
from i18n import tr
from season_matching import (RATE, WINDOW, common_themes, match_theme, read_sound, reference_edges,
                             shared_edges, sound_agreement, theme_from)


VIDEO_SUFFIXES = {'.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v'}
JETVIDEO_EXPORT = re.compile(r'_(?:no_intro_outro|trimmed)(?:_\d+)?$', re.I)
THEME_KINDS = ('op', 'ed')


def source_order(path):
    return tuple(int(piece) if i % 2 else piece.casefold()
                 for i, piece in enumerate(re.split(r'(\d+)', Path(path).name)))


def season_files(folder):
    return [str(path) for path in sorted(Path(folder).iterdir(), key=source_order)
            if path.is_file() and path.suffix.casefold() in VIDEO_SUFFIXES and not JETVIDEO_EXPORT.search(path.stem)]


def _scope(source):
    try:
        title, season, _ = _episode_parts(source)
        value = f'{_title_key(title)}\0{season}'
    except EpisodeTrimError:
        value = os.path.normcase(str(Path(source).resolve().parent))
    return sha256(os.fsencode(value)).hexdigest()


class SeasonEpisode:
    def __init__(self, source, ffmpeg, ffprobe, cache, cancel):
        self.source = source
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.cache = cache
        self.cancel = cancel
        stat = Path(source).stat()
        self.modified, self.size = stat.st_mtime_ns, stat.st_size
        self.scope = _scope(source)
        self.media, self.duration = _read_media(ffprobe, source)
        self.windows = {}
        self.analysis = None
        self.head_end = floor(min(WINDOW, self.duration * .5) * RATE)
        self.tail_start = floor(max(self.head_end / RATE, self.duration - WINDOW) * RATE)
        self.length = floor(self.duration * RATE)

    def _frames(self, start, end):
        count = end - start
        read = self.cache.frames(self.ffmpeg, self.source, start / RATE, count / RATE, self.cancel)[:count]
        return tuple(read) + (None,) * max(0, count - len(read))

    def window(self, kind):
        if kind not in self.windows:
            start, end = (0, self.head_end) if kind == 'op' else (self.tail_start, self.length)
            self.windows[kind] = start / RATE, self._frames(start, end)
        return self.windows[kind]

    def _verify(self, kind, candidate):
        if not _valid_interval(candidate.start, candidate.end, self.duration, kind):
            return None
        return _verify_interval(self.ffmpeg, self.source, self.duration, kind,
                                Interval(candidate.start, min(candidate.end, self.duration)), aligned_start=True)

    def _refined(self, kind, edges):
        if not _valid_interval(edges.start, edges.end, self.duration, kind):
            return None
        _, gaps = _transitions(self.ffmpeg, self.source, edges.end, self.duration, 1.4)
        gap = min(gaps, key=lambda span: abs(span.start - edges.end), default=None)
        end = gap.end if gap and abs(gap.start - edges.end) <= .23 else edges.end
        if _valid_interval(edges.start, end, self.duration, kind):
            return Interval(edges.start, min(end, self.duration))
        return None

    def _sound_score(self, theme, candidate):
        if not theme.sound or self.cancel.is_set():
            return 0.0
        current = read_sound(self.ffmpeg, self.source, candidate.start, theme.duration, self.cancel)
        return sound_agreement(theme.sound, current)

    def search(self, kind):
        themes = self.cache.themes(self.scope, kind)
        if not themes:
            return None, None
        window = self.window(kind)
        hits = [(match, theme) for theme in themes if (match := match_theme(theme, window))
                and _valid_interval(match.start, match.end, self.duration, kind)]
        suggested = None
        for candidate, theme in sorted(hits, key=lambda row: row[0].score, reverse=True):
            verified = self._verify(kind, candidate)
            if verified and (candidate.score >= .51 or self._sound_score(theme, candidate) >= .60):
                return verified, None
            edges = reference_edges(self.ffmpeg, self.source, candidate, theme, self.cancel)
            if edges and (precise := self._refined(kind, edges)):
                return precise, None
            suggested = suggested or verified or Interval(candidate.start, min(candidate.end, self.duration))
        return None, suggested

    def remember(self, kind, span):
        if self.cancel.is_set() or not _valid_interval(span.start, span.end, self.duration, kind):
            return
        window = self.window(kind)
        for known in self.cache.themes(self.scope, kind):
            hit = match_theme(known, window)
            if hit and abs(hit.start - span.start) <= .9 and abs(hit.end - span.end) <= .9:
                return
        use_audio = bool(self.analysis.audio)
        theme = theme_from(self.ffmpeg, self.source, window, span.start, span.end, use_audio, self.cancel)
        if theme and not self.cancel.is_set():
            self.cache.remember(self.scope, kind, theme)

    def analyse(self, session, videos, mal_id=None, local_only=False, episode_number=None):
        confirmed, proposals = {}, {}
        for kind in THEME_KINDS:
            if self.cancel.is_set():
                break
            trusted, estimate = self.search(kind)
            if trusted:
                confirmed[kind] = trusted
            elif estimate:
                proposals[kind] = estimate
        self.analysis = analyse_episode(
            self.ffmpeg, self.ffprobe, self.source, self.cancel, videos,
            inspected_media=(self.media, self.duration), matches=confirmed,
            compare_previous=len(videos) == 1 and episode_number is None, session=session, mal_id=mal_id,
            local_only=local_only, episode_number=episode_number,
        )
        for kind, estimate in proposals.items():
            if kind not in self.analysis.confirmed:
                self.analysis.suggested[kind] = estimate
        for kind, span in self.analysis.confirmed.items():
            self.remember(kind, span)

    def recap_against(self, index):
        choices = {**self.analysis.suggested, **self.analysis.confirmed}
        if 'recap' in choices:
            return
        opening = choices.get('op')
        if opening and opening.start >= 10 and index.exact:
            results = self.window('op')[1][:round(min(opening.start, 240) * RATE)]
            last = _prefix_match(results, index, opening.start)
            if last is not None:
                self.analysis.suggested['recap'] = Interval(0, last)

    def add_story_frames(self, index):
        # Avoid recalling the shared opening/end credits or an earlier recap as story evidence.
        choices = {**self.analysis.suggested, **self.analysis.confirmed}
        removed = sorted((round(span.start * RATE), round(span.end * RATE)) for span in choices.values())
        head, tail = self.window('op')[1], self.window('ed')[1]
        middle = self._frames(self.head_end, self.tail_start)
        all_frames = head + middle + tail
        start = 0
        for before, after in removed:
            if before > start:
                index.add(all_frames[start:before])
            start = max(start, after)
        index.add(all_frames[start:])


def _discover_group(entries, cancel, *, target=None):
    for kind in THEME_KINDS:
        if target is not None and kind in target.analysis.confirmed:
            continue
        pending = [episode for episode in entries if kind not in episode.analysis.confirmed]
        if not pending or cancel.is_set():
            continue
        # Reliable references take precedence, including ones learned later in the folder.
        for episode in pending:
            trusted, estimate = episode.search(kind)
            if trusted:
                episode.analysis.confirmed[kind] = trusted
                episode.analysis.suggested.pop(kind, None)
            elif estimate:
                episode.analysis.suggested[kind] = estimate
        pending = [episode for episode in pending if kind not in episode.analysis.confirmed]
        if len(pending) < 2:
            continue
        for first, second in zip(pending[:4], pending[1:5]):
            if cancel.is_set():
                return
            pair = common_themes(first.window(kind), second.window(kind))
            if not pair:
                continue
            direct = [episode._verify(kind, match) for episode, match in zip((first, second), pair)]
            fine = (shared_edges(first.ffmpeg, (first.source, second.source), pair, cancel)
                    if not all(direct) else None)
            for index, (episode, match) in enumerate(zip((first, second), pair)):
                if not _valid_interval(match.start, match.end, episode.duration, kind):
                    continue
                verified = direct[index]
                if verified is None and fine:
                    verified = episode._refined(kind, fine[index])
                if verified and match.score >= .66:
                    episode.analysis.confirmed[kind] = verified
                    episode.analysis.suggested.pop(kind, None)
                    episode.remember(kind, verified)
                else:
                    episode.analysis.suggested.setdefault(kind, Interval(match.start, min(match.end, episode.duration)))
            if first.cache.themes(first.scope, kind):
                for episode in pending:
                    if kind not in episode.analysis.confirmed:
                        trusted, estimate = episode.search(kind)
                        if trusted:
                            episode.analysis.confirmed[kind] = trusted
                            episode.analysis.suggested.pop(kind, None)
                        elif estimate:
                            episode.analysis.suggested[kind] = estimate
                break


def _nearby_sources(source):
    try:
        title, season, number = _episode_parts(source)
        folder = Path(source).parent
        candidates = season_files(folder)
    except (EpisodeTrimError, OSError):
        return []
    peers = {}
    for path in candidates:
        try:
            name, part, index = _episode_parts(path)
        except EpisodeTrimError:
            continue
        if (_title_key(title) == _title_key(name) and season == part and 0 < abs(index-number) <= 3
                and not Path(path).is_symlink()):
            peers.setdefault(index, path)
    return [peers[i] for i in sorted(peers,key=lambda i:(abs(i-number),i))[:2]]


def _compare_neighbours(ep, cancel, status, failed):
    # Additional files are local references only. Do not look them up online
    # or return them in the list to be exported.
    group = [ep]
    for path in _nearby_sources(ep.source):
        if cancel.is_set():
            return
        try:
            peer = SeasonEpisode(path,ep.ffmpeg,ep.ffprobe,ep.cache,cancel)
            audio = [s for s in peer.media['streams'] if s['codec_type']=='audio']
            peer.analysis = EpisodeAnalysis(peer.duration, {}, {}, audio)
            group.append(peer)
        except (ValueError, RuntimeError, OSError, TimeoutExpired) as exc:
            failed(path,exc)
    if len(group) > 1:
        status(tr('Сравниваю с соседними сериями на диске…'))
        _discover_group(group, cancel, target=ep)
    elif not ep.analysis.notice:
        ep.analysis.notice = tr('Рядом нет серий с таким же названием и номером сезона.')


def analyse_season(ffmpeg, ffprobe, videos, cache, cancel, status, failed, *, mal_id=None, neighbours=False,
                   local_only=False, keep_order=False, anime_title='', episode_numbers=None):
    episodes, groups = [], {}
    with requests.Session() as session:
        ordered = videos if keep_order else sorted(videos, key=source_order)
        lookup_error = ''
        if anime_title and not local_only and not cancel.is_set():
            status('Ищу аниме в каталогах…')
            try:
                mal_id = find_typed_anime(session,anime_title,max((episode_numbers or {}).values(),default=1))
            except EpisodeTrimError as error:
                lookup_error = str(error)
        for number, source in enumerate(ordered, start=1):
            if cancel.is_set():
                return episodes
            status(tr('Ищу заставки {0}/{1}…').format(number, len(videos)))
            try:
                episode = SeasonEpisode(source, ffmpeg, ffprobe, cache, cancel)
                if anime_title:
                    scope = f'mal:{mal_id}' if mal_id else f'title:{_title_key(anime_title)}'
                    episode.scope = sha256(scope.encode()).hexdigest()
                episode.analyse(session, videos, mal_id=mal_id, local_only=local_only or bool(lookup_error),
                                episode_number=(episode_numbers or {}).get(source))
                if lookup_error:
                    episode.analysis.notice = lookup_error
                if neighbours and not anime_title and len(videos)==1 and len(episode.analysis.confirmed)<2:
                    _compare_neighbours(episode,cancel,status,failed)
                episodes.append(episode)
                groups.setdefault(episode.scope, []).append(episode)
            except (ValueError, RuntimeError, OSError, TimeoutExpired) as error:
                failed(source, error)
    for group in groups.values():
        _discover_group(group, cancel)
        if len(group) < 2 or cancel.is_set():
            continue
        index = FrameIndex()
        for position, episode in enumerate(group, start=1):
            if cancel.is_set():
                return episodes
            status(tr('Сравниваю начало с предыдущими сериями · {0}/{1}').format(position, len(group)))
            episode.recap_against(index)
            if position < len(group):
                episode.add_story_frames(index)
    return episodes
