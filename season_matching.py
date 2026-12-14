from __future__ import annotations

from array import array
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import zlib

from episode_similarity import SAMPLE_RATE, sample_frames


WINDOW = 420
RATE = SAMPLE_RATE
MIN_FILM = 40 * RATE
MAX_FILM = 180 * RATE
MATCH_BITS = 28
CACHE_VERSION = 1
FINE_RATE = 24
EDGE_FRAMES = 48


def _encode(values):
    return zlib.compress(json.dumps(values, separators=(',', ':')).encode())


def _decode(data):
    return tuple(json.loads(zlib.decompress(data)))


def _stat_key(path):
    source = Path(path).resolve()
    stat = source.stat()
    value = f'{CACHE_VERSION}\0{source}\0{stat.st_size}\0{stat.st_mtime_ns}'
    return sha256(os.fsencode(value)).hexdigest()


class SeasonCache:
    def __init__(self, path):
        if path is not None:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path) if path else ':memory:', timeout=5)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS fingerprints (
                source TEXT, start INTEGER, count INTEGER, data BLOB NOT NULL,
                touched INTEGER DEFAULT (unixepoch()), PRIMARY KEY (source,start,count)
            );
            CREATE TABLE IF NOT EXISTS themes (
                scope TEXT, kind TEXT, id TEXT, duration REAL, frames BLOB, sound BLOB,
                PRIMARY KEY (scope,kind,id)
            );
        ''')

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.db.close()

    def frames(self, ffmpeg, source, start, length, cancel):
        count = max(0, round(length * RATE))
        if not count or cancel.is_set():
            return ()
        key = _stat_key(source), round(start * RATE), count
        row = self.db.execute('SELECT data FROM fingerprints WHERE source=? AND start=? AND count=?', key).fetchone()
        if row is not None:
            with self.db:
                self.db.execute('UPDATE fingerprints SET touched=unixepoch() WHERE source=? AND start=? AND count=?', key)
            return _decode(row[0])
        values = tuple(sample_frames(ffmpeg, source, key[1] / RATE, count / RATE, cancel))
        if values and not cancel.is_set():
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO fingerprints(source,start,count,data) VALUES (?,?,?,?)',
                                (*key, _encode(values)))
                self.db.execute('''DELETE FROM fingerprints WHERE rowid IN (
                    SELECT rowid FROM fingerprints ORDER BY touched DESC,rowid DESC LIMIT -1 OFFSET 650
                )''')
        return values

    def themes(self, scope, kind):
        result = []
        for length, encoded, sound in self.db.execute('''SELECT duration,frames,sound FROM themes
                 WHERE scope=? AND kind=? ORDER BY rowid DESC LIMIT 8''', (scope, kind)):
            data = _decode(encoded)
            if data and isinstance(data[0], list):
                frames, front, tail = map(tuple, data)
            else:
                frames, front, tail = data, (), ()
            result.append(Theme(length, frames, _decode(sound), front, tail))
        return result

    def remember(self, scope, kind, theme):
        image = _encode((theme.frames, theme.front, theme.tail))
        key = sha256(image).hexdigest()
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO themes VALUES (?,?,?,?,?,?)',
                            (scope, kind, key, theme.duration, image, _encode(theme.sound)))
            self.db.execute('''DELETE FROM themes WHERE scope=? AND kind=? AND rowid NOT IN (
                SELECT rowid FROM themes WHERE scope=? AND kind=? ORDER BY rowid DESC LIMIT 8
            )''', (scope, kind, scope, kind))


@dataclass(frozen=True)
class Theme:
    duration: float
    frames: tuple
    sound: tuple = ()
    front: tuple = ()
    tail: tuple = ()


@dataclass(frozen=True)
class Match:
    start: float
    end: float
    score: float


def read_sound(ffmpeg, source, start, duration, cancel):
    if cancel.is_set():
        return ()
    args = [ffmpeg, '-hide_banner', '-nostdin', '-v', 'error', '-ss', f'{start:.6f}', '-t', f'{duration:.6f}',
            '-i', str(source), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '3600', '-f', 's16le', '-']
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        process = subprocess.run(args, capture_output=True, timeout=25, creationflags=flags)
    except subprocess.TimeoutExpired:
        return ()
    if process.returncode or cancel.is_set():
        return ()
    pcm = array('h', process.stdout)
    width = 3600 // RATE
    # Compare loudness, high-frequency energy and zero crossings in eight short slices.
    result = []
    for i in range(0, len(pcm) - width + 1, width):
        blocks = []
        for offset in range(i, i + width, width // 8):
            samples = pcm[offset:offset + width // 8]
            blocks.append((sum(abs(x) for x in samples), sum(abs(a - b) for a, b in zip(samples, samples[1:])),
                           sum((a < 0) != (b < 0) for a, b in zip(samples, samples[1:]))))
        signature = 0
        for left, right in zip(blocks, blocks[1:]):
            for a, b in zip(left, right):
                signature = (signature << 1) | (a > b)
        result.append(signature if sum(block[0] for block in blocks) > width * 20 else None)
    return tuple(result)


def sound_agreement(reference, current):
    if not reference or not current:
        return 0.0
    best = 0.0
    for shift in range(-2, 3):
        comparisons = [(frame ^ current[i + shift]).bit_count() for i, frame in enumerate(reference)
                       if frame is not None and 0 <= i + shift < len(current) and current[i + shift] is not None]
        if len(comparisons) >= RATE * 12:
            best = max(best, sum(distance <= 5 for distance in comparisons) / len(comparisons))
    return best


def theme_from(ffmpeg, source, window, start, end, use_audio, cancel):
    edges_at, frames = window
    first = max(0, round((start - edges_at) * RATE))
    last = round((end - edges_at) * RATE)
    excerpt = tuple(frames[first:last])
    if len(set(excerpt) - {None}) < 30:
        return None
    sound = read_sound(ffmpeg, source, edges_at + first / RATE, len(excerpt) / RATE, cancel) if use_audio else ()
    edge = EDGE_FRAMES / FINE_RATE
    front = sample_frames(ffmpeg, source, start, edge, cancel, fps=FINE_RATE)
    tail = sample_frames(ffmpeg, source, end - edge, edge, cancel, fps=FINE_RATE)
    return Theme(end - start, excerpt, sound, tuple(front), tuple(tail))


def _hits(query, frames, offset):
    return sum(frames[offset + i] is not None and (frames[offset + i] ^ code).bit_count() <= MATCH_BITS
               for i, code in query if 0 <= offset + i < len(frames))


def match_theme(theme, window):
    at, frames = window
    trim = min(6 * RATE, len(theme.frames) // 10)
    query = [(i, code) for i, code in enumerate(theme.frames)
             if trim <= i < len(theme.frames) - trim and code is not None]
    if len(query) < RATE * 18:
        return None
    offsets = range(-1, len(frames) - len(theme.frames) + 2)
    scores = [(_hits(query, frames, i), i) for i in offsets]
    if not scores:
        return None
    hits, offset = max(scores)
    runner_up = max((score for score, i in scores if abs(i - offset) > RATE), default=0)
    if hits < len(query) * .38 or hits - runner_up < len(query) * .11:
        return None
    edge_size = max(RATE * 6, len(query) // 5)
    edges = []
    for part in (query[:edge_size], query[-edge_size:]):
        options = range(offset - RATE, offset + RATE + 1)
        near = max(options, key=lambda i: (_hits(part, frames, i), -abs(i - offset)))
        if _hits(part, frames, near) < len(part) * .26:
            return None
        edges.append(near)
    start = max(0, at + edges[0] / RATE)
    end = at + edges[1] / RATE + theme.duration
    return Match(start, end, hits / len(query))


def reference_edges(ffmpeg, source, match, theme, cancel):
    if not theme.front or not theme.tail or match.score < .55:
        return None
    edge = EDGE_FRAMES / FINE_RATE
    output = []
    for anchor, time in ((theme.front, match.start), (theme.tail, match.end - edge)):
        start = max(0, time - .85)
        frames = sample_frames(ffmpeg, source, start, edge + .85 + min(time, .85), cancel, fps=FINE_RATE)
        query = [(i, code) for i, code in enumerate(anchor) if code is not None]
        options = [(_hits(query, frames, offset), offset) for offset in range(max(0, len(frames) - len(anchor) + 1))]
        if len(query) < 18 or not options:
            return None
        score, offset = max(options, key=lambda row: (row[0], -abs(start + row[1] / FINE_RATE - time)))
        if score < len(query) * .74:
            return None
        output.append(start + offset / FINE_RATE)
    return Match(output[0], output[1] + edge, match.score)


def shared_edges(ffmpeg, sources, matches, cancel):
    if min(match.score for match in matches) < .75:
        return None
    result = [[], []]
    for is_end in (False, True):
        times = [span.end if is_end else span.start for span in matches]
        starts = [max(0, time - 1.4) for time in times]
        frames = [sample_frames(ffmpeg, source, start, 3.15, cancel, fps=FINE_RATE)
                  for source, start in zip(sources, starts)]
        left, right = frames
        expected = round((times[0] - starts[0]) * FINE_RATE)
        shift = round((times[1] - starts[1]) * FINE_RATE) - expected

        def similar(i, offset, left=left, right=right):
            return (0 <= i < len(left) and 0 <= i + offset < len(right) and
                    left[i] is not None and right[i + offset] is not None and
                    (left[i] ^ right[i + offset]).bit_count() <= MATCH_BITS)

        check = range(expected - 26, expected - 8) if is_end else range(expected + 8, expected + 26)
        alignment = max(range(shift - 9, shift + 10),
                        key=lambda offset: (sum(similar(i, offset) for i in check), -abs(offset - shift)))
        if sum(similar(i, alignment) for i in check) < 14:
            return None
        edges = []
        for i in range(max(0, expected - 13), expected + 14):
            before = sum(similar(j, alignment) for j in range(i - 6, i))
            after = sum(similar(j, alignment) for j in range(i, i + 6))
            boundary = (before >= 5 and after <= 1) if is_end else (after >= 5 and before <= 1)
            if boundary:
                immediate_change = (similar(i - 1, alignment) != similar(i, alignment))
                edges.append((immediate_change, i))
        if not edges:
            return None
        _, point = max(edges, key=lambda pair: (pair[0], -abs(pair[1] - expected)))
        result[0].append(starts[0] + point / FINE_RATE)
        result[1].append(starts[1] + (point + alignment) / FINE_RATE)
    return tuple(Match(a, b, match.score) for (a, b), match in zip(result, matches))


def common_themes(first, second):
    """Find a sustained, distinct run when a season has no catalog or saved reference."""
    at, left = first
    other_at, right = second
    runs = []
    for offset in range(MIN_FILM - len(left), len(right) - MIN_FILM + 1):
        hits = []
        first_index = max(0, -offset)
        limit = min(len(left), len(right) - offset)
        for i in range(first_index, limit + 1):
            if i == limit or (hits and i - hits[-1] > RATE * 4):
                if hits:
                    length = hits[-1] - hits[0] + 1
                    if MIN_FILM <= length <= MAX_FILM and len(hits) >= length * .48:
                        distinct = len({left[j] for j in hits})
                        if distinct >= 30:
                            runs.append((len(hits), hits[0], hits[-1], offset))
                hits = []
            if i < limit and left[i] is not None and right[i + offset] is not None:
                if (left[i] ^ right[i + offset]).bit_count() <= MATCH_BITS:
                    hits.append(i)
    if runs:
        count, start, end, offset = max(runs)
        if any(hits >= count * .84 and (a > end or b < start) for hits, a, b, _ in runs):
            return ()
        score = count / (end - start + 1)
        return (Match(at + start / RATE, at + (end + 1) / RATE, score),
                Match(other_at + (start + offset) / RATE, other_at + (end + offset + 1) / RATE, score))
    return ()
