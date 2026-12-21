"""Local, non-destructive portrait montage. All positions are output pixels."""
from work_recovery import read_project, save_project
from recovery_files import write_checkpoint, sync_file
import hashlib
import random
import json
import math
import re
import shutil
import subprocess as sp
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from media_files import commit_new_file

FONTS = Path(__file__).parent/'third_party'/'fonts'
IMAGES = {'.jpg','.jpeg','.png','.webp'}
MEDIA = IMAGES | {'.mp4','.m4v','.mkv','.mov','.avi','.webm','.mp3','.m4a','.flac','.wav','.ogg'}
ROLES = {'main','loop','bg','music','title','label'}
HIDDEN = getattr(sp, 'CREATE_NO_WINDOW', 0)


def number(v, low, high):
    x = float(v)
    if not math.isfinite(x):
        raise ValueError('Проверь числовые параметры слоя')
    return max(low, min(high, x))


def geometry(m, layer):
    w,h = [2*round(number(layer[k], 8, 3840)/2) for k in ('w','h')]
    factor = max(w/m['width'], h/m['height'])*number(layer.get('zoom',1),1,4)
    sw,sh = [2*math.ceil(m[k]*factor/2-1e-8) for k in ('width','height')]
    dx,dy = [int(n*number(layer.get(k,50),0,100)/100) for n,k in ((sw-w,'panX'),(sh-h,'panY'))]
    return w,h,sw,sh,dx,dy


def label_image(layer, clip, folder):
    name = layer['font']
    if name not in ('Rubik','Inter','Montserrat','NotoSans','RobotoCondensed'):
        raise ValueError('Выбери шрифт')
    w,h = [2*round(number(layer[k], 8, 3840)/2) for k in ('w','h')]
    text = layer['text'][:400]
    for field in ('season','episode'):
        text = text.replace('{'+field+'}',str(clip.get(field,''))[:40])
    size = int(number(layer['size'],10,300))
    stroke = int(number(layer['outline'],0,24))
    color = layer['color']
    key = hashlib.sha256(json.dumps([w,h,text,name,size,stroke,color,2]).encode()).hexdigest()
    file = folder/(key+'.png')
    if file.exists():
        return file
    im = Image.new('RGBA',(w,h))
    draw = ImageDraw.Draw(im)
    while True:
        font = ImageFont.truetype(str(FONTS/name/(name+'.ttf')),size)
        try:
            font.set_variation_by_axes([750 if a['name']==b'Weight' else a['default'] for a in font.get_variation_axes()])
        except OSError:
            pass
        opts = dict(font=font, stroke_width=stroke, align='center', spacing=round(size*.1))
        left,top,right,bottom = draw.multiline_textbbox((0,0),text,**opts)
        ratio = min((w-8)/max(1,right-left),(h-4)/max(1,bottom-top))
        if ratio>=1 or size<=6:
            break
        size = max(6,int(size*ratio))
    draw.multiline_text(((w-right-left)/2,(h-bottom-top)/2), text, fill=color, stroke_fill='black', **opts)
    tmp = folder/(uuid.uuid4().hex+'.png')
    im.save(tmp)
    tmp.replace(file)
    return file


# First nine scenes are distinct games. The last six use different starting
# conditions for rings, pegs, bricks, ramps, waves and tiles respectively.
BALL_MODES = tuple(range(9)) + (0,2,4,6,7,8)
BALL_SECONDS = 12

def ball_order(previous=None):
    rng=random.SystemRandom()
    order=[]
    # Store a full day's timeline, independent of clip boundaries and preview length.
    for cycle in range(480):
        while True:
            group=rng.sample(range(len(BALL_MODES)),len(BALL_MODES))
            if not order and previous is not None and BALL_MODES[group[0]]==BALL_MODES[previous]:
                continue
            if order and BALL_MODES[group[0]]==BALL_MODES[order[-1]]:
                continue
            if cycle==479 and BALL_MODES[group[-1]]==BALL_MODES[order[0]]:
                continue
            if all(BALL_MODES[a]!=BALL_MODES[b] for a,b in zip(group,group[1:])):
                break
        order.extend(group)
    return ''.join(format(idx,'x') for idx in order)


class Montage:
    def __init__(self,core,ff,probe):
        self.c,self.ff,self.probe = core,ff,probe
        self.root = core.home/'Монтаж'
        self.root.mkdir(exist_ok=True)
        self.cache = core.cache/'montage'
        self.cache.mkdir(exist_ok=True)
        self.info = {}
        self.lock = threading.RLock()
        self.proxy_lock = threading.Lock()
        self._gpu = None

    def encoder(self):
        if self._gpu is None:
            self._gpu = False
            try:
                from app_info import resolve_subtitle_nvenc_ffmpeg
                exe = resolve_subtitle_nvenc_ffmpeg(self.ff)
                if exe == self.ff:
                    return False
                sp.run([exe,'-v','error','-f','lavfi','-i','color=s=640x360:d=0.1','-c:v','h264_nvenc','-f','null','-'],
                       check=True, capture_output=True,creationflags=HIDDEN,timeout=12)
                self._gpu = exe
            except (OSError,sp.SubprocessError):
                pass
        return self._gpu

    def ball_files(self):
        folder=Path(self.ff).resolve().parent/'balls'
        return [folder/f'{i:02d}.mp4' for i in range(len(BALL_MODES))]

    def ball_input(self,item,order,start,duration):
        if not item.get('ballViews') or not isinstance(order,str) or not re.fullmatch('[0-9a-e]{7200}',order):
            raise ValueError('Сгенерируй луп заново')
        paths=self.ball_files()
        first,offset=divmod(start,BALL_SECONDS)
        lines=['ffconcat version 1.0']
        for j in range(math.ceil((offset+duration)/BALL_SECONDS)):
            idx=int(order[(int(first)+j)%len(order)],16)
            path=paths[idx]
            if not path.is_file() or self.c.register(path)['id']!=item['ballViews'][idx]:
                raise ValueError('Изменились встроенные видео. Открой проект заново.')
            escaped=path.as_posix().replace("'", "'\\''")
            lines.extend([f"file '{escaped}'",f'duration {BALL_SECONDS}'])
        # Only packaged file paths enter the concat list, never paths from a project.
        manifest=self.cache/'balls.ffconcat'
        manifest.write_text('\n'.join(lines)+'\n','utf8')
        return manifest,offset

    def inspect(self, path):
        p = Path(path).resolve()
        if p.suffix.lower() not in MEDIA or not p.is_file():
            raise ValueError('Нет файла или формат не поддерживается • '+p.name)
        m = self.c.register(p)
        k = m['id']
        if k in self.info:
            return self.info[k]
        m.update(view=k,audio=False,duration=0)
        proxy = self.c.cache/(k+'-proxy.mp4')
        if p.suffix.lower() in IMAGES:
            dst = self.cache/(k+'.png')
            with Image.open(p) as im:
                pic = ImageOps.exif_transpose(im)
                if not dst.exists():
                    pic.convert('RGBA').save(dst)
                m.update(kind='image',width=pic.width,height=pic.height,view=self.c.register(dst)['id'])
        else:
            data = json.loads(sp.check_output([self.probe,'-v','error','-show_streams','-show_format','-of','json',str(p)],
                                              stderr=sp.PIPE,creationflags=HIDDEN,timeout=25))
            s = next((i for i in data['streams'] if i['codec_type']=='video' and not i.get('disposition',{}).get('attached_pic')),None)
            audio = any(i['codec_type']=='audio' for i in data['streams'])
            d = float((s or {}).get('duration') or data['format'].get('duration') or 0)
            if not d>0 or not (s or audio):
                raise ValueError('Не удалось прочитать '+p.name)
            m.update(kind='video' if s else 'audio',duration=d,audio=audio)
            if s:
                w,h = s['width'],s['height']
                if any(abs(i.get('rotation',0))==90 for i in s.get('side_data_list',[])):
                    w,h=h,w
                m.update(width=w,height=h,codec=s['codec_name'])
                if proxy.exists():
                    m['view']=self.c.register(proxy)['id']
        files=self.ball_files()
        if p==files[0] and all(x.is_file() for x in files):
            m.update(ballViews=[self.c.register(x)['id'] for x in files],name='Шарики · 15 сцен')
        self.info[k]=m
        return m

    def add(self, paths):
        result=[]
        for p in map(Path,paths):
            files = sorted((v for v in p.iterdir() if v.suffix.lower() in MEDIA and v.is_file()),
                           key=lambda f:[int(i) if i.isdigit() else i.lower() for i in re.split(r'(\d+)',f.name)]) if p.is_dir() else [p]
            for f in files:
                try:
                    result.append(self.inspect(f))
                except (OSError,sp.SubprocessError,ValueError) as exc:
                    raise ValueError('Не удалось прочитать файл · '+f.name+' · проверь доступ и формат файла') from exc
        return result

    def proxy(self, key):
        with self.proxy_lock:
            m = self.info[key]
            if m['view']!=key or m['kind']!='video':
                return m['view']
            dest=self.c.cache/(key+'-proxy.mp4')
            tmp=dest.with_suffix('.part.mp4')
            try:
                for gpu in (self.encoder(),False):
                    cmd=[gpu or self.ff,'-nostdin','-v','error','-y','-threads','4','-i',str(self.c.paths[key]),'-vf',
                         'scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p','-c:v',
                         'h264_nvenc' if gpu else 'libx264','-preset','p2' if gpu else 'veryfast','-b:v','900k','-g','30','-c:a','aac',str(tmp)]
                    if sp.run(cmd,creationflags=HIDDEN,capture_output=True).returncode==0:
                        tmp.replace(dest)
                        m['view']=self.c.register(dest)['id']
                        return m['view']
                    if not gpu:
                        break
                raise ValueError('Не удалось подготовить предпросмотр '+m['name'])
            finally:
                tmp.unlink(missing_ok=True)

    def save(self,project,slot='current',history=None):
        dest = self.root/('preset.json' if slot=='preset' else 'project.json')
        with self.lock:
            keys = {i['id'] for i in project['clips']} | {v['id'] for v in project['layers'].values() if v.get('id')}
            history=history or {}
            for stack in ('undo','redo'):
                for entry in history.get(stack,[])[-50:]:
                    old=entry['project']
                    keys.update(i['id'] for i in old['clips'])
                    keys.update(v['id'] for v in old['layers'].values() if v.get('id'))
            paths={k:str(self.c.paths[k]) for k in keys if k in self.c.paths}
            if dest.exists() and keys-paths.keys():
                previous=read_project(dest,'project')[0]['paths']
                paths.update({k:previous[k] for k in keys-paths.keys() if k in previous})
            save_project(dest,dict(project=project,paths=paths,history=history),'project')

    def load(self,slot):
        file = self.root/('preset.json' if slot=='preset' else 'project.json')
        if not file.exists() and not file.with_suffix('.bak').exists():
            return None
        data,backup=read_project(file,'project')
        items,missing=[],[]
        for key,path in data['paths'].items():
            try:
                item = self.inspect(path)
                if item['id']!=key:
                    raise ValueError()
                items.append(item)
            except (ValueError,OSError,sp.SubprocessError):
                missing.append(Path(path).name)
        return dict(project=data['project'],items=items,missing=missing,history=data.get('history',{}),backup=backup)

    def simple(self,cmd,d):
        if cmd=='mxBalls':
            files=self.ball_files()
            if not all(path.is_file() for path in files):
                raise ValueError('Нет полного набора видео в tools/balls. Восстанови файлы программы.')
            last=d.get('previous','')
            previous=int(last[0],16) if isinstance(last,str) and re.match('[0-9a-e]',last) else None
            return dict(media=self.inspect(files[0]),order=ball_order(previous))
        if cmd=='mxLoad':
            return self.load(d.get('slot'))
        if cmd=='mxSave':
            return self.save(d['project'],d.get('slot'),d.get('history'))
        if cmd=='mxMedia':
            return self.add([self.c.paths[i] for i in d['ids'] if i in self.c.library])
        if cmd=='mxProxy':
            return self.proxy(d['id'])
        if cmd=='mxText':
            return self.c.register(label_image(d['layer'],d['clip'],self.cache))['id']
        raise ValueError('Неизвестная команда монтажа')


    def part(self,project,clip,start,duration,total,gpu):
        layers = project['layers']
        args = [gpu or self.ff,'-v','error','-nostdin','-y','-progress','pipe:1','-nostats','-filter_complex_threads','4']
        graph = [f'color=c=0x101321:s=1080x1920:r=60:d={duration:.8f},format=yuv420p[v0]']
        n = vid = 0
        mix=[]
        episode_title = (clip.get('episodeTitle') or '').strip()[:200]
        templated = any(layers[k]['visible'] and '{episode_title}' in layers[k]['text']
                        for k in ('title','label') if k in layers)
        for role in project['order']:
            layer = layers[role]
            if role == 'title' and episode_title and not templated:
                layer = dict(layer, visible=True, text=episode_title)
            elif role in ('title','label') and templated:
                layer = dict(layer, text=layer['text'].replace('{episode_title}', episode_title).strip())
            if not layer['visible']:
                continue
            text = role in ('title','label')
            image = text or role=='bg'
            if text:
                if not layer['text'].strip():
                    continue
                path = label_image(layer,clip,self.cache)
            else:
                k = clip['id'] if role=='main' else layer.get('id')
                if not k:
                    continue
                item = self.info[k]
                path = self.c.paths[item['view'] if image else k]
                if not image:
                    offset = clip['start'] if role=='main' else (start+float(layer.get('offset',0)))%item['duration']
                    if role=='loop' and layer.get('ballOrder'):
                        path,offset=self.ball_input(item,layer['ballOrder'],start+float(layer.get('offset',0)),duration)
                        args += ['-f','concat','-safe','0']
                    elif role!='main':
                        args += ['-stream_loop','-1']
                    args += ['-ss',f'{offset:.8f}','-t',f'{duration:.8f}','-threads','3']
            args += ['-i',str(path)]
            if role!='music':
                chain = f'[{n}:v:0]setpts=PTS-STARTPTS'
                x,y = [int(number(layer[k],-4000,4000)) for k in ('x','y')]
                if role=='main' and layer.get('fit') is True:
                    w,h = [int(number(layer[k],8,3840)) for k in ('w','h')]
                    chain += f',scale={w}:{h}:flags=bicubic:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1'
                    x,y = f'{x}+({w}-overlay_w)/2', f'{y}+({h}-overlay_h)/2'
                elif not text:
                    w,h,sw,sh,dx,dy = geometry(item,layer)
                    if sw*sh>33000000:
                        raise ValueError('Слишком большой масштаб. Уменьши размер слоя или приближение.')
                    chain += f',scale={sw}:{sh}:flags=bicubic,crop={w}:{h}:{dx}:{dy}:exact=1,setsar=1'
                opacity = number(layer.get('opacity',100),0,100)
                if opacity<100:
                    chain += f',format=rgba,colorchannelmixer=aa={opacity/100}'
                graph += [chain+f'[fg{n}]',f'[v{vid}][fg{n}]overlay=x={x}:y={y}:eof_action=repeat[v{vid+1}]']
                vid+=1
            if not image and item['audio'] and not layer.get('mute'):
                vol = number(layer.get('volume',100),0,300)/100
                chain = f'[{n}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={vol}'
                if role=='music':
                    chain+=f',asetpts=PTS+{start:.8f}/TB'
                    for key,typ in [('fadeIn','in'),('fadeOut','out')]:
                        fade = number(layer.get(key,0),0,total)
                        if fade:
                            begin = 0 if typ=='in' else total-fade
                            chain+=f',afade=t={typ}:st={begin:.8f}:d={fade:.8f}'
                    chain+=',asetpts=PTS-STARTPTS'
                graph.append(chain+f'[a{n}]')
                mix.append(f'[a{n}]')
            n+=1
        sound=''.join(mix)+f'amix=inputs={len(mix)}:normalize=0' if mix else 'anullsrc=r=48000:cl=stereo'
        graph.append(sound+f',apad,atrim=end_sample={round(duration*48000)}[out]')
        args+=['-filter_complex',';'.join(graph),'-map',f'[v{vid}]','-map','[out]','-t',f'{duration:.8f}',
               '-r','60','-pix_fmt','yuv420p','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709']
        args+=(['-c:v','h264_nvenc','-preset','p4','-rc','vbr','-cq','19','-b:v','12M','-maxrate','24M','-bufsize','24M']
               if gpu else ['-c:v','libx264','-preset','veryfast','-crf','18','-threads','6'])
        return args+['-c:a','pcm_s16le']

    def process(self,owner,args,base,span,seconds):
        if owner.cancel_event.is_set():
            raise InterruptedError('Монтаж остановлен')
        with tempfile.TemporaryFile() as log, sp.Popen(args,stdout=sp.PIPE,stderr=log,creationflags=HIDDEN) as proc:
            def stop():
                while proc.poll() is None:
                    if owner.cancel_event.wait(.2):
                        proc.kill()
                        return
            threading.Thread(target=stop,daemon=True).start()
            for line in proc.stdout:
                if line.startswith(b'out_time_us='):
                    try:
                        elapsed=int(line.split(b'=')[1])/1e6
                        self.c.progress=int(base+span*number(elapsed/seconds,0,1))
                    except ValueError:
                        pass
            proc.wait()
            if owner.cancel_event.is_set():
                raise InterruptedError('Монтаж остановлен')
            if proc.returncode:
                log.seek(0)
                raise RuntimeError(log.read().decode('utf-8','replace')[-700:] or 'Ошибка кодирования видео')

    def preflight(self,d):
        # Read cached metadata only. No hardware selection or test encodes.
        errors,warnings=[],[]
        project=d.get('project')
        seconds=0
        for name,path in [('FFmpeg',self.ff),('FFprobe',self.probe)]:
            if not Path(path).is_file():errors.append('Не найден '+name+' в папке tools')
        for folder in (self.c.out,self.cache,self.root):
            try:
                with tempfile.TemporaryFile(dir=folder):pass
            except OSError:
                errors.append('Нет доступа для записи в папку '+folder.name)
        ids=d.get('ids',[])
        checked=set()
        def check(key,kind):
            item=self.info.get(key)
            if not item or item.get('kind')!=kind:
                errors.append('Заново выбери материал · '+(item or {}).get('name',kind))
                return None
            if key in checked:return item
            checked.add(key)
            try:
                path=self.c.paths[key]
                if self.c.register(path)['id']!=key:raise ValueError
                with path.open('rb') as stream:
                    if not stream.read(1):raise ValueError
            except (OSError,ValueError,KeyError):
                errors.append('Файл изменился или недоступен · '+item['name'])
            if kind=='video' and key in ids and not item.get('audio'):
                warnings.append('Нет звуковой дорожки · '+item['name'])
            return item
        if not ids:errors.append('Добавь хотя бы одну серию')
        if len(ids)!=len(set(ids)):errors.append('Одна серия добавлена несколько раз')
        for key in ids:
            item=check(key,'video')
            if item:seconds+=item['duration']
        if project:
            clips=project['clips']
            layers=project['layers']
            if set(project['order'])!=ROLES or len(project['order'])!=len(ROLES) or not ROLES.issubset(layers):
                raise ValueError('Проверь слои пресета')
            if not layers['main']['visible']:errors.append('В пресете скрыта основная дорожка')
            if layers['main'].get('mute') or not layers['main'].get('volume',100):
                warnings.append('Звук серий отключён. Проверь звук перед созданием субтитров.')
            if list(dict.fromkeys(c['id'] for c in clips))!=ids:
                errors.append('В монтаже пропущена серия или изменён порядок. Проверь склейки.')
            seconds=0
            for clip in clips:
                item=self.info.get(clip['id'])
                if not item or not (0<=clip['start']<clip['end']<=item['duration']+.001):
                    errors.append('Проверь границы отрезков')
                    continue
                seconds+=clip['end']-clip['start']
            for role,kind in [('loop','video'),('music','audio'),('bg','image')]:
                layer=layers[role]
                if not layer['visible'] or not layer.get('id'):continue
                item=check(layer['id'],kind)
                if role=='loop' and layer.get('ballOrder'):
                    views=(item or {}).get('ballViews',[])
                    if (not re.fullmatch('[0-9a-e]{7200}',layer['ballOrder']) or len(views)!=len(self.ball_files())
                        or any(not f.is_file() or self.c.register(f)['id']!=k for f,k in zip(self.ball_files(),views))):
                        errors.append('Встроенный луп недоступен. Сгенерируй заново или убери слой.')
            for role in ('title','label'):
                layer=layers[role]
                if not layer['visible']:continue
                font=layer['font']
                if font not in ('Rubik','Inter','Montserrat','NotoSans','RobotoCondensed') or not (FONTS/font/(font+'.ttf')).is_file():
                    errors.append('Недоступен шрифт '+font)
                text=layer.get('text','')
                for token in re.findall(r'[{]([^{}]+)[}]',text):
                    if token not in ('episode','season','episode_title'):
                        warnings.append('Неизвестный шаблон {'+token+'} останется в тексте')
                    elif any(not str(clip.get('episodeTitle' if token=='episode_title' else token,'')).strip() for clip in clips):
                        warnings.append('Не у всех серий заполнено поле {'+token+'}')
        free=shutil.disk_usage(self.c.home).free/2**30
        need=seconds*(.006 if project else .008)+2
        if free<.25:errors.append('Недостаточно места даже для временных файлов')
        elif free<need:warnings.append('Свободного места меньше расчётного запаса. Освободи место перед долгим монтажом.')
        return dict(errors=list(dict.fromkeys(errors)),warnings=list(dict.fromkeys(warnings)),
                    free=round(free,1),need=round(need,1),seconds=seconds)

    @staticmethod
    def part_digest(path):
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):
                digest.update(block)
        return digest.hexdigest()

    def valid_part(self,path,duration):
        try:
            stamp=json.loads(path.with_suffix('.json').read_text('utf8'))
            return (stamp['duration']==duration and path.stat().st_size==stamp['size']>0
                    and self.part_digest(path)==stamp['digest'])
        except (KeyError,OSError,ValueError,TypeError):
            return False

    def render(self,project,owner):
        if set(project['order'])!=ROLES or len(project['order'])!=len(ROLES):
            raise ValueError('Проверь слои')
        layers=project['layers']
        chunks=[]
        frames=0
        for clip in project['clips']:
            m=self.info.get(clip['id'])
            if not m or m['kind']!='video':
                raise ValueError('Заново выбери видео')
            t0,t1=clip['start'],clip['end']
            length=round((t1-t0)*60)
            if t0<0 or t1>m['duration']+.001 or length<=0:
                raise ValueError('Проверь границы клипа • '+m['name'])
            for i in range(0,length,60*90):
                chunks.append((dict(clip,start=t0+i/60),(frames+i)/60,min(60*90,length-i)/60))
            frames+=length
        if not frames:
            raise ValueError('Добавь серию')
        for role in ('loop','bg','music'):
            k=layers[role].get('id')
            if k and layers[role]['visible'] and k not in self.info:
                raise ValueError('Перевыбери отсутствующий файл слоя')
        for k in {clip['id'] for clip in project['clips']} | {v['id'] for v in layers.values() if v.get('id') and v['visible']}:
            if self.c.register(self.c.paths[k])['id']!=k:
                raise ValueError('Файл изменился. Добавь его заново')
        total=frames/60
        key=hashlib.sha256(json.dumps(project,sort_keys=True).encode()).hexdigest()
        work=self.root/'Рендер'/key
        work.mkdir(parents=True,exist_ok=True)
        gpu=self.encoder()
        for attempt in range(2):
            files=[]
            try:
                for i,(clip,start,duration) in enumerate(chunks):
                    name=f'{"gpu" if gpu else "cpu"}-{i:05d}.mov'
                    self.c.status=f'Монтаж · {i+1}/{len(chunks)} · {"NVIDIA" if gpu else "CPU"}'
                    dst=work/name
                    if owner.cancel_event.is_set():raise InterruptedError('Монтаж остановлен')
                    if self.valid_part(dst,duration):
                        self.c.progress=int((start+duration)/total*96)
                        self.c.log(f'Восстановлен готовый блок монтажа · {i+1}/{len(chunks)}')
                    else:
                        tmp=work/'render.tmp.mov'
                        try:
                            self.process(owner,self.part(project,clip,start,duration,total,gpu)+[str(tmp)],start/total*96,duration/total*96,duration)
                            sync_file(tmp)
                            stamp=dict(duration=duration,size=tmp.stat().st_size,digest=self.part_digest(tmp))
                            tmp.replace(dst)
                            write_checkpoint(dst.with_suffix('.json'),stamp)
                        finally:
                            tmp.unlink(missing_ok=True)
                    files.append(f"file '{name}'\nduration {duration:.8f}\n")
                break
            except RuntimeError as exc:
                if not gpu:
                    raise
                self.c.log('Повтор монтажа на CPU • '+str(exc))
                gpu=False
        manifest=work/'parts.txt'
        manifest.write_text(''.join(files),encoding='ascii')
        self.c.status='Монтаж · сборка MP4'
        tmp=work/'final.mp4'
        target=self.c.out/(('Проба ' if project.get('sample') else 'Монтаж ')+datetime.now().strftime('%Y-%m-%d %H-%M-%S-%f')+'.mp4')
        try:
            self.process(owner,[gpu or self.ff,'-v','error','-nostdin','-y','-progress','pipe:1','-nostats','-f','concat','-i',str(manifest),
                                '-c:v','copy','-video_track_timescale','60000','-c:a','aac','-b:a','192k','-movflags','+faststart',str(tmp)],96,4,total)
            commit_new_file(tmp,target)
        finally:
            tmp.unlink(missing_ok=True)
        shutil.rmtree(work,ignore_errors=True)
        return self.c.features.output(target)

