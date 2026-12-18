import sys,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,'source')
from next_core import Core,FF,run
with tempfile.TemporaryDirectory() as td:
    p=Path(td)
    c=Core(p/'home')
    import random
    raw=p/'noise.rgb'
    raw.write_bytes(b''.join(random.Random(i).randbytes(16*9*3) for i in range(8*300)))
    for i in (1,2):
        f=p/f'Test_S01E0{i}.mp4'
        run([FF,'-loglevel','error','-f','rawvideo','-s','16x9','-pix_fmt','rgb24','-r','8','-i',str(raw),'-vf','scale=160:96:flags=neighbor,format=yuv420p,'+('drawbox=x=0:y=0:w=140:h=96:c=black:t=fill' if i==1 else 'drawbox=x=20:y=0:w=140:h=96:c=white:t=fill')+":enable='between(t,0,10)+between(t,70,240)'",'-c:v','libx264','-preset','ultrafast',str(f)])
        c.ingest([f],'editor','original')
    with patch('episode_trim._catalog_intervals',return_value={}),patch('requests.Session.send',side_effect=AssertionError('network disabled')):
        def analyze():return c.task('analyze',dict(ids=list(c.library),pid='original'))
        result=analyze()
        print([r['spans'] for r in result])
        assert len(result)==2
        result[0]['spans']={'op':dict(start=10,end=70,checked=True),'ed':dict(start=240,end=300,checked=True)}
        assert c.task('trim',dict(rows=result[:1],pid='original'))==1
        duration=c.info(c.snapshot()['exports'][0]['id'])['duration']
        assert abs(duration-180)<.2,duration
        assert not any('эталон' in s for s in c.lines),list(c.lines)[-5:]
        result=c.task('analyze',dict(ids=[r['id'] for r in result],pid='original'))
        print('After confirmation',result[1]['spans'],duration)


        for key,expected in [('op',10),('ed',240)]:
            span=result[1]['spans'][key]
            assert abs(span['start']-expected)<.5 and span['checked']
        assert not result[1]['spans'].get('recap',{}).get('checked')
