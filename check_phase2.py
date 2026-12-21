import sys,json,tempfile
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parent/'source'))
from next_core import Core
import bot,maintenance,portfolio
from watch_log import parse_watch_event
with tempfile.TemporaryDirectory() as t,patch('subprocess.Popen',side_effect=AssertionError('external process')),patch('socket.socket.connect',side_effect=AssertionError('network')):
    base=Path(t)
    c=Core(base)
    pid=c.store.selected().id
    def run(cmd,**kw):return c.task(cmd,dict(pid=pid,**kw))
    files=[base/f'private-name-{n}.mp4' for n in range(3)]
    for f in files:f.write_bytes(b'private')
    c.ingest(files,'editor',pid)
    a,b,d=list(c.library)
    assert run('forget',id=b) and not run('forget',id=b)
    assert c.snapshot()['canRestoreClip']
    assert run('forget',id=a)
    assert run('restoreClip')==a and run('restoreClip')==b
    assert list(c.library)==[a,b,d] and not c.snapshot()['canRestoreClip']
    assert all(p.read_bytes()==b'private' for p in files)
    with c.jobs:
        try:run('forget',id=a)
        except ValueError:pass
        else:raise AssertionError()
    run('forget',id=d)
    files[-1].write_bytes(b'changed source')
    try:run('restoreClip')
    except ValueError:pass
    else:raise AssertionError()
    assert d not in c.library
    original={'cues':[{'text':'secret text','start':0,'end':1000}]}
    run('draft',id=a,data=original)
    run('draft',id=a,data=original,backup=True)
    run('draft',id=a,data={'cues':[]})
    assert run('draft',id=a)['cues']==[]
    assert run('draft',id=a,backup=True)==original
    assert not run('draft',id=b,backup=True)
    assert run('storage')['free']>0
    maintenance.record(c,'speech',ValueError('TOP_SECRET'))
    maintenance.record(c,'TOP_SECRET')
    report=Path(run('diagnostics')).read_text()
    assert not any(k in report for k in ['TOP_SECRET','private-name','secret text',str(base),'mp4'])
    assert json.loads(report)['recentOperations'][-1][1:]==['speech','ValueError']
    assert parse_watch_event('[23:30:50] Ошибка · R2 HTTP 404').kind=='error'
    sample=object.__new__(bot.Bot)
    sample.root=c.store.get(pid).root
    sample.config={'target_tiktok_channel':'A'}
    sample.provider='Buffer'
    sample.org=sample.channel={'id':'mock'}
    sample.resolve=Mock()
    sample.buffer=Mock(spec=['posts'])
    sample.buffer.posts.return_value=[{'status':k} for k in ['scheduled','sent','sending','draft']]
    with patch.object(bot,'Bot',return_value=sample):
        assert portfolio.run_profiles(c.root,[pid],'queueStatus')=={pid:None}
    assert bot.queue_sample(sample.root,sample.config)['count']==2
    assert not bot.queue_sample(sample.root,dict(sample.config,buffer_id='second'))
    assert not bot.queue_sample(sample.root,dict(sample.config,target_tiktok_channel='B'))
    print('PASS offline data, undo, report, queue')
