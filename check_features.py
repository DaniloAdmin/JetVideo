from pathlib import Path
import sys,tempfile,traceback
sys.path.insert(0,'source')
from next_core import Core,run,FF
from PIL import Image
from subtitles import SubtitleStyle,read_srt
from dataclasses import asdict
with tempfile.TemporaryDirectory() as t:
    p=Path(t)
    c=Core(p/'home')
    def do(cmd,**args):
        return c.task(cmd,dict(pid='original',**args))
    f=p/'серия 1.mp4'
    run([FF,'-v','error','-f','lavfi','-i','testsrc2=duration=12:size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:duration=3','-c:v','libx264','-c:a','aac',str(f)])
    c.ingest([f],'editor','original')
    k=next(iter(c.library))
    print(do('tools'))
    lines=[dict(start=1200,end=3400,text='превет, мир!')]
    do('draft',id=k,data=dict(cues=lines))
    assert do('draft',id=k)['cues']==lines
    assert read_srt(c.out/do('srt',id=k,cues=lines))[0].start==1200
    im=p/'mark.png'
    Image.new('RGB',(32,32),'red').save(im)
    r=c.features.banner(im)
    gpu='--gpu' in sys.argv
    errors=[]
    for cmd,d in [('burn',dict(id=k,cues=lines,style=asdict(SubtitleStyle()),nvenc=gpu)),('split',dict(ids=[k],length=999999,start=1,template='{source}_banner_{part}',fast=False,mode='overlay',inserts=[dict(**r,x=10,y=10,width=30,height=30,time=1,duration=3,opacity=1)])),('trim',dict(rows=[dict(id=k,spans={'recap':dict(start=0,end=2,checked=True)})])),('spell',dict(cues=lines,lang='ru')),]:
        try:print(cmd,str(do(cmd,**d))[:250])
        except Exception:
            traceback.print_exc()
            print(list(c.lines)[-4:])
            errors.append(cmd)
    assert not errors,errors
    assert len(c.snapshot()['exports'])==3

