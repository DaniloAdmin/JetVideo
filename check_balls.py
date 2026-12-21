from pathlib import Path
from tempfile import TemporaryDirectory
import sys, json
sys.path.insert(0,'source')
from next_core import Core,run,FF,PROBE
from montage import BALL_MODES

with TemporaryDirectory() as tmp:
    core=Core(Path(tmp)/"шарики 'проверка'")
    m=core.montage
    first=core.task('mxBalls',{'pid':'original'})
    data=m.simple('mxBalls',{'previous':first['order']})
    order=data['order']
    assert order[0]!=first['order'][0]
    assert all(BALL_MODES[int(x,16)]!=BALL_MODES[int(y,16)] for x,y in zip(order,order[1:]+order[0]))
    assert all(len(set(order[j:j+15]))==15 for j in range(0,len(order),15))
    assert len(data['media']['ballViews'])==15
    video=Path(tmp)/'test.mp4'
    run([FF,'-v','error','-f','lavfi','-i','color=red:s=320x180:d=14:r=30','-c:v','libx264',str(video)])
    main=m.inspect(video)['id']
    layer=dict(visible=True,x=0,y=0,w=1080,h=608,opacity=100,mute=True,offset=0,panX=50,panY=50,zoom=1)
    layers={k:dict(visible=False) for k in ('title','label','music','bg')}
    layers['main']=layer
    layers['loop']=dict(layer,id=data['media']['id'],ballOrder=order,y=800)
    p=dict(order=['bg','loop','main','title','label','music'],layers=layers,
           clips=[dict(id=main,start=0,end=t,episode='1') for t in (7,6,2)])
    m.save(p)
    other=Core(core.home)
    loaded=other.montage.load('current')
    assert loaded['project']==p and not loaded['missing']
    dst=other.task('renderMontage',dict(project=p,pid='original'))
    path=str(other.paths[dst['id']])
    assert abs(other.info(dst['id'])['duration']-15)<.06
    def pixels(file,t,crop):
        return run([FF,'-v','error','-ss',str(t),'-i',str(file),'-vf',crop+',scale=180:100','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
    for t in (2,7.5,11.8,12.3,13.7,14.8):
        got=pixels(path,t,'crop=1080:608:0:800')
        expected=pixels(m.ball_files()[int(order[int(t//12)],16)],t%12,'setsar=1')
        a=sum(abs(x-y) for x,y in zip(got,expected))/max(sum(expected),1)
        print(t,round(a,3))
        assert len(got)==54000 and a<.55
    print('PASS shuffle, restore, episode boundaries, ball transitions and duration')
