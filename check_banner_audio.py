"""Offline regression check for overlay audio, including batch splits and silent media."""
import array
import base64
import math
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent/'source'))
from next_core import Core, FF, PROBE
from video_ad_inserter_core import probe_media


def ff(*args):
    return subprocess.check_output([FF, '-nostdin', '-v', 'error', *map(str, args)], timeout=20)


def synth(file, *tones):
    args = ['-f','lavfi','-i','color=c=red:size=96x96:r=25:duration=3']
    for tone in tones:
        args.extend(['-f','lavfi','-i',f'sine=f={tone}:r=44100:d=3'])
    for i in range(len(tones)+1):
        args.extend(['-map', str(i)])
    ff(*args, '-c:v', 'libx264', '-c:a', 'aac', '-ac', '2', file)


def pcm(file, track=0):
    data = array.array('f')
    data.frombytes(ff('-i',file,'-map',f'0:a:{track}','-ac',1,'-ar',12000,'-f','f32le','-'))
    return data


def level(data, start, hz):
    part = data[round(start*12000):round(start*12000)+1200]
    assert len(part)==1200, (start,len(data))
    omega = math.tau*hz/12000
    return math.hypot(*(sum(v*f(omega*i) for i,v in enumerate(part)) for f in (math.cos,math.sin)))/600


def check(root):
    c=Core(root/'home')
    src,ad,silent,multi=[root/(s+'.mp4') for s in ('source','banner','silent','multi')]
    synth(src,440);synth(ad,970);synth(silent);synth(multi,440,550)
    c.ingest([src,silent,multi],'editor','original')
    keys=[c.register(p)['id'] for p in (src,silent,multi)]
    r=c.features.banner(ad)
    assert r['mediaDuration']==3 and r['hasAudio']
    def entry(t,d=1,media=r):
        return dict(**media,x=0,y=0,width=50,height=50,time=t,duration=d,opacity=1,blue=False)
    def opts(**changes):
        return dict(dict(pid='original',ids=keys[:1],mode='overlay',audio=True,originalVolume=20,
                         bannerVolume=50,fast=False,start=1,length=60,template='test {part}',inserts=[entry(1)]),**changes)
    def export(**changes):
        before=set(c.out.glob('*.mp4'))
        n=c.task('split',opts(**changes))
        paths=sorted(set(c.out.glob('*.mp4'))-before)
        assert n==len(paths)
        return paths
    original=level(pcm(src),.4,440)
    banner=level(pcm(ad),.4,970)
    def verify(file, expected, gain, track=0, hz=440):
        audio=pcm(file,track)
        for t,val in zip((.45,1.4,2.5),(1,expected,1)):
            actual=level(audio,t,hz)/original
            assert abs(actual-val)<.06,(file,t,actual,val)
            actual=level(audio,t,970)/banner
            assert abs(actual-(gain if t==1.4 else 0))<.06,(file,t,actual,gain)
    for val in (20,0,100):
        path,=export(originalVolume=val)
        verify(path,val/100,.5)
        assert abs(probe_media(PROBE,str(path)).duration-3)<.04
    verify(export(audio=False)[0],1,0)
    verify(export(inserts=[entry(1,media=c.features.banner(silent))])[0],1,0)
    # Overlap must lower the original only once, and preserve non-primary audio tracks.
    both,only=export(ids=keys[2:]+[keys[1]],inserts=[entry(.9),entry(1.1)])
    for track,hz in enumerate((440,550)):
        verify(both,.2,1,track,hz)
    a=pcm(only)
    assert level(a,1.4,970)>.8*banner and level(a,.5,970)<.001 and level(a,2.6,970)<.001
    parts=export(length=1.5,inserts=[entry(1,2)],originalVolume=0)
    assert len(parts)==2
    for file in parts:
        a=pcm(file)
        assert abs(len(a)/12000-1.5)<.04 and level(a,.7,440)>.9*original
        assert level(a,1.25,440)<.001 and level(a,1.25,970)>.4*banner
    preview=root/'preview.flac'
    preview.write_bytes(base64.b64decode(c.task('previewBannerAudio',opts(id=keys[0]))))
    a=pcm(preview)
    assert abs(level(a,1,440)/original-.2)<.04 and abs(level(a,1,970)/banner-.5)<.04
    assert level(a,2,440)>.9*original
    for bad in [dict(originalVolume=-1),dict(bannerVolume=200),dict(originalVolume=float('nan'))]:
        try:c.features.apply_banners({},opts(**bad))
        except ValueError:continue
        raise AssertionError('invalid mix accepted')
    print('Overlay audio OK')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder))
