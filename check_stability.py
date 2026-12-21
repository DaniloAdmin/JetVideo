"""Offline regression tests for the stabilization build."""
import sys, tempfile, uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,'source')
from next_core import Core, FF, run, bot
from media_files import fingerprint
from updater import candidate, VERSION

assert candidate(dict(tag_name='v2.0.1',assets=[]), VERSION) is None
assert f'#define AppVersion "{VERSION}"' in Path('installer.iss').read_text('utf8')
def rejected(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('unexpected success')

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp).resolve()
    c=Core(p/'home')
    def task(cmd,**data):return c.task(cmd,dict(pid='original',**data))
    src=p/'10.mp4'
    run([FF,'-v','error','-f','lavfi','-i','testsrc2=duration=3:size=320x180:rate=24','-c:v','libx264','-g','24',str(src)])
    c.ingest([src],'editor','original')
    k=next(iter(c.library))
    trial=c.out/'Проба.mp4'
    trial.write_bytes(src.read_bytes())
    t=c.features.output(trial)
    def split():return task('split',ids=[k],length=1,start=1,template='{part}',fast=True)
    from split_recovery import SplitRecovery
    checkpoint=c.home/'cut.json'
    old=SplitRecovery.create(checkpoint,dict(output=str(c.out),videos=[str(src)]))
    old.prepare()
    previous=checkpoint.read_bytes()
    rejected(lambda:task('split',ids=[k],length=0,start=1,template='{part}',fast=True))
    assert checkpoint.read_bytes()==previous and old.scratch.is_dir()
    with patch('split_recovery.SplitRecovery.prepare',side_effect=OSError('disk')):
        rejected(split)
    assert checkpoint.read_bytes()==previous and old.scratch.is_dir()
    assert split()==3
    assert not old.scratch.exists() and not checkpoint.exists()
    parts=Core(c.home).snapshot()['latestParts']
    assert len(parts)==3 and t['id'] not in parts
    rejected(lambda:task('transfer',ids=parts+[t['id']]))
    assert not c.snapshot()['queue']
    assert task('transfer',ids=parts)==3
    for key in ['legacy',uuid.uuid4().hex,uuid.uuid4().hex]:
        c.auto_edit.save(dict(projectId=key,step=5,project=dict(layers={}),rows=[dict(id=k,name=src.name)],mounted=t,burned=t))
    assert len(Core(c.home).auto_edit.projects())==3
    assert c.auto_edit.load('legacy')['state']['projectId']=='legacy'
    src.write_bytes(b'changed')
    rejected(split)
    rejected(lambda:c.auto_edit.load(key))
    assert c.auto_edit.recover_output(key)==t
    assert len(c.snapshot()['exports'])==4
    scheduled=Path(task('profileFolders')[1])
    scheduled.mkdir(exist_ok=True)
    clip=scheduled/'7.mp4'
    clip.write_bytes(b'original')
    bot.save_json(c.root/'state.json',{'items':{'7':dict(filename=clip.name,sha256=fingerprint(clip))}})
    plan=task('scheduledPreview',ids=['original'])
    clip.write_bytes(b'replaced')
    assert task('clearScheduled',ids=['original'],locations=plan)[0]==0
    assert clip.read_bytes()==b'replaced'
    (c.root/'.env').write_text('BUFFER_API_KEY=mock')
    bot.save_json(c.root/'state.json',dict(items={}))
    c.store.save_channel('original',channel_name='active',org_name='org',channel_id='id',org_id='org')
    c.store.create('Empty')
    with patch('portfolio.watch_profiles') as worker:
        task('watch',all=True,include=['original'])
        assert worker.call_args.args[1]==['original']
    cfg=bot.load_json(c.root/'config.json',{})
    cfg['videos_folder']=str(src)
    bot.save_json(c.root/'config.json',cfg)
    assert any(x['folderError'] for x in c.snapshot()['profiles'])
b=object.__new__(bot.Bot)
b.config={'timezone':'UTC','daily_windows':[dict(start='10:00',end='11:00'),dict(start='11:00',end='12:00')]}
dt=datetime(2099,1,1,10,tzinfo=timezone.utc)
used=set()
with patch('bot.random.randrange',side_effect=[59,0]):
    a=b.next_due(dt,used)
    assert a<b.next_due(a,used)
b.config={'timezone':'Europe/Kyiv','daily_windows':[dict(start='03:15',end='03:30')]}
d=b.next_due(datetime(2030,3,31,tzinfo=timezone.utc),set()).astimezone(b.local_tz())
assert d.hour==3 and 15<=d.minute<30
print('PASS exports, transfer, drafts, moved input, changed scheduled file, partial WATCH, missing folder, updates, schedule')
