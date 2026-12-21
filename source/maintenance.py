"""Local storage maintenance and a deliberately allowlisted support report."""
import json
import os
import platform
import re
import uuid
import shutil
import stat
import threading
import time
from datetime import datetime
from pathlib import Path

from app_info import VERSION

EVENTS = frozenset(('split','renderMontage','flowReview','analyze','speech','srt','burn','trim',
                    'moments','watch','fill','sync','check','approve','queueStatus','pcTest',
                    'cacheArchive','cacheRestore','coverSave','transfer','clearScheduled','draft','restoreClip','forget','updateDownload','music'))
ERRORS = frozenset(('ValueError','RuntimeError','FileNotFoundError','PermissionError','OSError',
                    'TimeoutExpired','BotError','StorageError','ConnectionError','KeyError','Other','OK'))
LOCK = threading.Lock()


def record(core, cmd, exc=None):
    if cmd not in EVENTS:
        return
    status = type(exc).__name__ if exc else 'OK'
    if cmd=='draft' and exc is None:return
    try:
        path = core.home/'operations.jsonl'
        with LOCK:
            if path.exists() and path.stat().st_size >= 65536:
                path.replace(path.with_suffix('.previous'))
            with path.open('a',encoding='utf8') as out:
                out.write(json.dumps([int(time.time()),cmd,status if status in ERRORS else 'Other'])+'\n')
    except (OSError,AttributeError):
        pass


def recent(home):
    rows=[]
    for name in ('operations.previous','operations.jsonl'):
        try:
            with (home/name).open(encoding='utf8') as src:
                for line in src:
                    try:
                        stamp,task,status=json.loads(line)
                        if type(stamp)==int and task in EVENTS and status in ERRORS:
                            rows.append([stamp,task,status])
                    except (ValueError,TypeError):
                        continue
        except (OSError,UnicodeError):
            pass
    return rows[-50:]


def regular(path):
    s=path.lstat()
    if getattr(s,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISREG(s.st_mode)


ARCHIVE='preview-archive'
PATTERNS={'':r'([0-9a-f]{64})(?:\.jpg|-proxy\.mp4)','episodes':r'([0-9a-f]{64})\.mp4'}


def archive_folder(c,folder):
    if folder.resolve()!=c.home.resolve()/folder.relative_to(c.home):
        raise ValueError('Архив кэша недоступен. Проверь расположение папки.')
    return folder


def protected_files(c):
    active=c.paths.copy()
    keys=set(active)
    paths={p.resolve() for p in active.values()}
    for ext in ('.json','.bak'):
        projects=[c.auto_edit.checkpoint.with_suffix(ext),*(c.home/'auto-projects').glob('*'+ext)]
        projects.extend(c.montage.root/(name+ext) for name in ('project','preset'))
        for file in projects:
            if not file.exists():continue
            try:
                data=json.loads(file.read_text('utf-8-sig'))
                sources=data['paths'] if file.parent==c.montage.root else data['sources']
                keys.update(sources)
                paths.update(Path(name).resolve() for name in sources.values())
                for row in data.get('state',{}).get('rows',[]):
                    if not row.get('review') and 'spans' not in row:continue
                    paths.add(c.auto_edit._target(row).resolve())
            except (AttributeError,ValueError,TypeError,KeyError,OSError) as exc:
                raise ValueError('Архив кэша отключён. Не удалось проверить проект '+file.name) from exc
    return keys,paths


def identity(path):
    st=path.lstat()
    return st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


def scan_cache(c,restore=False):
    keys,paths=(set(),set()) if restore else protected_files(c)
    root=c.home/ARCHIVE if restore else c.cache
    ready={}
    for sub,pattern in PATTERNS.items():
        folder=archive_folder(c,root/sub)
        if not folder.is_dir():continue
        for path in folder.iterdir():
            match=re.fullmatch(pattern,path.name)
            if not match or not regular(path):continue
            stamp=identity(path)
            if not restore and (stamp[2]>=(time.time()-7*86400)*1e9 or match[1] in keys or path.resolve() in paths):
                continue
            ready[path.relative_to(root)]=stamp
    return ready


def folder_size(folder):
    total=0
    if folder.is_dir():
        for path in folder.iterdir():
            try:
                if regular(path):total+=path.stat().st_size
            except FileNotFoundError:continue
    return total


def storage(c):
    total=sum(folder_size(archive_folder(c,c.cache/sub)) for sub in ('','episodes','montage'))
    token=uuid.uuid4().hex
    warning=''
    try:ready=scan_cache(c)
    except (OSError,ValueError) as exc:
        ready={}
        warning=str(exc)
    archived=scan_cache(c,True)
    c.cache_plan=(token,ready,archived)
    return dict(total=total,free=shutil.disk_usage(c.home).free,exports=folder_size(c.out),
                render=sum(folder_size(p) for p in (c.montage.root/'Рендер').glob('*') if p.is_dir() and p.resolve()==p.absolute()),
                token=token,warning=warning,available=sum(v[1] for v in ready.values()),
                archived=sum(v[1] for v in archived.values()),count=len(ready),saved=len(archived),
                names=[str(p) for p in ready])


def move_cache(c,token,restore):
    from media_files import commit_new_file
    plan=getattr(c,'cache_plan',None)
    if not plan or plan[0]!=token:
        raise ValueError('Архив кэша изменился. Повтори проверку.')
    c.cache_plan=None
    before=plan[2 if restore else 1]
    current=scan_cache(c,restore)
    src,dst=c.cache,c.home/ARCHIVE
    if restore:src,dst=dst,src
    moved=0
    for relative,stamp in before.items():
        if current.get(relative)!=stamp:continue
        origin=src/relative
        target=dst/relative
        try:
            archive_folder(c,origin.parent)
            archive_folder(c,target.parent).mkdir(parents=True,exist_ok=True)
            if target.exists() or not regular(origin) or identity(origin)!=stamp:continue
            commit_new_file(origin,target)
            if os.name!='nt':origin.unlink()
            moved+=1
        except OSError:continue
    return dict(moved=moved,skipped=len(before)-moved)


def report(c):
    from performance import handle
    perf=handle(c,'pcState',{}) or {}
    import subtitles
    base=c.features.tools/'whisper'
    tools=dict(models=[m for m in ('base','small','large-v3') if (base/('ggml-'+m+'.bin')).is_file()],
               cuda=bool(subtitles.cuda_whisper(base/'whisper-cli.exe')),
               nvenc=subtitles.resolve_subtitle_nvenc_ffmpeg(c.features.ff)!=c.features.ff)
    data=dict(version=VERSION,windows=platform.version(),cores=os.cpu_count(),
              ramGB=perf.get('ram') if type(perf.get('ram')) in (int,float) else None,
              videoMemoryGB=[x['total'] for x in perf.get('cards',[]) if type(x.get('total')) in (int,float)],
              freeGB=round(shutil.disk_usage(c.home).free/2**30,1),
              modules={k:tools[k] for k in ('models','cuda','nvenc')},
              watchCount=len(c.watching),pendingSplit=(c.home/'cut.json').exists(),
              recentOperations=recent(c.home))
    folder=c.home/'Диагностика'
    folder.mkdir(exist_ok=True)
    path=folder/datetime.now().strftime('JetVideo-%Y%m%d-%H%M%S-%f.json')
    with path.open('x',encoding='utf8') as out:
        json.dump(data,out,indent=2)
    return str(path)
