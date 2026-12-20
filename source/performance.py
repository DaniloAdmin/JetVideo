"""Offline diagnostics. Only synthetic media is sent to the bundled codecs."""
import json, os, shutil, subprocess as sp, tempfile, time, math, winreg
from pathlib import Path
from app_info import resolve_subtitle_nvenc_ffmpeg
from subtitles import cuda_whisper

G = 1024**3

def run(args, timeout=12):
    try:
        p=sp.run(args,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,
                 timeout=timeout,creationflags=sp.CREATE_NO_WINDOW)
        return p.returncode==0,p.stdout.decode('utf8','replace')
    except (OSError,sp.SubprocessError):
        return False,''

def hardware():
    system=Path(os.environ['SystemRoot'])/'System32'
    ps=system/'WindowsPowerShell/v1.0/powershell.exe'
    cmd=r"""[Console]::OutputEncoding=[Text.Encoding]::UTF8
$os=Get-CimInstance Win32_OperatingSystem
$reg=Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\*' -ErrorAction SilentlyContinue
$cards=@(Get-CimInstance Win32_VideoController | ForEach-Object {
$name=$_.Name
$mem=($reg|Where-Object DriverDesc -eq $name|Select-Object -First 1).'HardwareInformation.qwMemorySize'
@{name=$name;total=if($mem){[math]::Round($mem/1GB,1)}else{$null};free=$null}})
@{cpu=(Get-CimInstance Win32_Processor|Select-Object -First 1).Name;cards=$cards;ram=[math]::Round($os.TotalVisibleMemorySize/1MB,1);available=[math]::Round($os.FreePhysicalMemory/1MB,1)}|ConvertTo-Json -Compress"""
    ok,out=run([ps,'-NoProfile','-NonInteractive','-Command',cmd],20)
    try:
        h=json.loads(out.strip().splitlines()[-1]) if ok else {}
    except (ValueError,IndexError):
        h={}
    if not h.get('cpu'):
        h['cpu']=os.getenv('PROCESSOR_IDENTIFIER','—')
    cards=h.setdefault('cards',[])
    smi=system/'nvidia-smi.exe'
    if smi.exists():
        _,raw=run([smi,'--query-gpu=name,memory.total,memory.free','--format=csv,noheader,nounits'])
        for line in raw.splitlines():
            try:
                name,total,free=line.rsplit(',',2)
                total,free=float(total),float(free)
            except ValueError:continue
            card=next((c for c in cards if c['name']==name and c['free'] is None),None)
            if not card:
                card={'name':name}
                cards.append(card)
            card.update(total=round(total/1024,1),free=round(free/1024,1))
    return h

def benchmark(c):
    f=c.features
    h=hardware()
    gpu=resolve_subtitle_nvenc_ffmpeg(f.ff)
    enc=run([gpu,'-hide_banner','-encoders'])[1]
    modes={}
    h.update(modes=modes,speed=None,stamp=time.strftime('%d.%m.%Y %H:%M'))
    with tempfile.TemporaryDirectory(dir=c.cache) as temp:
        clip=Path(temp)/'sample.mp4'
        wav=Path(temp)/'sample.wav'
        src=['-f','lavfi','-i','testsrc2=s=1280x720:r=30:d=3']
        ok,_=run([f.ff,'-v','error',*src,'-c:v','libx264','-preset','ultrafast',clip],25)
        for key,codec in [('NVENC','h264_nvenc'),('AMF','h264_amf'),('Quick Sync','h264_qsv')]:
            if codec not in enc:
                modes[key]='нет в FFmpeg'
                continue
            works,_=run([gpu,'-v','error',*src,'-frames:v','4','-c:v',codec,'-f','null','-'])
            modes[key]='работает' if works else 'тест не пройден'
        if ok:
            dec,_=run([gpu,'-v','error','-hwaccel','cuda','-hwaccel_output_format','cuda','-i',clip,
                       '-vf','hwdownload,format=nv12','-frames:v','8','-f','null','-'])
            modes['NVDEC']='работает' if dec else 'недоступен'
            for hw in ([True,False] if modes['NVENC']=='работает' and gpu!=f.ff else [False]):
                exe=gpu if hw else f.ff
                codec=['h264_nvenc','-preset','p4','-b:v','12M'] if hw else ['libx264','-preset','veryfast','-crf','18','-threads','6']
                start=time.monotonic()
                success,_=run([exe,'-v','error','-i',clip,'-filter_complex',
                    '[0:v]split[a][b];[a]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[u];[b]scale=1080:960:force_original_aspect_ratio=increase,crop=1080:960[l];[u][l]vstack,fps=60',
                    '-c:v',*codec,'-f','null','-'],45)
                if success:
                    h.update(speed=round(3/max(.001,time.monotonic()-start),3),encoder='NVENC' if hw else 'CPU')
                    break
                if hw:modes['NVENC']='ошибка 1080p'
        else:modes['NVDEC']='нет пробы'
        root=f.tools/'whisper'
        cli=cuda_whisper(root/'whisper-cli.exe')
        modes['CUDA']='нужен модуль Whisper CUDA'
        if cli:
            run([f.ff,'-v','error','-f','lavfi','-i','sine=frequency=440:duration=1','-ar','16000',wav])
            good,log=run([cli,'-m',root/'ggml-base.bin','-f',wav,'-l','ru','-t','2','-nt'],30)
            modes['CUDA']='работает' if good and 'using cuda' in log.lower() else 'тест не пройден'
    tools={'models':[x for x in ('base','small','large-v3') if (root/('ggml-'+x+'.bin')).exists()], 'nvenc':gpu!=f.ff}
    cuda=modes['CUDA']=='работает'
    free=max([card.get('free') or 0 for card in h['cards'] if 'nvidia' in card['name'].lower()] or [0])
    ram=h.get('available',0)
    model='large-v3' if cuda and free>=6 and ram>=8 else 'small' if ram>=5 else 'base'
    if model not in tools['models']:model='base'
    h['suggest']={'model':model,'device':'cuda' if cuda else 'cpu','nvenc':h.get('encoder')=='NVENC' and tools['nvenc']}
    h['schema']=1
    return h

def estimate(c,ids):
    seconds=0
    for key in ids:
        d=c.info(key)['duration']
        if not math.isfinite(d) or d<=0:raise ValueError('Не удалось узнать длительность')
        seconds+=d
    return dict(seconds=seconds,space=round(shutil.disk_usage(c.out).free/G,1))

def handle(c,cmd,data):
    path=c.home/'performance.json'
    choice=c.home/'performance-choice.json'
    if cmd=='pcChoice':
        try:
            cfg=json.loads(choice.read_text('utf8'))
            return cfg if isinstance(cfg,dict) else {}
        except (ValueError,OSError):return {}
    if cmd=='pcApply':
        cfg=handle(c,'pcState',{})['suggest'] if data.get('enabled') else {}
        choice.write_text(json.dumps(cfg),'utf8')
        return cfg
    if cmd=='pcEstimate':return estimate(c,data['ids'])
    if cmd=='pcTest':
        if not c.jobs.acquire(False):raise ValueError('Дождись завершения обработки')
        try:
            c.montage._gpu=None
            report=benchmark(c)
            temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(report,ensure_ascii=False),'utf8')
            temp.replace(path)
        finally:c.jobs.release()
    else:
        try:
            report=json.loads(path.read_text('utf8'))
            if not isinstance(report,dict) or report.get('schema')!=1:return None
        except (OSError,ValueError):return None
    return dict(report,space=round(shutil.disk_usage(c.out).free/G,1),drive=c.out.anchor)
