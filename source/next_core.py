"""JetVideo Next. Only the dedicated Next workspace is writable by this adapter."""
import json, os, sys, threading, subprocess, shutil, re, uuid, hashlib, tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from collections import deque
from string import Formatter
from queue import Queue
import background
import r2_cleanup
import covers
import bot, portfolio, insights, video_splitter, credential_store
from profiles import ProfileStore, _save
from media_files import (NUMBERED, SERIES_CODE, SERIES_FILE, commit_new_file, stable_file,
                         validate_folders, video_number)
from process_lock import exclusive_workspace
from publication_review import ReviewQueue, ApprovalRequest
from video_ad_inserter_core import VideoAdInserter

BASE = Path(sys.executable).parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
RES = Path(__file__).resolve().parent
TOOLS = BASE/'tools'
FF, PROBE = (str(TOOLS/(v+'.exe')) for v in ('ffmpeg','ffprobe'))
KEYS = ['BUFFER_API_KEY','R2_ENDPOINT','R2_ACCESS_KEY_ID','R2_SECRET_ACCESS_KEY','R2_BUCKET_NAME','R2_PUBLIC_BASE_URL']
CONFIG = ['cover','thumbnail_offset_ms','target_tiktok_channel','buffer_organization_name','timezone','max_queue_posts','watch_interval_minutes','daily_windows','episode_ranges','caption_templates','hashtag_sets']
MEDIA = bot.VIDEO_EXTS | {'.mkv','.avi','.m4v'}
def run(args,timeout=15):
    return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout,check=True).stdout

class Cut:
    make_one = VideoAdInserter.make_one
    _monitor_cancel = VideoAdInserter._monitor_cancel
    def __init__(self,core):
        self.core=core
        self.cancel_event=threading.Event()
        self.events=self
        self.total=100
        self.files=[]
        self.result=None
    def put(self,event):
        kind,val=event[:2]
        if kind=='progress_max': self.total=max(1,val)
        if kind=='progress': self.core.progress=round(100*val/self.total)
        if kind=='rendered': self.files.append(Path(val))
        if kind=='log': self.core.log(val)
        if kind=='status': self.core.status=val
        if kind in ('done','cancelled','fatal'): self.result=event

class Core:
    def __init__(self,home):
        self.home=home
        self.root=home/'data'
        self.out=home/'Экспорт'
        self.cache=home/'preview'
        for d in [self.root,self.cache,self.out]: d.mkdir(parents=True,exist_ok=True)
        if not (self.root/'config.json').exists():
            shutil.copyfile(RES/'starter_config.json',self.root/'config.json')
        if not (self.root/'state.json').exists(): _save(self.root/'state.json',{'items':{}})
        self.store=ProfileStore(self.root)
        self.review=ReviewQueue(self.root)
        if not (home/'next.json').exists():
            self.review.set_enabled(True)
            _save(home/'next.json',{'version':1})
        self.lock=threading.RLock()
        self.jobs=threading.Lock()
        self.lines=deque(maxlen=350)
        self.paths={}
        self.chosen=set()
        self.library={}
        self.stop=threading.Event()
        self.recovery=background.WatchRecovery(home,self.store)
        self.watch_queue=None
        self.watching=[]
        self.status=''
        self.progress=0
        self.cut=None
        from next_features import Features
        self.features=Features(self,FF,PROBE,TOOLS)
        from montage import Montage
        self.montage=Montage(self,FF,PROBE)
        from auto_edit import AutoEdit
        self.auto_edit=AutoEdit(self,FF,PROBE)
        self.report={}
        self.cleanup_stop = threading.Event()
        self.cleanup_thread = None
        self.thumb_lock=threading.Semaphore(2)
        bot.set_log_callback(self.log)
        self.log('JetVideo Next запущен')
    def log(self,s):
        s=bot.redact(str(s)).strip()
        if not s.startswith('['): s=datetime.now().strftime('[%H:%M:%S] ')+s
        self.lines.append(s)
    def register(self,p):
        s=p.stat()
        key=hashlib.sha256(f'{p}:{s.st_size}:{s.st_mtime_ns}'.encode()).hexdigest()
        self.paths[key]=p
        return dict(id=key,name=p.name,size=s.st_size)
    def thumb(self,key):
        dst=self.cache/(key+'.jpg')
        with self.thumb_lock:
            if not dst.exists():
                img=run([FF,'-nostdin','-v','error','-threads','2','-i',str(self.paths[key]),'-frames:v','1','-vf','scale=256:144:force_original_aspect_ratio=decrease','-f','image2pipe','-vcodec','mjpeg','-'])
                if not img: raise ValueError()
                tmp=dst.with_suffix('.'+uuid.uuid4().hex)
                tmp.write_bytes(img)
                tmp.replace(dst)
        return dst
    def info(self,key):
        p=self.paths[key]
        raw=json.loads(run([PROBE,'-v','error','-show_entries','format=duration:stream=codec_type,codec_name,width,height','-of','json',str(p)]))
        v=next((s for s in raw['streams'] if s['codec_type']=='video'),None)
        if not v: raise ValueError('Нет видеодорожки')
        return dict(duration=float(raw['format'].get('duration',0)),**v)
    def folders(self,p):
        return validate_folders(p.root,bot.load_json(p.root/'config.json',{}))

    def start_cleanup(self):
        if self.cleanup_thread is not None:
            return

        def worker():
            while not self.cleanup_stop.is_set():
                if (self.root/'.env').is_file():
                    try:
                        r2_cleanup.run_automatic(self.root, self.r2_client())
                    except Exception as exc:
                        self.log('R2 · проверка недоступна · ' + type(exc).__name__)
                if self.cleanup_stop.wait(1800):
                    break

        self.cleanup_thread = threading.Thread(target=worker, daemon=True, name='R2 cleanup')
        self.cleanup_thread.start()

    def r2_client(self):
        path = self.root/'.env'
        values = credential_store.load_env(path) if path.exists() else {}
        if not all(values.get(k) for k in KEYS[1:]):
            raise ValueError('Сначала сохрани настройки R2')
        return bot.R2Client(*(values[k] for k in KEYS[1:]))

    def snapshot(self):
        with self.lock:
            profiles=[]
            archived=[]
            history=[]
            ready=[]
            selected=self.store.selected()
            for p in self.store.list():
                if not p.active:
                    archived.append(dict(id=p.id,name=p.name))
                    continue
                cfg=bot.load_json(p.root/'config.json',{})
                folder=self.folders(p)[0]
                folder.mkdir(parents=True,exist_ok=True)
                videos=bot.list_videos(folder,include_originals=True)
                records=bot.load_json(p.root/'state.json',{}).get('items',{})
                scheduled=0
                for part,row in records.items():
                    state=row.get('status','')
                    scheduled+=int(state=='scheduled')
                    history.append(dict(pid=p.id,part=part,name=row.get('filename',''),state=state,
                        date=row.get('sent_at') or row.get('due_at') or '',caption=row.get('caption',''),post=row.get('buffer_post_id','')))
                profiles.append(dict(id=p.id,name=p.name,buffer=cfg.get('buffer_id','main'),channel=cfg.get('target_tiktok_channel',''),count=len(videos),scheduled=scheduled,limit=cfg.get('max_queue_posts',10)))
                if selected.id==p.id:
                    config={k:cfg.get(k) for k in CONFIG}
                    for n,path in videos:
                        if path.is_symlink(): continue
                        try: ready.append(dict(**self.register(path),part=video_number(path)))
                        except FileNotFoundError: pass
            reviews=[dict(id=r.id,pid=r.profile_id,name=r.filename,date=r.due_at.isoformat(),caption=r.caption,channel=r.channel) for r in self.review.list()]
            history.sort(key=lambda h:h['date'],reverse=True)
            keys=credential_store.load_env(self.root/'.env') if (self.root/'.env').exists() else {}
            buffers = credential_store.buffer_names(keys)
            for profile in profiles:
                profile['bufferName'] = buffers.get(profile['buffer'], 'Подключение недоступно')
            profiles.sort(key=lambda item: list(buffers).index(item['buffer']) if item['buffer'] in buffers else len(buffers))
            return dict(buffers=buffers,profiles=profiles,archived=archived,selected=selected.id,cfg=config,queue=ready,history=history,reviews=reviews,approval=self.review.enabled(),
                keys={k:bool(keys.get(k)) for k in KEYS},library=list(self.library.values()),watch=self.watching,report=self.report.get(selected.id),
                exports=[self.register(p) for n,p in bot.list_videos(self.out)],autoDraft=self.auto_edit.checkpoint.exists(),resume=(self.home/'cut.json').exists())
    def ingest(self,paths,target,pid):
        dest=self.folders(self.store.get(pid))[0]
        accepted=[]
        for p in paths:
            p=Path(p)
            if not p.is_file() or p.is_symlink() or p.suffix.lower() not in (MEDIA if target=='editor' else bot.VIDEO_EXTS):continue
            if target=='editor':
                f=self.register(p)
                self.library[f['id']]=f
            else:
                dest.mkdir(exist_ok=True)
                end=dest/p.name
                if end.exists(): self.log('Уже в очереди · '+p.name);continue
                stage=dest/(uuid.uuid4().hex+'.tmp')
                try:
                    shutil.copyfile(p,stage)
                    commit_new_file(stage,end)
                finally:stage.unlink(missing_ok=True)
            accepted.append(p.name)
        self.log(f'Добавлено видео · {len(accepted)}')
        return len(accepted)
    def assign_series(self, profile, ids, code):
        code = code.strip()
        if not re.fullmatch(SERIES_CODE, code):
            raise ValueError('Введи код выпуска латиницей, например JoJo-P1. Можно использовать цифры и дефис.')
        if not ids:
            raise ValueError('Выдели пронумерованные видео в очереди')
        ready, _, _ = self.folders(profile)
        with exclusive_workspace(self.root):
            pending = {item.filename.casefold() for item in self.review.list(profile.id)}
            existing = {n for n, _ in bot.list_videos(ready, include_originals=True)}
            moves = []
            numbers = set()
            for key in dict.fromkeys(ids):
                path = self.paths.get(key)
                if not path or path.parent != ready or not path.is_file() or path.is_symlink():
                    raise ValueError('Список видео изменился. Обнови очередь')
                if self.register(path)['id'] != key or path.suffix.lower() not in bot.VIDEO_EXTS:
                    raise ValueError('Файл изменился. Обнови очередь')
                match = NUMBERED.fullmatch(path.stem)
                if not match or not (0 < int(match[1]) < 10**9):
                    raise ValueError(f'Выбери файл с обычным номером части • {path.name}')
                number = int(match[1])
                if number in numbers:
                    raise ValueError(f'В выборе два видео с номером {number}')
                numbers.add(number)
                if path.name.casefold() in pending:
                    raise ValueError(f'Отклони черновик перед сменой выпуска • {path.name}')
                banner = '_with_ad' if path.stem.lower().endswith('_with_ad') else ''
                name = f'{code}__{match[1]}{banner}{path.suffix}'
                destination = ready / name
                if destination.exists() or bot.video_id(destination) in existing:
                    raise ValueError(f'В очереди уже есть часть {number} выпуска {code}')
                moves.append((path, destination))
            done = []
            try:
                for path, destination in moves:
                    with stable_file(path, 0):
                        revision = bot.file_revision(path)
                    if bot.file_revision(path) != revision:
                        raise OSError('Видео изменилось')
                    commit_new_file(path, destination)
                    if os.name != 'nt':
                        path.unlink()
                    done.append((path, destination))
            except OSError as exc:
                for path, destination in reversed(done):
                    if destination.exists() and not path.exists():
                        destination.rename(path)
                raise ValueError('Переименование не завершилось. Обнови очередь и проверь имена.') from exc
        self.log(f'Выпуск {code} · видео {len(done)}')
        return len(done)

    def settings(self,p,d):
        cfg=bot.load_json(p.root/'config.json',{})
        if 'daily_windows' in d:
            ZoneInfo(d['timezone'])
            windows=sorted(d['daily_windows'],key=lambda w:w['start'])
            end=''
            if not windows: raise ValueError('Добавь хотя бы одно окно')
            for w in windows:
                for field in ('start','end'):datetime.strptime(w[field],'%H:%M')
                if not end<=w['start']<w['end']:raise ValueError('Проверь порядок времени и пересечение окон')
                end=w['end']
            limit=int(d['max_queue_posts'])
            delay=int(d['watch_interval_minutes'])
            if not (1<=limit<=1000 and 1<=delay<=1440):raise ValueError('Проверь лимит и интервал')
            cfg.update(daily_windows=windows,timezone=d['timezone'],max_queue_posts=limit,watch_interval_minutes=delay)
        elif 'episode_ranges' in d:
            ranges=sorted(d['episode_ranges'],key=lambda r:r['from'])
            end=0
            for r in ranges:
                if not end<r['from']<=r['to'] or min(r['season'],r['episode'])<1:raise ValueError('Проверь диапазоны частей')
                end=r['to']
            cfg.update(episode_ranges=ranges)
        else:
            ts=d['caption_templates']
            if not ts:raise ValueError('Введи шаблон')
            for t in ts:
                for _,name,fmt,conv in Formatter().parse(t):
                    if name is not None and (name not in ('season','episode','part','filename','hashtags') or fmt or conv):raise ValueError('Неизвестная переменная · '+name)
            cfg.update(caption_templates=ts,hashtag_sets=d['hashtag_sets'] or [[]])
        _save(p.root/'config.json',cfg)
    def task(self,cmd,d):
        pid=d['pid']
        p=self.store.get(pid)
        if cmd=='coverPreview':
            cfg = bot.load_json(p.root/'config.json',{})
            opts = covers.settings(d['cover'])
            video = self.paths[d['video']] if d.get('video') else None
            return covers.preview(p.root, cfg, opts, d.get('number'), video)
        if cmd=='flowSave':
            return self.auto_edit.save(d['state'])
        if cmd=='flowLoad':
            return self.auto_edit.load()
        if cmd=='flowFolder':
            target=Path(d['target']).resolve()
            if not target.is_dir() or (target not in self.chosen and target != self.auto_edit.completed_folder()):
                raise ValueError('Папка с частями недоступна')
            os.startfile(str(target))
            return
        if cmd=='preferences':return dict(**background.preferences(self.home),startup=background.startup_enabled())
        if cmd=='stop': self.stop.set();return
        if cmd=='cancel':
            if self.cut:self.cut.cancel_event.set()
            return
        if cmd=='clear':self.lines.clear();return
        if cmd=='folder':
            os.startfile(str(self.out if d.get('output') else self.folders(p)[0]))
            return
        if cmd=='select':
            with self.lock:self.store.select(pid)
            return
        if cmd=='forget':
            self.library.pop(d['id'],None)
            return
        if cmd=='approval':
            self.review.set_enabled(bool(d['value']))
            return
        if cmd.startswith('mx'):return self.montage.simple(cmd,d)
        if cmd in ('guide','draft','spell','tools'):return self.features.simple(cmd,d)
        if cmd=='watch':
            ids=d.get('restore') or ([q.id for q in self.store.list(active_only=True)] if d.get('all') else [pid])
            with self.lock:
                if self.watching or self.jobs.locked():raise ValueError('Другая задача уже выполняется')
                if not (self.root/'.env').exists():raise ValueError('Сначала настрой Buffer и R2')
                for key in ids:
                    account=self.store.get(key)
                    if not bot.load_json(account.root/'config.json',{}).get('target_tiktok_channel'):
                        raise ValueError('Укажи канал · '+account.name)
                self.stop.clear()
                self.watching=ids
                self.watch_queue=Queue()
            try:
                group=portfolio.WatchGroup(ids,self.recovery.save,restore=self.recovery.restore if d.get('restore') else None)
                try:
                    used = self.r2_client().check_space()
                    self.log(f'R2 · занято {used / 1e9:.3f} из 10 ГБ')
                except (ValueError, bot.StorageError) as exc:
                    self.log('⚠ ' + str(exc))
                portfolio.watch_profiles(self.root,ids,self.stop,review_requests=self.watch_queue,group=group)
            finally:
                with self.lock:
                    self.watching=[]
                    while not self.watch_queue.empty():portfolio.cancel_watch_request(self.watch_queue.get_nowait())
                    self.watch_queue=None
            return
        with self.lock:
            if self.watching and cmd not in ('r2Usage','r2Preview','r2Clean','review','approve','remove','split','speech','srt','burn','trim','analyze','transfer','renderMontage','flowReview'):
                raise ValueError('Останови WATCH перед изменением параметров или ручной отправкой')
            if not self.jobs.acquire(False):raise ValueError('Дождись завершения текущей задачи')
            requests=self.watch_queue
        def send_request(factory):
            with self.lock:
                if self.watch_queue is not requests or self.stop.is_set():raise ValueError('WATCH остановлен. Повтори действие')
                response=Queue()
                requests.put(factory(response.put))
            error=response.get()
            if error:raise ValueError(error)
        try:
            if cmd in ('check','plan','fill','sync','stats','approve'):
                if not (self.root/'.env').exists():raise ValueError('Сначала настрой Buffer и R2 в «Подключениях»')
                if not bot.load_json(p.root/'config.json',{}).get('target_tiktok_channel'):raise ValueError('Укажи канал TikTok в «Аккаунтах»')
            self.status='Выполняется…'
            self.progress=0
            if cmd in ('check','plan','fill','sync'):
                error=portfolio.run_profiles(self.root,[pid],cmd,require_review=self.review.enabled())[pid]
                if error: raise ValueError(error)
            elif cmd=='configure':
                if d['startup']!=background.startup_enabled():background.set_startup(d['startup'])
                background.configure(self.home,d['tray'],d['resume'])
            elif cmd=='archive':
                self.store.set_active(d['id'],not d['archive'])
            elif cmd=='profileFolders':
                return [str(path) for path in self.folders(p)]
            elif cmd=='removeProfile':
                if self.store.get(d['id']).active:raise ValueError('Сначала отправь аккаунт в архив')
                if self.review.list(d['id']):raise ValueError('В профиле остались неодобренные записи')
                return str(self.store.remove(d['id']))
            elif cmd=='saveFolders':
                cfg=bot.load_json(p.root/'config.json',{})
                for name,value,old in zip(('videos_folder','scheduled_folder','posted_folder'),d['paths'],self.folders(p),strict=True):
                    path=Path(value).resolve()
                    if path!=old and (path not in self.chosen or not path.is_dir()):raise ValueError('Выбери папку в диалоге')
                    if path!=old and (path in self.home.resolve().parents or path in self.out.resolve().parents or path==self.out.resolve() or self.out.resolve() in path.parents or path==Path(path.anchor)):raise ValueError('Выбери отдельную папку для видео')
                    if path!=old:cfg[name]=str(path)
                self.store.save_folders(pid,cfg)
            elif cmd in ('scheduledPreview','clearScheduled'):
                ids=[q.id for q in self.store.list(active_only=True)] if d.get('all') else [pid]
                if sorted(ids)!=sorted(d['ids']):raise ValueError('Список аккаунтов изменился')
                folders=portfolio.scheduled_folders(self.store,ids)
                locations={key:str(path) for key,path in folders.items()}
                if cmd=='scheduledPreview':return locations
                if locations!=d.get('locations'):raise ValueError('Папки изменились. Повтори очистку')
                return portfolio.clear_scheduled_files(self.root,folders)
            elif cmd=='restoreParts':
                parts = []
                for value in d['parts']:
                    token = str(value)
                    series = SERIES_FILE.fullmatch(token)
                    if series:
                        parts.append(bot.series_part_id(series[1], int(series[2])))
                    elif re.fullmatch(r'[0-9]{1,39}', token):
                        parts.append(int(token))
                    else:
                        raise ValueError('Укажи номер или код с номером, например JoJo-P1__1')
                return portfolio.restore_profile_parts(self.root,pid,parts)
            elif cmd=='stats':
                report=insights.fetch_insights(self.root,[pid])
                if report['errors']:raise ValueError(report['errors'][pid])
                self.report[pid]=report['profiles'][pid]['rows']
            elif cmd in ('review','approve'):
                fn=portfolio.approve_pending if cmd=='approve' else None
                due=datetime.fromisoformat(d['date'])
                if due.tzinfo is None:
                    zone=ZoneInfo(bot.load_json(p.root/'config.json',{})['timezone'])
                    due=due.replace(tzinfo=zone)
                    if due.astimezone(timezone.utc).astimezone(zone)!=due: raise ValueError('Это время пропущено при переводе часов')
                    if due.replace(fold=1).utcoffset()!=due.utcoffset():raise ValueError('При переводе часов это время встречается дважды. Выбери другой час.')
                if due<=datetime.now(timezone.utc):raise ValueError('Выбери будущее время')
                args=(pid,d['id'],d['caption'],due)
                if fn and requests is not None:send_request(lambda done:ApprovalRequest(*args,done))
                elif fn:fn(self.root,*args)
                else:self.review.save(*args)
            elif cmd=='assignSeries':
                return self.assign_series(p,d['ids'],d['code'])
            elif cmd=='remove':
                for key in d['ids']:
                    path=self.paths[key]
                    if path.parent!=self.folders(p)[0] or key!=self.register(path)['id']:raise ValueError('Обнови очередь')
                    target=portfolio.ReadyRemoval(pid,path.name,path.parent,portfolio.ready_file_identity(path))
                    if requests is not None:send_request(lambda done:portfolio.RemovalRequest(target,done))
                    else:portfolio.remove_ready_video(self.root,target)
            elif cmd in ('r2Preview', 'r2Clean'):
                preview = cmd == 'r2Preview'
                selection = None if preview else set(d['ids'])
                result = r2_cleanup.clean(self.root, self.r2_client(), preview=preview, selection=selection)
                if not preview:
                    self.log(r2_cleanup.summary(result))
                return result
            elif cmd=='r2Usage':
                client = self.r2_client()
                return dict(used=client.usage(), limit=client.limit)
            elif cmd in ('bufferSave', 'bufferRemove'):
                path = self.root/'.env'
                values = credential_store.load_env(path) if path.exists() else {}
                names = credential_store.buffer_names(values)
                ident = d.get('id')
                if ident and ident not in names:
                    raise ValueError('Подключение не найдено')
                if cmd == 'bufferRemove':
                    if not ident or ident == 'main':
                        raise ValueError('Выбери дополнительное подключение')
                    if any(bot.load_json(q.root/'config.json', {}).get('buffer_id') == ident for q in self.store.list()):
                        raise ValueError('Buffer используется в активном или архивном профиле')
                    del values['JV_BUFFER_NAME_' + ident]
                    values.pop('JV_BUFFER_KEY_' + ident, None)
                else:
                    name = d['name'].strip()
                    token = d['token'].strip()
                    if not name or len(name)>60 or any(n.casefold()==name.casefold() for k,n in names.items() if k!=ident):
                        raise ValueError('Введи уникальное название до 60 символов')
                    if not token and not ident:
                        raise ValueError('Введи API-ключ Buffer')
                    if token and any(credential_store.buffer_key(values,k)==token for k in names if k!=ident):
                        raise ValueError('Такой ключ уже добавлен')
                    ident = ident or uuid.uuid4().hex
                    values['JV_BUFFER_NAME_' + ident] = name
                    if token:
                        values['BUFFER_API_KEY' if ident=='main' else 'JV_BUFFER_KEY_'+ident] = token
                credential_store.write_env(path, values)
            elif cmd in ('new','profile'):
                path = self.root/'.env'
                names = credential_store.buffer_names(credential_store.load_env(path) if path.exists() else {})
                cfg = bot.load_json(p.root/'config.json',{})
                connection = d.get('buffer', cfg.get('buffer_id','main'))
                if connection not in names:
                    raise ValueError('Выбери доступный Buffer')
                if cmd=='new':
                    account = self.store.create(d['name'],channel_name=d['channel'],org_name=d['org'],buffer_id=connection)
                    self.store.select(account.id)
                    return
                if not d['name'].strip():raise ValueError('Введи название')
                if len(d['name'].strip())>70 or any(q.id!=pid and q.name.casefold()==d['name'].strip().casefold() for q in self.store.list()):raise ValueError('Проверь длину или уникальность названия')
                cfg=bot.load_json(p.root/'config.json',{})
                if connection != cfg.get('buffer_id','main') and self.review.list(pid):
                    raise ValueError('Сначала заверши одобрение роликов этого профиля')
                if connection != cfg.get('buffer_id','main') or d['channel']!=cfg.get('target_tiktok_channel','') or d['org']!=cfg.get('buffer_organization_name',''):
                    self.store.save_channel(pid,channel_name=d['channel'],org_name=d['org'],channel_id='',org_id='',buffer_id=connection)
                self.store.rename(pid,d['name'])
            elif cmd=='coverSave':
                opts = covers.settings(d['cover'])
                cfg = bot.load_json(p.root/'config.json',{})
                if opts['mode'] != 'frame':
                    covers.draw(p.root, cfg, opts, (540,960), d.get('number'))
                cfg.update(cover=opts, thumbnail_offset_ms=opts['offset'])
                _save(p.root/'config.json',cfg)
            elif cmd=='settings':self.settings(p,d)
            elif cmd=='keys':
                path=self.root/'.env'
                values=credential_store.load_env(path) if path.exists() else {}
                if d.get('BUFFER_API_KEY','').strip() and any(d['BUFFER_API_KEY'].strip()==credential_store.buffer_key(values,k) for k in credential_store.buffer_names(values) if k!='main'):
                    raise ValueError('Такой ключ уже добавлен')
                values.update({k:d[k].strip() for k in KEYS if d.get(k,'').strip()})
                if any(not values.get(k) for k in KEYS):raise ValueError('Заполни все поля')
                if path.exists() and d.get('R2_ENDPOINT','').strip() and d['R2_ENDPOINT'].strip()!=credential_store.load_env(path).get('R2_ENDPOINT') and not (d.get('R2_ACCESS_KEY_ID') and d.get('R2_SECRET_ACCESS_KEY')):raise ValueError('При смене адреса укажи ключи R2 заново')
                if not all(values[k].startswith('https://') for k in ('R2_ENDPOINT','R2_PUBLIC_BASE_URL')):raise ValueError('Для R2 нужны адреса HTTPS')
                credential_store.write_env(path,values)
            elif cmd=='transfer':
                return self.ingest([self.paths[k] for k in d['ids'] if self.paths[k].parent==self.out],'queue',pid)
            elif cmd=='flowReview':
                self.cut=Cut(self)
                self.progress=0
                return self.auto_edit.review(d['rows'],self.cut)
            elif cmd=='split':
                output=self.out
                if d.get('destination'):
                    output=Path(d['destination']).resolve()
                    if output not in self.chosen or not output.is_dir():
                        raise ValueError('Выбери папку для нарезки заново')
                self.cut=Cut(self)
                opts=dict(ffmpeg=FF,ffprobe=PROBE,videos=[str(self.paths[k]) for k in d['ids'] if k in self.library],
                    output=str(output),clip_duration=d['length'],start_part=d['start'],name_template=d['template'],
                    split_fast=d['fast'],keep_tail=True,x264_preset='veryfast',crf=18,split_banner_mode='none')
                if not opts['videos'] and not d.get('resume'):raise ValueError('Выбери видео')
                if not d.get("resume"):self.features.apply_banners(opts,d)
                video_splitter.run_split(self.cut,opts,self.home/'cut.json',resume=d.get('resume',False))
                result=self.cut.result
                if result[0]=='fatal':raise ValueError(result[1])
                if result[0]=='cancelled':raise ValueError('Нарезка остановлена')
                if result[2]:raise ValueError('Есть ошибки нарезки. Проверь журнал')
                return len(self.cut.files)
            else:
                owner=Cut(self)
                if cmd=='renderMontage':
                    self.cut=owner
                    self.progress=0
                    return self.montage.render(d['project'],owner)
                if cmd in ('trim','analyze','burn','speech','music'):self.cut=owner
                return self.features.run(cmd,d,owner)
        finally:
            self.cut=None
            self.status=''
            self.jobs.release()


