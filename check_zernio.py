"""Offline integration test. No credentials, live uploads or real profiles."""
from pathlib import Path
from unittest.mock import patch,Mock
from threading import Thread,Event
import sys,tempfile,time,os
sys.path.insert(0,'source')
from next_core import Core,bot,credential_store,KEYS,postforme

with tempfile.TemporaryDirectory() as t:
    c=Core(Path(t).resolve()/'home')
    def task(cmd,pid='original',**d):
        return c.task(cmd,dict(d,pid=pid))
    records=[]
    results=[]
    sent=Event()
    uid='a'*24
    channel='zernio:'+uid
    posted=[]
    uploaded=[]
    def request(method,url,params,headers,json,**kw):
        if url.startswith('https://zernio.com/api/v1/'):
            assert headers['Authorization']=='Bearer zkey'
            assert not kw['allow_redirects']
            if url.endswith('/accounts'):
                data=dict(accounts=[dict(_id=uid,platform='tiktok',isActive=True,username='@test3')])
            elif url.endswith('/creator-info'):
                data=dict(creator=dict(canPostMore=True),privacyLevels=[dict(value='SELF_ONLY')])
            elif url.endswith('/presign'):
                data=dict(uploadUrl='https://upload.invalid/video',publicUrl='https://cdn.invalid/1')
            elif url.endswith('/posts') and method=='GET':
                assert params['accountId']==uid
                data=dict(posts=posted,pagination=dict(total=len(posted)))
            elif url.endswith('/posts'):
                assert json['tiktokSettings']['privacyLevel']=='SELF_ONLY'
                assert json['tiktokSettings']['contentPreviewConfirmed']
                assert json['platforms'][0]['accountId']==uid
                assert json['scheduledFor'] and json['mediaItems'][0]['url']=='https://cdn.invalid/1'
                row=dict(json,_id='post3',status='scheduled')
                posted.append(row)
                data=dict(post=row)
            else: raise AssertionError(url)
            r=Mock(status_code=200)
            r.json.return_value=data
            return r
        assert headers['Authorization']=='Bearer fakekey' and url.startswith(postforme.BASE)
        if url.endswith('/social-accounts'):
            data=dict(data=[dict(platform='tiktok',status='connected',username='test2',id='a',access_token='secret')],meta=dict(total=1))
        elif url.endswith('/create-upload-url'):
            data=dict(upload_url='https://storage.invalid/put',media_url='https://storage.invalid/result')
        elif url.endswith('/social-post-results'):
            data=dict(data=results,meta=dict(total=len(results)))
        elif method=='POST':
            assert json['social_accounts']==['a'] and json['platform_configurations']['tiktok']['privacy_status']=='private'
            assert json['media'][0]['url']=='https://storage.invalid/result'
            data=dict(json,id='post1',status='scheduled')
            records.append(data)
            sent.set()
        else:
            data=dict(data=records,meta=dict(total=len(records)))
        r=Mock(status_code=200)
        r.json.return_value=data
        return r
    def put(url,data,headers,**kwargs):
        assert 'Authorization' not in headers
        if url=='https://upload.invalid/video':
            uploaded.append(data.read())
            return Mock(status_code=200)
        assert data.read()==b'test2'
        return Mock(status_code=200)
    with patch('requests.request',request),patch('requests.put',put):
        assert task('pfmKey',token='fakekey')==1
        targets=task('targets',buffer='pfm')
        assert 'secret' not in str(targets) and targets[0]['channel_id']=='pfm:a'
        task('profile',name='Buffer',channel='test1',org='demo')
        task('new',buffer='pfm',cid='pfm:a',privacy='private',name='PFM')
        pid=c.store.selected().id
        assert c.snapshot()['cfg']['pfm_privacy']=='private'
        assert 'fakekey' not in str(c.snapshot())
        task('check',pid)
        task('keys',**{k:'https://example.invalid' if k in ('R2_ENDPOINT','R2_PUBLIC_BASE_URL') else 'dummy' for k in KEYS})
        assert task('zernioKey',token='zkey')==1
        assert task('targets',buffer='zernio')[0]['channel_id']==channel
        task('new',buffer='zernio',cid=channel,name='Z')
        zid=c.store.selected().id
        assert 'zkey' not in str(c.snapshot())
        assert task('zernioOptions',zid)['levels'][0][0]=='SELF_ONLY'
        for i,x in enumerate(['original',pid,zid]):
            path=Path(task('profileFolders',x)[0])/'1.mp4'
            path.write_bytes(('test'+str(i+1)).encode())
            os.utime(path,(time.time()-100,)*2)
        c.review.set_enabled(False)
        ok=Event()
        def submit(channel,caption,url,due,thumb):
            assert channel=='b' and url=='https://example.invalid/1'
            ok.set()
            return dict(id='post2',status='scheduled')
        with patch.object(bot.BufferClient,'organizations',return_value=[dict(name='demo',id='org')]), \
             patch.object(bot.BufferClient,'channels',return_value=[dict(id='b',service='tiktok',name='test1')]), \
             patch.object(bot.BufferClient,'posts',return_value=[]), \
             patch.object(bot.BufferClient,'create_video_post',side_effect=submit), \
             patch.object(bot.R2Client,'upload',return_value=('https://example.invalid/1','r2key')) as r2:
            th=Thread(target=lambda:task('watch',all=True),daemon=True)
            th.start()
            try:
                assert sent.wait(5) and ok.wait(5),list(c.lines)[-8:]
                for _ in range(60):
                    if c.review.list(zid):break
                    time.sleep(.05)
                item,=c.review.list(zid)
                assert not uploaded and not posted
                args=dict(id=item.id,caption='demo',date=item.due_at.isoformat())
                try:task('approve',zid,**args)
                except ValueError as exc: assert 'согласие' in str(exc),exc
                else:raise AssertionError
                assert not uploaded
                task('approve',zid,consent=dict(channel=channel,privacy='SELF_ONLY',preview=True,consent=True),**args)
                assert len(posted)==1 and uploaded==[b'test3']
            finally:
                c.stop.set()
                th.join(5)
            assert r2.call_count==1 and not th.is_alive()

        task('fill',zid)
        assert not c.review.list(zid) and len(posted)==1
        folder = Path(task('profileFolders',zid)[0])
        second = folder/'2.mp4'
        third = folder/'3.mp4'
        second.write_bytes(b'fresh second')
        third.write_bytes(b'older third')
        os.utime(third,(time.time()-100,)*2)
        task('fill',zid)
        assert not c.review.list(zid), 'older file overtook the copying part'
        os.utime(second,(time.time()-100,)*2)
        task('fill',zid)
        assert [r.part for r in sorted(c.review.list(zid),key=lambda r:r.due_at)] == [2,3]
        ids = [c.register(f)['id'] for f in (second,third)]
        task('remove',zid,ids=ids,mode='ready')
        assert not c.review.list(zid) and second.exists() and third.exists()
        task('remove',zid,ids=ids[:1],mode='pause')
        task('fill',zid)
        assert [r.part for r in c.review.list(zid)] == [3] and second.exists()
        assert c.snapshot()['queue'][0]['paused']
        task('remove',zid,ids=ids,mode='ready')
        task('fill',zid)
        assert [r.part for r in sorted(c.review.list(zid),key=lambda r:r.due_at)] == [2,3]
        task('remove',zid,ids=ids,mode='archive')
        assert not c.review.list(zid) and (folder/'removed'/'2.mp4').exists()
        print('PASS strict order, reset, pause, resume and archive')
        def state():
            task('sync',zid)
            return bot.load_json(c.store.get(zid).root/'state.json',{})['items']['1']['status']
        assert state()=='scheduled'
        posted[0]['status']='published'
        assert state()=='sending'
        posted[0]['platforms'][0].update(accountId={'_id':uid},status='published')
        assert state()=='sent'
        print('PASS Buffer + PFM + Zernio WATCH, preview and consent, status sync, no duplicate')
        import zernio
        with patch('requests.request',return_value=Mock(status_code=401)):
            try:task('zernioKey',token='badkey')
            except bot.BotError as exc:assert '401' in str(exc) and 'badkey' not in str(exc)
            else:raise AssertionError('bad key accepted')
        client=zernio.Client(credential_store.load_env(c.root/'.env'))
        assert client.key=='zkey'
        with patch.object(client,'request',side_effect=[
            dict(accounts=[dict(_id='b'*24,isActive=False,platform='tiktok',username='old')],pagination=dict(nextCursor='next')),
            dict(accounts=[dict(_id=uid,isActive=True,platform='tiktok',username='@test3')],pagination=dict(nextCursor=None))]):
            assert [a['id'] for a in client.channels()]==[channel]
        for privacy,cid in [('PUBLIC_TO_EVERYONE',channel),('SELF_ONLY','zernio:'+'b'*24)]:
            try:client.authorize(channel,dict(channel=cid,preview=True,consent=True,privacy=privacy))
            except bot.BotError:pass
            else:raise AssertionError('unavailable privacy or wrong account')
        assert not client.confirmation
        with patch.object(zernio.Client,'channels',return_value=[dict(id='zernio:'+'b'*24,name='other')]):
            try:task('zernioKey',token='changed')
            except ValueError:pass
            else:raise AssertionError('new key disconnected an active channel')
        assert credential_store.load_env(c.root/'.env')['ZERNIO_API_KEY']=='zkey'
        print('PASS Zernio API error, key rollback, pagination, channel and privacy checks')
