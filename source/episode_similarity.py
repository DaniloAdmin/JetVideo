from __future__ import annotations

import os
import subprocess
import tempfile


SAMPLE_RATE = 3
SIDE = 9
SAMPLE_BYTES = SIDE * SIDE


def _signature(pixels):
    if max(pixels) - min(pixels) < 32:
        return None
    result = 0
    for row in range(SIDE - 1):
        for col in range(SIDE - 1):
            i = row * SIDE + col
            result = (result << 2) | ((pixels[i] > pixels[i + 1]) << 1) | (pixels[i] > pixels[i + SIDE])
    return result


def sample_frames(ffmpeg, source, start, length, cancel, *, fps=SAMPLE_RATE):
    if length <= 0 or cancel.is_set():
        return []
    args = [ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-threads', '2', '-filter_threads', '1',
            '-ss', f'{start:.6f}', '-t', f'{length:.6f}', '-i', str(source), '-map', '0:V:0', '-an', '-sn',
            '-vf', f'fps={fps}:start_time=0,scale={SIDE}:{SIDE}:flags=area,format=gray',
            '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1']
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=errors, creationflags=flags,
    ) as process:
        result = []
        while not cancel.is_set():
            pixels = process.stdout.read(SAMPLE_BYTES)
            if len(pixels) != SAMPLE_BYTES:
                break
            result.append(_signature(pixels))
        if cancel.is_set():
            process.terminate()
            return []
        return result if not process.wait() else []


def repeated_intro_start(ffmpeg, source, candidate, previous, reference, cancel):
    inset, search = 8, 20
    reference_length = reference.end - reference.start - 2 * inset
    if reference_length < 12:
        return None
    signatures = sample_frames(ffmpeg, previous, reference.start + inset, reference_length, cancel)
    scan_start = max(0, candidate.start + inset - search)
    current = sample_frames(ffmpeg, source, scan_start, candidate.start + inset + search + reference_length - scan_start, cancel)
    usable = [(i, signature) for i, signature in enumerate(signatures) if signature is not None]
    if len(usable) < SAMPLE_RATE * 10:
        return None
    scores = []
    for offset in range(len(current) - len(signatures) + 1):
        score = sum(current[i + offset] is not None and (current[i + offset] ^ signature).bit_count() <= 28
                    for i, signature in usable)
        scores.append((score, offset))
    if not scores:
        return None
    best_score, best = max(scores)
    seconds = scan_start + best / SAMPLE_RATE - inset
    competing = max((score for score, offset in scores if abs(offset - best) > SAMPLE_RATE), default=0)
    if best_score < len(usable) * .43 or best_score - competing < len(usable) * .12:
        return None
    return max(0, seconds)


def repeated_prefix_end(ffmpeg, source, previous, previous_duration, before, cancel):
    if before < 10:
        return None
    current = sample_frames(ffmpeg, source, 0, min(before, 240), cancel)
    # A recap usually draws from the last act. Read the rest only if the last act gives weak evidence.
    first_window = min(360, previous_duration)
    references = sample_frames(ffmpeg, previous, previous_duration - first_window, first_window, cancel)
    end = _prefix_match(current, references, before)
    if end is None and previous_duration > first_window and not cancel.is_set():
        references += sample_frames(ffmpeg, previous, 0, previous_duration - first_window, cancel)
        end = _prefix_match(current, references, before)
    return end


def _prefix_match(current, references, before):
    index = references if isinstance(references, FrameIndex) else FrameIndex(references)
    matches = [(i / SAMPLE_RATE, signature) for i, signature in enumerate(current)
               if signature is not None and index.matches(signature)]
    if not matches:
        return None
    sustained = [matches[0]]
    for match in matches[1:]:
        if match[0] - sustained[-1][0] > 9:
            break
        sustained.append(match)
    first, last = sustained[0][0], sustained[-1][0]
    diverse = set(signature for _, signature in sustained)
    early_match = first <= 17 and last - first >= 8
    match_at_opening = before <= 90 and before - last <= 3 and last - first >= 6
    if not (early_match or match_at_opening) or len(sustained) < SAMPLE_RATE * 5 or len(diverse) < 10:
        return None
    if before - last <= 6:
        return before
    return min(before, last + 1 / SAMPLE_RATE)


class FrameIndex:
    # At most ten changed bits guarantees one unchanged band among eleven.
    def __init__(self, frames=()):
        self.exact = set()
        self.bands = [{} for _ in range(11)]
        self.add(frames)

    def add(self, frames):
        distinct = set(frames) - self.exact - {None}
        self.exact.update(distinct)
        for frame in distinct:
            for i, buckets in enumerate(self.bands):
                buckets.setdefault((frame >> (12 * i)) & 4095, []).append(frame)

    def matches(self, signature):
        if signature in self.exact:
            return True
        for i, buckets in enumerate(self.bands):
            for other in buckets.get((signature >> (12 * i)) & 4095, ()):
                if (signature ^ other).bit_count() <= 10:
                    return True
        return False
