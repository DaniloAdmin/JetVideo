"""Endpoints for the guided episode editor. Renders use original sources."""
from work_recovery import read_project, save_project
from recovery_files import sync_file
import hashlib
import json
import uuid
import re
from datetime import datetime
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

    def project_path(self, key):
        if not key or key=='legacy':
            return self.checkpoint
        if not re.fullmatch('[0-9a-f]{32}',key):
            raise ValueError('Неизвестный проект')
        return self.core.home/'auto-projects'/(key+'.json')

    def projects(self):
        files=[self.checkpoint,*(self.core.home/'auto-projects').glob('*.json')]
        rows=[]
        for path in files:
            if not path.is_file():
                continue
            key='legacy' if path==self.checkpoint else path.stem
            try:
                state=read_project(path,'state')[0]['state']
                name=state.get('animeTitle') or next((r['name'] for r in state['rows']),'Без серий')
                stamp=datetime.fromtimestamp(path.stat().st_mtime)
                rows.append(dict(key=key,name=name,count=len(state['rows']),step=state['step'],
                                 date=stamp.strftime('%d.%m %H:%M'),modified=stamp.timestamp()))
            except (ValueError,OSError,KeyError,TypeError):
                self.core.log('Не удалось прочитать проект '+path.name)
        return sorted(rows,key=lambda r:r['modified'],reverse=True)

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
        keys = {row['id'] for row in state['rows']}
        for key in ('mounted', 'burned'):
            if state.get(key):
                keys.add(state[key]['id'])
        for layer in state['project']['layers'].values():
            if layer.get('id'):
                keys.add(layer['id'])
        sources = {k: str(self.core.paths[k]) for k in keys}
        path=self.project_path(state.get('projectId'))
        sample=state.get('sample') or {}
        sample_path=str(self.core.paths.get(sample.get('id'),''))
        save_project(path,dict(state=state,sources=sources,samplePath=sample_path),'state')

    def relink(self,key,replacements=None):
        # Keep the original project intact. A replacement invalidates cut times.
        data=read_project(self.project_path(key),'state')[0]
        state=data['state']
        missing=[]
        files=[]
        for row in state['rows']:
            old=row['id']
            path=Path(data['sources'][old])
            if not path.is_file() or self.core.register(path)['id']!=old:
                missing.append(dict(id=old,name=path.name))
                if replacements is None:continue
                selected=replacements.get(old)
                if selected not in self.core.library:
                    raise ValueError('Выбери новое расположение · '+path.name)
                path=self.core.features.source(selected)
            item=self.core.register(path)
            files.append(dict(item,spans={},**{k:row[k] for k in
                ('episode','manualEpisode','season','episodeTitle') if k in row}))
        if replacements is None:return missing
        if not files or len({f['id'] for f in files})!=len(files):
            raise ValueError('Проверь список серий. Одинаковые файлы нельзя использовать дважды.')
        for k in ('sample','mounted','burned','destination','count'):
            state.pop(k,None)
        for role,layer in state['project']['layers'].items():
            if not layer.get('id'):continue
            asset=Path(data['sources'][layer['id']])
            if not asset.is_file() or self.core.register(asset)['id']!=layer['id']:
                layer.pop('id')
                layer.pop('ballOrder',None)
                state.pop(role,None)
        state.update(projectId=uuid.uuid4().hex,step=0,rows=files)
        self.save(state)
        return state['projectId']

    def recover_output(self, key):
        data=read_project(self.project_path(key),'state')[0]
        for role in ('burned','mounted'):
            item=data['state'].get(role)
            if not item:continue
            path=Path(data['sources'][item['id']])
            if (path.parent.resolve()==self.core.out.resolve() and path.is_file()
                    and not path.is_symlink() and self.core.register(path)['id']==item['id']):
                result=self.core.register(path)
                self.core.library[result['id']]=result
                return result
        raise ValueError('Готовое видео не найдено. Верни исходники на прежнее место.')

    def finish_split(self,key,saved,count):
        path=self.project_path(key)
        data,_=read_project(path,'state')
        state=data['state']
        if state['step']!=6 or Path(state['destination']).resolve()!=saved.output:
            return
        video=Path(data['sources'][state['burned']['id']]).resolve()
        if [str(video)]!=saved.options['videos']:return
        state.update(step=7,count=count)
        save_project(path,data,'state')

    def completed_folder(self, key=None):
        path=self.project_path(key)
        if not path.exists():
            return None
        state = json.loads(path.read_text('utf-8-sig'))['state']
        if state['step']==7 and state.get('destination'):
            return Path(state['destination']).resolve()

    def load(self,key=None):
        if not key:
            latest=next(iter(self.projects()),None)
            if not latest:return None
            key=latest['key']
        path=self.project_path(key)
        if not path.exists() and not path.with_suffix('.bak').exists():
            return None
        data,backup=read_project(path,'state')
        state = data['state']
        state['projectId']=key
        if state['step'] == 7:
            return dict(state=state,backup=backup)
        media = {}
        for key, name in data['sources'].items():
            path = Path(name)
            if not path.is_file() or self.core.register(path)['id'] != key:
                if state['step'] <= 2 and not any(row['id']==key for row in state['rows']):
                    for role, layer in state['project']['layers'].items():
                        if layer.get('id')==key:
                            layer.pop('id')
                            state.pop(role, None)
                    state.pop('sample',None)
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
        if state.get('sample'):
            sample=state['sample']
            p=Path(data.get('samplePath',''))
            if not (p.is_file() and p.parent.resolve()==self.core.out.resolve() and self.core.register(p)['id']==sample['id']):
                state.pop('sample',None)
        return dict(state=state, media=list(media.values()),backup=backup)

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
            if output.exists():
                try:
                    _,cached_length=trim._read_media(self.probe,str(output))
                    if abs(cached_length-sum(s.end-s.start for s in kept))>.6:raise ValueError
                except (ValueError,OSError,RuntimeError):
                    output.rename(output.with_name(uuid.uuid4().hex+'.interrupted'))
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
                    sync_file(tmp)
                    tmp.replace(output)
                finally:
                    tmp.unlink(missing_ok=True)
            result.append(dict(id=row['id'], review=self.core.register(output)['id'],
                               kept=[dict(start=s.start, end=s.end) for s in kept]))
        return result

