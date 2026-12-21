from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

from i18n import tr
from recovery_files import file_identity, publish_checkpoint_output, sync_file, write_checkpoint


class SplitCheckpointError(RuntimeError):
    pass


def _media_identity(path):
    st = Path(path).stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns]


def _matching_media(path, identity):
    try:
        return _media_identity(path) == identity
    except FileNotFoundError:
        return False


def _inputs(options):
    paths = options['videos'] + [entry['banner'] for entry in options.get('insertions', [])]
    return [file_identity(Path(path)) for path in paths]


class SplitRecovery:
    def __init__(self, path, data):
        self.path = Path(path)
        self.data = data
        self.options = data['options']
        self.output = Path(self.options['output'])
        self.scratch = self.output / ('.jetvideo-split-' + data['id'])

    @classmethod
    def load(cls, path):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if (data['version'] != 1 or not re.fullmatch(r'[a-f0-9]{32}', data['id'])
                    or not isinstance(data['options'], dict) or not isinstance(data['parts'], dict)
                    or not isinstance(data['fast_sources'], dict)):
                raise ValueError
            return cls(path, data)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SplitCheckpointError(tr('Не удалось прочитать незавершённую нарезку.')) from exc

    @classmethod
    def create(cls, path, options):
        options = dict(options)
        options['output'] = str(Path(options['output']).resolve())
        options['videos'] = [str(Path(path).resolve()) for path in options['videos']]
        options['insertions'] = [{**entry, 'banner': str(Path(entry['banner']).resolve())}
                                  for entry in options.get('insertions', [])]
        instance = cls(path, {'version': 1, 'id': uuid.uuid4().hex, 'options': options,
                              'inputs': _inputs(options), 'parts': {}, 'fast_sources': {}, 'pending': None})
        instance._save()
        return instance

    def _save(self):
        try:
            write_checkpoint(self.path, self.data)
        except OSError as exc:
            raise SplitCheckpointError(tr('Не удалось сохранить ход нарезки: {0}').format(exc)) from exc

    def prepare(self):
        try:
            if _inputs(self.options) != self.data['inputs']:
                raise OSError
        except OSError as exc:
            raise SplitCheckpointError(tr('Исходное видео или баннер изменились либо недоступны. Верни те же файлы, чтобы продолжить нарезку.')) from exc
        self.scratch.mkdir(exist_ok=True)
        if self.scratch.resolve().parent != self.output.resolve():
            raise SplitCheckpointError(tr('Папка восстановления нарезки недоступна.'))
        self._reconcile_pending()

    def _target(self, name):
        if not isinstance(name, str) or not re.fullmatch(r'[^/\\:]+\.mp4', name, re.IGNORECASE):
            raise SplitCheckpointError(tr('Не удалось прочитать незавершённую нарезку.'))
        return self.output / name

    def _reconcile_pending(self):
        record = self.data['pending']
        if record is None:
            return
        target = self._target(record['name'])
        staged = self.scratch / record['staged']
        if self.scratch not in staged.resolve().parents:
            raise SplitCheckpointError(tr('Не удалось прочитать незавершённую нарезку.'))
        identity = record['identity']
        if _matching_media(target, identity) or not staged.exists():
            self.data['parts'][record['part']] = {'name': target.name, 'identity': identity}
        elif _matching_media(staged, identity) and not target.exists():
            try:
                publish_checkpoint_output(staged, target)
            except FileExistsError:
                pass
            else:
                self.data['parts'][record['part']] = {'name': target.name, 'identity': identity}
        self.data['pending'] = None
        self._save()

    def has_part(self, key):
        return key in self.data['parts']

    def existing_part(self, key):
        record = self.data['parts'][key]
        target = self._target(record['name'])
        return target if _matching_media(target, record['identity']) else None

    def commit(self, key, staged, target):
        sync_file(staged)
        identity = _media_identity(staged)
        self.data['pending'] = {'part': key, 'staged': str(staged.relative_to(self.scratch)),
                                'name': target.name, 'identity': identity}
        self._save()
        try:
            publish_checkpoint_output(staged, target)
        except FileExistsError:
            self.data['pending'] = None
            self._save()
            raise
        except OSError as exc:
            raise SplitCheckpointError(tr('Не удалось сохранить ход нарезки: {0}').format(exc)) from exc
        self.data['parts'][key] = {'name': target.name, 'identity': identity}
        self.data['pending'] = None
        self._save()

    def fast_source_count(self, source):
        return self.data['fast_sources'].get(str(source))

    def finish_fast_source(self, source, count):
        self.data['fast_sources'][str(source)] = count
        self._save()

    def discard_scratch(self):
        if self.scratch.resolve() == self.output.resolve() / self.scratch.name:
            shutil.rmtree(self.scratch, ignore_errors=True)

    def finish(self):
        self.discard_scratch()
        self.path.unlink(missing_ok=True)
