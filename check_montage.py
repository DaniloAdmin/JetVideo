"""Offline smoke test, synthetic sources only. No production profiles or publishing."""
import json
from pathlib import Path
import math
import array
import sys
from tempfile import TemporaryDirectory
from PIL import Image

sys.path.insert(0, 'source')
from next_core import Core, FF, PROBE, Cut, run


def check(root):
    core = Core(root)
    model = core.montage
    def make(name,src):
        dest=root/name
        run([FF,'-v','error','-f','lavfi','-i',src,str(dest)])
        return model.inspect(dest)['id']
    main=make('Episode 1.mp4','color=red:s=320x180:d=4:r=24')
    loop=make('loop.mp4','testsrc2=s=320x180:d=0.6:r=30')
    music=make('music.wav','sine=frequency=500:sample_rate=48000:duration=0.5')
    Image.new('RGB',(108,192),'blue').save(root/'bg.png')
    bg=model.inspect(root/'bg.png')['id']
    layer=dict(visible=True,x=0,y=0,w=1080,h=1920,opacity=100,volume=100,offset=0)
    text=dict(layer,h=180,font='Rubik',size=76,outline=6,color='#ffff00')
    project=dict(order=['bg','loop','main','title','label','music'],layers=dict(
        bg=dict(layer,id=bg),loop=dict(layer,id=loop,y=1060,h=684,offset=.2,mute=True),
        main=dict(layer,y=192,h=870),music=dict(layer,id=music,fadeIn=.5,fadeOut=.5),
        title=dict(text,text='Video'),label=dict(text,y=1740,text='{episode}')),
        clips=[dict(id=main,start=.3,end=1.8,episode='1'),dict(id=main,start=2,end=3.5,episode='2')])
    model.save(project)
    assert model.load('current')['project']==project
    assert model.proxy(main)!=main
    owner=Cut(core)
    owner.cancel_event.set()
    try:
        model.render(project,owner)
        raise AssertionError('Missed cancel')
    except InterruptedError:
        pass
    assert not list(core.out.glob('*.mp4'))
    result=core.task('renderMontage',dict(project=project,pid='original'))
    assert result['id'] in core.library
    path=str(core.paths[result['id']])
    meta=json.loads(run([PROBE,'-v','error','-show_streams','-of','json',path]))
    v,a=meta['streams']
    assert (v['width'],v['height'],v['avg_frame_rate'],v['nb_frames'])==(1080,1920,'60/1','180'),v
    assert a['codec_name']=='aac' and abs(float(a['duration'])-3)<.03,a
    samples=array.array('h',run([FF,'-v','error','-i',path,'-vn','-ac','1','-ar','48000','-f','s16le','-']))
    def rms(t):
        seg=samples[round(t*48000):round(t*48000)+2400]
        return int(math.sqrt(sum(x*x for x in seg)/len(seg)))
    levels=[rms(t) for t in (0,.65,1.4,1.6,2.4,2.94)]
    print('music RMS',levels)
    assert max(levels[0],levels[-1])*5<min(levels[1:-1]),levels
    def frame(sec,crop):
        return run([FF,'-v','error','-ss',str(sec),'-i',path,'-vf','crop='+crop+',scale=120:60','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
    diff=lambda a,b:sum(abs(x-y) for x,y in zip(a,b))
    crop='1080:630:0:1060'
    assert diff(frame(.8,crop),frame(1.1,crop))>10000
    crop='180:160:450:1750'
    assert diff(frame(1.4,crop),frame(1.6,crop))>10000
    print('PASS • save, proxy, cancel, export, moving loop, linked text, fades, library')

if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        check(Path(tmp))

