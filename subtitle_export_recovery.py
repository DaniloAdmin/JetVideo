from __future__ import annotations

from hashlib import sha256
import json
import re

from i18n import tr
from process_lock import exclusive_workspace
from recovery_files import file_identity, publish_checkpoint_output


def _remove_work_files(workspace, stage, parts):
    for part, _ in parts:
        part.unlink(missing_ok=True)
    for file in stage.iterdir():
        if (file.name in {'blank.png', 'overlay.ffconcat', 'process.log', 'video.mp4', 'joined.mp4'}
                or re.fullmatch(r'f\d+-\d+\.png', file.name)):
            file.unlink(missing_ok=True)
    (workspace / 'join.ffconcat').unlink(missing_ok=True)
    stage.rmdir()


def export_in_sections(source, target, duration, section_length, settings, render, join, cancel, notify):
    identity = file_identity(source)
    contract = (1, identity, str(target), duration, section_length, settings)
    key = sha256(json.dumps(contract, ensure_ascii=False).encode('utf-8')).hexdigest()
    root = target.parent / '.jetvideo-export-recovery'
    workspace = root / key
    ends = list(range(section_length, duration, section_length))
    if ends and duration - ends[-1] < min(1000, section_length // 4):
        ends.pop()
    ends.append(duration)
    with exclusive_workspace(workspace):
        if target.exists():
            raise FileExistsError(target)
        stage = workspace / 'work'
        stage.mkdir(exist_ok=True)
        parts = []
        start = 0
        for index, end in enumerate(ends, 1):
            if cancel.is_set():
                return None
            part = workspace / f'part-{index:05d}.mp4'
            if not part.is_file() or part.stat().st_size == 0:
                part.unlink(missing_ok=True)
                notify(tr('Экспорт субтитров · отрезок {0}/{1}').format(index, len(ends)))
                encoded = render(stage, start, end)
                if not encoded:
                    return None
                if file_identity(source) != identity:
                    raise RuntimeError(tr('Исходное видео изменилось. Начни экспорт заново.'))
                publish_checkpoint_output(encoded, part)
                encoded.unlink(missing_ok=True)
            else:
                notify(tr('Восстановлен отрезок экспорта {0}/{1}').format(index, len(ends)))
            parts.append((part, end - start))
            start = end
        if cancel.is_set():
            return None
        notify(tr('Сборка готового MP4'))
        output = join(workspace, stage, parts)
        if not output:
            return None
        if file_identity(source) != identity:
            raise RuntimeError(tr('Исходное видео изменилось. Начни экспорт заново.'))
        publish_checkpoint_output(output, target)
        try:
            _remove_work_files(workspace, stage, parts)
        except OSError:
            pass
    try:
        (workspace / '.jojo.lock').unlink(missing_ok=True)
        workspace.rmdir()
        root.rmdir()
    except OSError:
        pass
    return target
