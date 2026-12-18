from pathlib import Path
import json
import re

from subtitles import Cue


DRAFT_VERSION = 1
DRAFT_SETTINGS = (
    'font', 'size', 'width', 'outline', 'x', 'y', 'keyframes',
    'quality', 'speech_only', 'highlight', 'background', 'local_position',
)


def _read_cue(data):
    start, end, phrase = data['start'], data['end'], data['text']
    if type(start) is not int or type(end) is not int or not 0 <= start < end or not isinstance(phrase, str):
        raise ValueError
    word_starts = tuple(data['word_starts'])
    if any(type(value) is not int or not start <= value <= end for value in word_starts):
        raise ValueError
    position = data.get('position')
    if position is not None:
        position = tuple(position)
        if len(position) != 2 or any(type(value) not in (int, float) or not 0 <= value <= 100 for value in position):
            raise ValueError
    return Cue(start, end, phrase, word_starts, position)


def _read_pending_export(data):
    if not isinstance(data, dict):
        return None
    path, step, use_nvenc = data.get('path'), data.get('step'), data.get('use_nvenc')
    if (not isinstance(path, str) or not Path(path).is_absolute() or not Path(path).name
            or type(step) not in (int, float) or not 0 <= step < float('inf') or type(use_nvenc) is not bool):
        return None
    return {'path': path, 'step': step, 'use_nvenc': use_nvenc}


def load_draft(path):
    try:
        draft = json.loads(path.read_text(encoding='utf-8'))
        source = draft['source']
        if draft['version'] != DRAFT_VERSION or not isinstance(source['path'], str):
            return None
        draft['cues'] = [_read_cue(cue) for cue in draft['cues']]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not isinstance(draft.get('settings'), dict):
        draft['settings'] = {}
    if draft.get('detected') not in ('ru', 'uk', 'en'):
        draft['detected'] = None
    draft['pending_export'] = _read_pending_export(draft.get('pending_export'))
    recognition = draft.get('pending_recognition')
    if (not isinstance(recognition, dict) or recognition.get('language') not in ('auto', 'ru', 'uk')
            or recognition.get('device', 'cpu') not in ('auto', 'cpu', 'cuda')
            or not isinstance(recognition.get('quality'), str) or type(recognition.get('speech_only')) is not bool):
        draft['pending_recognition'] = None
    for key in ('color', 'accent'):
        if not isinstance(draft.get(key), str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', draft[key]):
            draft.pop(key, None)
    return draft
