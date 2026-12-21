"""Pure local regression tests. No media executables, network or accounts."""
from pathlib import Path
from unittest.mock import patch,Mock
import os,sys,tempfile,time
sys.path.insert(0,str(Path(__file__).resolve().parent/'source'))
from next_core import Core
from next_features import guide
from PIL import Image
import covers,bot
from video_splitter import moment_segments

with tempfile.TemporaryDirectory() as temp,patch('subprocess.Popen',side_effect=AssertionError('external process')),patch('socket.socket.connect',side_effect=AssertionError('network')):
    root=Path(temp)
    c=Core(root)
    pid=c.store.selected().id
    def run(cmd,**args):return c.task(cmd,dict(pid=pid,**args))
    def old(p):
        p.write_bytes(b'preview')
        t=time.time()-86400*10
        os.utime(p,(t,t))
        return p
    a=old(c.cache/('a'*64+'.jpg'))
    b=old(c.cache/('b'*64+'-proxy.mp4'))
    d=old(c.cache/('c'*64+'.jpg'))
    old(c.cache/'unrelated.mp4')
    old(c.out/'demo.mp4')
    new=c.cache/('d'*64+'.jpg')
    new.write_bytes(b'new')
    c.register(d)
    stats=run('storage')
    assert stats['count']==2 and stats['exports']==7,stats
    b.write_bytes(b'changed')
    result=run('cacheArchive',token=stats['token'])
    assert result==dict(moved=1,skipped=1) and not a.exists() and b.exists() and d.exists()
    assert (c.cache/'unrelated.mp4').is_file() and (c.out/'demo.mp4').is_file()
    try:run('cacheArchive',token=stats['token'])
    except ValueError:pass
    else:raise AssertionError
    a.write_bytes(b'new copy')
    assert run('cacheRestore',token=run('storage')['token'])['skipped']==1
    assert a.read_bytes()==b'new copy'
    a.unlink()
    assert run('cacheRestore',token=run('storage')['token'])['moved']==1
    assert a.read_bytes()==b'preview'
    source=root/'source.mp4'
    source.write_bytes(b'original')
    row=c.register(source)
    state=dict(step=0,projectId='7'*32,rows=[dict(row,episodeTitle='Series',spans={})],project=dict(layers={}))
    run('flowSave',state=state)
    old(c.cache/(row['id']+'.jpg'))
    assert run('storage')['names']==[a.name]
    project=c.auto_edit.project_path(state['projectId'])
    original=project.read_bytes()
    source.rename(root/'renamed.mp4')
    missing=run('flowRelink',key=state['projectId'])
    assert missing==[dict(id=row['id'],name='source.mp4')]
    c.ingest([root/'renamed.mp4'],'editor',pid)
    new_id=next(iter(c.library))
    k=run('flowRelink',key=state['projectId'],replacements={row['id']:new_id})
    assert project.read_bytes()==original and k!=state['projectId']
    c.montage.info[new_id]=dict(c.library[new_id],kind='video',duration=1)
    copy=run('flowLoad',key=k)['state']
    assert copy['rows'][0]['episodeTitle']=='Series' and copy['rows'][0]['id']==new_id
    project.write_bytes(b'{')
    stats=run('storage')
    assert stats['warning'] and not stats['count']
    tag='f'*64
    (root/'cover-assets').mkdir()
    Image.new('RGB',(2,2)).save(root/'cover-assets'/(tag+'.png'))
    cfg=dict(cover=dict(mode='dynamic',image=tag,template='Part {part}'))
    covers.preflight(root,cfg,[Path('JoJo__37.mp4'),Path('37.mp4')])
    fake=object.__new__(bot.Bot)
    fake.root=root
    fake.ready=root/'ready'
    fake.ready.mkdir()
    for f in ('1.mp4','bad.mp4'):(fake.ready/f).write_bytes(b'clip')
    fake.state=dict(items={})
    fake.config=cfg
    fake.zernio=False
    fake.stop_event=None
    fake.reviews=Mock()
    fake.review_profile_id='test'
    fake.reviews.list.return_value=[]
    fake.reviews.paused.return_value={}
    fake.reviews.enabled.return_value=False
    fake._refresh_queue=Mock(return_value=([],set(),10))
    fake._send_video=Mock(side_effect=AssertionError('send'))
    for mode in ({},{'preview':{}},{'force_review':True}):
        try:fake._fill(**mode)
        except bot.BotError as e:assert 'bad.mp4' in str(e)
        else:raise AssertionError
    fake._send_video.assert_not_called()
    cfg['cover']['template']='Part'
    covers.preflight(root,cfg,[Path('bad.mp4')])
    assert guide('автообложка')[0][0]=='cover-check'
    assert guide('моменты')[0][0]=='moment-context'
    assert moment_segments('movie.mp4',500,[dict(start=1,end=390)],1,'{part}')[0]
    print('PASS cache selection, stale action, restore, protected projects, moved input, cover preflight, help, long scene')
