from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from threading import Thread,Event
import tempfile,time,sys
sys.path.insert(0,'source')
from next_core import Core,bot,portfolio
from next_features import guide
with tempfile.TemporaryDirectory() as t:
    root=Path(t).resolve()  # Expand Windows runner short paths just as the folder picker does.
    c=Core(root/'home')
    pid='original'
    def do(cmd,**kw):return c.task(cmd,dict(pid=pid,**kw))
    do('profile',name='test',org='org',channel='alpha')
    p=c.store.create('test2',channel_name='beta',org_name='org')
    do('archive',archive=True,id=p.id)
    assert len(c.snapshot()['archived'])==1
    do('archive',archive=False,id=p.id)
    paths=do('profileFolders')
    d=root/'drop'
    d.mkdir()
    c.chosen.add(d)
    do('saveFolders',paths=[str(d)]+paths[1:])
    vid=d/'42.mp4'
    vid.write_bytes(b'demo')
    f=c.snapshot()['queue'][0]
    scheduled=Path(paths[1])/'only-test.mp4'
    scheduled.write_bytes(b'test')
    from media_files import fingerprint
    original_state=(c.root/'state.json').read_bytes()
    bot.save_json(c.root/'state.json',{'items':{'42':dict(filename=scheduled.name,sha256=fingerprint(scheduled))}})
    other=scheduled.with_name('other.mp4')
    other.write_bytes(b'keep')
    dest=do('scheduledPreview',all=True,ids=[pid,p.id])
    assert do('clearScheduled',all=True,ids=[pid,p.id],locations=dest)==(1,[])
    assert other.is_file() and (scheduled.parent/'removed'/scheduled.name).read_bytes()==b'test'
    (c.root/'state.json').write_bytes(original_state)
    assert vid.is_file() and not scheduled.exists()
    (c.root/'.env').write_text('BUFFER_API_KEY=local-only\n')
    seen=set()
    class Dummy:
        def __init__(self,root,**kwargs):
            self.channel={'id':kwargs['profile_id']}
            self.config={}
        def resolve(self):pass
        def fill(self):seen.add(self.channel['id'])
    with patch.object(bot,'Bot',Dummy),patch.object(portfolio,'_approve_pending') as approve:
        th=Thread(target=lambda:do('watch',all=True),daemon=True)
        th.start()
        try:
            for _ in range(50):
                if len(seen)==2:break
                time.sleep(.1)
            assert len(seen)==2,seen
            do('approve',id='test-id',caption='test',date=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
            assert approve.call_count==1
            do('remove',ids=[f['id']])
            assert not vid.exists()
            assert c.watching
        finally:
            do('stop')
            th.join(4)
        assert not th.is_alive() and not c.watching
    for question,topic in [('как выложить видео','first-publication'),('как написать хештеги','captions-and-tags'),('как взять ключ R2','r2-credentials'),('как включить автозапуск','background'),('как убрать опенинг','intro')]:
        assert guide(question)[0][0]==topic
    assert guide('как сварить борщ')==[]
    print('PASS: local help, folders, archive, isolated multi WATCH, approvals, removal')

