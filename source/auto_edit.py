"""Endpoints for the guided episode editor. Renders use original sources."""
import hashlib
import json
import uuid
from pathlib import Path
import episode_trim as trim


class AutoEdit:
    def __init__(self, core, ffmpeg, probe):
        self.core = core
        self.ffmpeg = ffmpeg
        self.probe = probe
        self.cache = core.cache / 'episodes'
        self.cache.mkdir(exist_ok=True)
        self.checkpoint = core.home / 'auto-edit.json'

    def add(self, paths, pid):
        from season_workflow import source_order
        files = []
        for name in paths:
            p = Path(name)
            if p.is_dir():
                files.extend(sorted(p.iterdir(), key=source_order))
            else:
                files.append(p)
        files = [p.resolve() for p in files if p.is_file() and not p.is_symlink()]
        self.core.ingest(files, 'editor', pid)
        lookup = {self.core.paths[key]:key for key in self.core.library}
        return list(dict.fromkeys(lookup[p] for p in files if p in lookup))

    def save(self, state):
        from profiles import _save
        keys = {row['id'] for row in state['rows']}
        for key in ('mounted', 'burned'):
            if state.get(key):
                keys.add(state[key]['id'])
        for layer in state['project']['layers'].values():
            if layer.get('id'):
                keys.add(layer['id'])
        sources = {k: str(self.core.paths[k]) for k in keys}
        _save(self.checkpoint, dict(state=state, sources=sources))

    def completed_folder(self):
        if not self.checkpoint.exists():
            return None
        state = json.loads(self.checkpoint.read_text('utf-8-sig'))['state']
        if state['step']==7 and state.get('destination'):
            return Path(state['destination']).resolve()

    def load(self):
        if not self.checkpoint.exists():
            return None
        data = json.loads(self.checkpoint.read_text('utf-8-sig'))
        state = data['state']
        if state['step'] == 7:
            return dict(state=state)
        media = {}
        for key, name in data['sources'].items():
            path = Path(name)
            if not path.is_file() or self.core.register(path)['id'] != key:
                if state['step'] <= 2 and not any(row['id']==key for row in state['rows']):
                    for role, layer in state['project']['layers'].items():
                        if layer.get('id')==key:
                            layer.pop('id')
                            state.pop(role, None)
                    continue
                raise ValueError('Исходник изменился или перемещён • ' + path.name)
            media[key] = self.core.montage.inspect(path)
        for row in state['rows']:
            row.update(media[row['id']])
            self.core.library[row['id']] = self.core.register(self.core.paths[row['id']])
            if row.get('review'):
                cached = self._target(row)
                if cached.is_file() and self.core.register(cached)['id'] == row['review']:
                    continue
                row.pop('review')
        for key in ('mounted', 'burned'):
            item = state.get(key)
            if item:
                self.core.library[item['id']] = item
        return dict(state=state, media=list(media.values()))

    def _target(self, row):
        values = [row['id'], row['spans'], 1]
        digest = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        return self.cache / (digest + '.mp4')

    def review(self, rows, owner):
        if not rows:
            raise ValueError('Выбери серии')
        result = []
        for i, row in enumerate(rows):
            if owner.cancel_event.is_set():
                raise InterruptedError('Проверка остановлена')
            path = self.core.features.source(row['id'])
            info = self.core.montage.inspect(path)
            if info['kind'] != 'video':
                raise ValueError('Нужен видеофайл')
            intervals = {k: trim.Interval(float(s['start']), float(s['end']))
                         for k, s in row['spans'].items()
                         if k in trim.INTERVAL_LABELS and s['checked']}
            media, duration = trim._read_media(self.probe, str(path))
            for key, span in intervals.items():
                if duration < span.end <= duration + .05:
                    intervals[key] = trim.Interval(span.start, duration)
            kept = trim.validate_removals(intervals, duration)
            output = self._target(row)
            if not output.exists():
                self.core.status = f'Готовлю просмотр · {i+1}/{len(rows)} · {path.name}'
                audio = [s for s in media['streams'] if s['codec_type'] == 'audio'][:1]
                args, length = trim._export_args(self.ffmpeg, str(path), duration, intervals, audio, 20)
                graph = args.index('-filter_complex') + 1
                args[graph] = args[graph].replace('format=yuv420p[v', 'scale=960:-2,format=yuv420p[v')
                tmp = output.with_name(uuid.uuid4().hex + '.mp4')
                try:
                    gpu = self.core.montage.encoder()
                    for hardware in ([True, False] if gpu else [False]):
                        cmd = args.copy()
                        if hardware:
                            cmd[0] = gpu
                            codec = cmd.index('-c:v')
                            cmd[codec:cmd.index('-crf')+2] = [
                                '-c:v','h264_nvenc','-preset','p2','-b:v','1600k','-fps_mode','vfr']
                        cmd += ['-v','error','-progress','pipe:1','-nostats','-g','48',
                                '-movflags','+faststart', str(tmp)]
                        try:
                            self.core.montage.process(owner, cmd, i*100/len(rows), 100/len(rows), length)
                            break
                        except RuntimeError:
                            if not hardware:
                                raise
                    _, actual = trim._read_media(self.probe, str(tmp))
                    if abs(length-actual) > .6:
                        raise ValueError('Проверь длительность после вырезки • ' + path.name)
                    tmp.replace(output)
                finally:
                    tmp.unlink(missing_ok=True)
            result.append(dict(id=row['id'], review=self.core.register(output)['id'],
                               kept=[dict(start=s.start, end=s.end) for s in kept]))
        return result

