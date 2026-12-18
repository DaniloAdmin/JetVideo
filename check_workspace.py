import sys,tempfile
from pathlib import Path
from datetime import datetime,timezone,timedelta
sys.path.insert(0,'source')
from next_core import Core,run,FF,bot,portfolio
from publication_review import ReviewItem
from media_files import fingerprint
from unittest.mock import patch
with tempfile.TemporaryDirectory() as t:
    p=Path(t)
    c=Core(p/'home')
    pid='original'
    def do(cmd,**args):
        return c.task(cmd,dict(pid=pid,**args))
    assert c.snapshot()['approval']
    do('profile',name='Проект 1',channel='demo',org='org')
    do('settings',caption_templates=['{filename} - {part} {hashtags}'],hashtag_sets=[['#test']])
    do('settings',episode_ranges=[{'from':1,'to':7,'season':1,'episode':4}])
    do('settings',daily_windows=[{'start':'14:05','end':'15:00'}],timezone='Europe/Kyiv',max_queue_posts=8,watch_interval_minutes=5)
    try:do('settings',daily_windows=[{'start':'14:00','end':'13:00'}],timezone='Europe/Kyiv',max_queue_posts=8,watch_interval_minutes=5)
    except ValueError:pass
    else:raise AssertionError('accepted impossible time')
    f=p/'часть 1.mp4'
    run([FF,'-v','error','-f','lavfi','-i','testsrc2=duration=5.1:size=320x180:rate=25','-g','25','-c:v','libx264',str(f)])
    assert c.ingest([f],'queue',pid)==1
    assert c.ingest([f],'queue',pid)==0
    do('new',name='Проект 2',channel='different',org='org')
    assert not c.snapshot()['queue']
    do('select')
    c=Core(p/'home')
    s=c.snapshot()
    assert s['selected']==pid and len(s['profiles'])==2
    assert s['cfg']['daily_windows'][0]['start']=='14:05'
    assert bot.caption_for(s['cfg'],1,f.name)=='часть 1 - 1 #test'
    assert bot.episode_for(s['cfg'],4)==(1,4)
    q=s['queue'][0]
    assert c.thumb(q['id']).stat().st_size
    due=datetime.now(timezone.utc)+timedelta(days=1)
    c.review.stage(ReviewItem('abc',pid,1,f.name,fingerprint(f),'channel','demo','Europe/Kyiv',due,'caption'))
    do('review',id='abc',date=due.isoformat(),caption='Пример #видео')
    assert c.snapshot()['reviews'][0]['caption']=='Пример #видео'
    do('remove',ids=[q['id']])
    assert not c.snapshot()['queue'] and not c.snapshot()['reviews']
    assert f.exists() and (c.root/'ready'/'removed'/f.name).exists()
    c.ingest([f],'editor',pid)
    n=do('split',ids=list(c.library),template='clip {part}',length='2',start=1,fast=True)
    assert n==3,(n,c.lines)
    parts=c.snapshot()['exports']
    assert 1<=c.info(parts[-1]['id'])['duration']<1.3
    assert do('transfer',ids=[r['id'] for r in parts])==3
    assert len(c.snapshot()['queue'])==3
    do('keys',BUFFER_API_KEY='mock-sample',R2_ENDPOINT='https://example.invalid',R2_PUBLIC_BASE_URL='https://example.invalid',R2_ACCESS_KEY_ID='id',R2_SECRET_ACCESS_KEY='secret',R2_BUCKET_NAME='test')
    assert 'mock-sample' not in str(c.snapshot())
    with patch.object(portfolio,'run_profiles',return_value={pid:None}) as mock:
        do('fill')
        mock.assert_called_once_with(c.root,[pid],'fill',require_review=True)
    print('PASS: isolated profiles, saved config, review and archive, thumbnails, fast split with tail, transfer, mock fill')

