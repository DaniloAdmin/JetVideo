"""Profile covers for Buffer. Only the upload copy receives the title card."""
import base64
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from media_files import video_number

RES = Path(__file__).resolve().parent
TOOLS = (Path(sys.executable).parent if getattr(sys, 'frozen', False) else RES.parent) / 'tools'
FONTS = ('Rubik', 'Inter', 'Montserrat', 'RobotoCondensed', 'NotoSans')
DEFAULTS = dict(mode='frame', image='', template='Часть {part}', position='end',
                duration=500, offset=1000, font='Rubik', size=112, stroke=6,
                color='#ffffff', outline='#101018', x=50, y=72)


def settings(data):
    opts = {k: data.get(k, v) for k,v in DEFAULTS.items()}
    if (opts['mode'] not in ('frame','static','dynamic') or opts['font'] not in FONTS
            or opts['position'] not in ('start','end')):
        raise ValueError('Проверь режим обложки и шрифт')
    if opts['mode']=='frame':
        opts['duration'] = DEFAULTS['duration'] if not 300 <= opts['duration'] <= 5000 else opts['duration']
    for name, low, high in [('duration',300,5000),('offset',0,86400000),('size',24,280),
                            ('stroke',0,24),('x',0,100),('y',0,100)]:
        if type(opts[name]) is not int or not low <= opts[name] <= high:
            raise ValueError('Проверь параметры обложки')
    for name in ('color', 'outline'):
        if not re.fullmatch('#[0-9a-fA-F]{6}',opts[name]):
            raise ValueError('Выбери цвет текста и обводки')
    template = opts['template'].strip()
    if len(template)>240 or template.count('\n')>5 or (opts['mode']=='dynamic' and not template):
        raise ValueError('Введи текст до 240 символов и 6 строк')
    if opts['mode']=='dynamic' and re.search('[{}]',re.sub(r'\{(part|season|episode)\}', '', template)):
        raise ValueError('Доступны {part}, {season}, {episode}')
    if opts['image'] and not re.fullmatch('[0-9a-f]{64}',opts['image']):
        raise ValueError('Выбери изображение заново')
    return opts


def import_image(root, path):
    with Image.open(path) as source:
        source.thumbnail((3840,3840),Image.Resampling.LANCZOS)
        image = ImageOps.exif_transpose(source).convert('RGB')
    stream = io.BytesIO()
    image.save(stream,format='PNG')
    data = stream.getvalue()
    ident = hashlib.sha256(data).hexdigest()
    folder = root/'cover-assets'
    folder.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        tmp.write(data)
    Path(tmp.name).replace(folder/(ident+'.png'))
    return ident


def title(opts, config, number):
    text = opts['template'].strip()
    if number is None and '{' in text:
        raise ValueError('Для автообложки укажи номер в имени файла, например 37.mp4 или JoJo__37.mp4')
    if '{season}' in text or '{episode}' in text:
        from bot import episode_for
        season, episode = episode_for(config,number)
        text = text.replace('{season}',str(season)).replace('{episode}',str(episode))
    return text.replace('{part}',str(number))


def preflight(root,config,videos):
    if not videos or not config.get('cover'):
        return
    from bot import BotError
    opts=settings(config['cover'])
    if opts['mode']=='frame':
        return
    path=root/'cover-assets'/(opts['image']+'.png')
    try:
        with Image.open(path) as picture:
            picture.verify()
    except (OSError,ValueError,SyntaxError) as exc:
        raise BotError('Автообложка · картинка недоступна или повреждена. Выбери её заново.') from exc
    if opts['mode']=='dynamic':
        problems=[]
        for video in videos:
            try:
                title(opts,config,video_number(video))
            except (ValueError,BotError,KeyError,TypeError) as exc:
                problems.append(f'{video.name} — {exc}')
        if problems:
            extra=f' • ещё файлов с ошибками {len(problems)-3}' if len(problems)>3 else ''
            raise BotError('Автообложка · '+' • '.join(problems[:3])+extra)


def draw(root, config, opts, size, number):
    file = root/'cover-assets'/(opts['image']+'.png')
    if not file.is_file():
        raise ValueError('Выбери картинку для обложки')
    with Image.open(file) as src:
        image = ImageOps.fit(src.convert('RGB'),size,method=Image.Resampling.LANCZOS)
    if opts['mode']=='static':
        return image
    text = title(opts,config,number)
    width,height = size
    scale = min(width,height)/1080
    stroke = round(opts['stroke']*scale)
    painter = ImageDraw.Draw(image)
    family = opts['font']
    path = RES/'third_party'/'fonts'/family/(family+'.ttf')
    pixels = max(1,round(opts['size']*scale))
    while True:
        font = ImageFont.truetype(str(path),pixels)
        font.set_variation_by_axes([800])
        style = dict(font=font,stroke_width=stroke,align='center',spacing=round(pixels*.12))
        left,top,right,bottom = painter.multiline_textbbox((0,0),text,**style)
        w,h = right-left,bottom-top
        ratio = min(width*.94/max(w,1),height*.94/max(h,1))
        if ratio>=1 or pixels<=1:
            break
        pixels = max(1,int(pixels*ratio))
    x = max(0,min(width-w,width*opts['x']/100-w/2))
    y = max(0,min(height-h,height*opts['y']/100-h/2))
    painter.multiline_text((round(x-left),round(y-top)),text,fill=opts['color'],
                           stroke_fill=opts['outline'],**style)
    return image


def execute(tool,args,timeout=30):
    try:
        return subprocess.run([str(TOOLS/(tool+'.exe')), '-v','error', *args],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,
                              creationflags=subprocess.CREATE_NO_WINDOW,check=True).stdout
    except (subprocess.SubprocessError,OSError) as exc:
        raise ValueError('Не удалось подготовить обложку. Проверь файл, FFmpeg и свободное место.') from exc


def probe(path):
    data = json.loads(execute('ffprobe',['-show_streams','-show_format','-of','json',str(path)]))
    stream = next(s for s in data['streams'] if s['codec_type']=='video')
    w,h = stream['width'],stream['height']
    if any(int(s.get('rotation',0))%180 for s in stream.get('side_data_list',[])):
        w,h = h,w
    rate = stream.get('avg_frame_rate','0/0')
    if rate=='0/0' or not 1<=Fraction(rate)<=120:
        rate = '30'
    duration = float(stream.get('duration') or data['format']['duration'])
    return (w+w%2,h+h%2),rate,duration


def preview(root,config,opts,number,video):
    if opts['mode']=='frame':
        if not video:
            raise ValueError('Добавь видео в очередь для просмотра кадра')
        _,fps,length = probe(video)
        at = min(opts['offset']/1000,max(0,length-2/float(Fraction(fps))))
        data = execute('ffmpeg',['-ss',str(at),'-i',str(video),'-frames:v','1','-vf','scale=480:-2',
                                 '-f','image2pipe','-c:v','mjpeg','-'])
        if not data:
            raise ValueError('Кадр недоступен. Выбери более раннее время')
    else:
        size = probe(video)[0] if video else (1080,1920)
        image = draw(root,config,opts,size,number)
        image.thumbnail((600,960),Image.Resampling.LANCZOS)
        stream = io.BytesIO()
        image.save(stream,format='JPEG',quality=92)
        data = stream.getvalue()
    return 'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii')


@contextmanager
def prepared(root,config,video,offset):
    if not config.get('cover'):
        yield video,offset
        return
    opts = settings(config['cover'])
    size,rate,length = probe(video)
    fps = float(Fraction(rate))
    if opts['mode']=='frame':
        yield video,min(opts['offset'],max(0,int(1000*(length-1/fps))))
        return
    image = draw(root,config,opts,size,video_number(video))
    frames = max(2,round(opts['duration']*fps/1000))
    duration = frames/fps
    start = opts['position']=='start'
    with tempfile.TemporaryDirectory(prefix='jetvideo-cover-',dir=root) as folder:
        picture = Path(folder)/'card.png'
        out = Path(folder)/'upload.mp4'
        image.save(picture)
        sources = '[card][clip]' if start else '[clip][card]'
        graph = (f'[0:v:0]setpts=PTS-STARTPTS,scale={size[0]}:{size[1]},setsar=1,fps={rate},format=yuv420p[clip];'
                 f'[1:v]trim=end_frame={frames},setpts=PTS-STARTPTS,setsar=1,format=yuv420p[card];'
                 f'{sources}concat=n=2:v=1:a=0[out]')
        audio = ['-af',f'adelay={round(duration*1000)}:all=1'] if start else []
        execute('ffmpeg',['-nostdin','-i',str(video),'-loop','1','-framerate',rate,'-i',str(picture),
                          '-filter_complex',graph,'-map','[out]','-map','0:a:0?',*audio,
                          '-c:v','libx264','-preset','veryfast','-crf','17','-r',rate,
                          '-c:a','aac','-b:a','192k','-movflags','+faststart',str(out)],timeout=3600)
        actual = probe(out)[2]
        if abs(actual-length-duration)>max(.2,2/fps):
            raise ValueError('Длительность видео с обложкой не прошла проверку')
        yield out,round(1000*(duration/2 if start else actual-duration/2))
