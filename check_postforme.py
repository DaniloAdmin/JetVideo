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
    def request(method,url,params,headers,json,**kw):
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
        assert 'Authorization' not in headers and data.read()==b'test2'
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
        for i,x in enumerate(['original',pid]):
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
            finally:
                c.stop.set()
                th.join(5)
            assert r2.call_count==1 and not th.is_alive()
        task('fill',pid)
        assert len(records)==1
        records[0]['status']='processed'
        def state():
            task('sync',pid)
            return bot.load_json(c.store.get(pid).root/'state.json',{})['items']['1']['status']
        results.append(dict(social_account_id='other',post_id='post1',success=True))
        assert state()=='sending'
        results.append(dict(social_account_id='a',post_id='post1',success=True))
        assert state()=='sent'
        print('PASS mixed WATCH, isolated uploads, key protection, profile binding, pending and published, no duplicates')


        denied=Mock(status_code=401)
        with patch('requests.request',return_value=denied):
            try:task('pfmKey',token='invalid')
            except bot.BotError as err:assert '401' in str(err) and 'invalid' not in str(err)
            else:raise AssertionError
            assert credential_store.load_env(c.root/'.env')['POSTFORME_API_KEY']=='fakekey'
            event=Event()
            with patch.object(bot.BufferClient,'organizations',return_value=[dict(name='demo',id='org')]),patch.object(bot.BufferClient,'channels',return_value=[dict(id='b',service='tiktok',name='test1')]),patch.object(bot.BufferClient,'posts',side_effect=lambda *a:(event.set() or [])):
                th=Thread(target=lambda:task('watch',all=True),daemon=True)
                th.start()
                try:
                    assert event.wait(5)
                    for _ in range(40):
                        if any('401' in line for line in c.lines):break
                        time.sleep(.1)
                    assert any('401' in line for line in c.lines)
                finally:
                    c.stop.set()
                    th.join(5)
        c.review.set_enabled(True)
        path=Path(task('profileFolders',pid)[0])/'2.mp4'
        path.write_bytes(b'test2')
        os.utime(path,(time.time()-100,)*2)
        with patch('postforme.Client.upload',side_effect=AssertionError('No upload before approval')):
            path.write_bytes(b'new')
            os.utime(path,(time.time()-100,)*2)
            task('fill',pid)
            item,=c.review.list(pid)
            assert item.channel_id=='pfm:a'
        with patch('postforme.Client.upload',return_value=('https://storage.invalid/new','')),patch('postforme.Client.create_video_post',return_value=dict(id='pfm:approved',status='scheduled')):
            task('approve',pid,id=item.id,caption='Approved',date=item.due_at.isoformat())
        assert not c.review.list(pid)
        import tiktok_buffer
        account=tiktok_buffer.BufferAccount('org','demo','bid','test2','test2')
        with patch.object(tiktok_buffer,'list_buffer_accounts',return_value=[account]):
            try:task('profile',pid,name='pfm',channel='test2',org='demo',buffer='main')
            except Exception as ex:assert 'очередь' in str(ex)
            else:raise AssertionError
        print('PASS invalid key rollback, mixed WATCH error isolation, approval, switching guard')
        with patch.object(tiktok_buffer,"list_buffer_accounts",return_value=[account]):
            records.append(dict(id='approved',social_accounts=['a'],status='processed'))
            results.append(dict(post_id='approved',social_account_id='a',success=True))
            task('sync',pid)
            task('profile',pid,name='pfm',channel='test2',org='demo',buffer='main')
            assert c.snapshot()['cfg']['target_tiktok_channel_id']=='bid'
            with patch.object(bot.BufferClient,'organizations',return_value=[dict(name='demo',id='org')]),patch.object(bot.BufferClient,'channels',return_value=[dict(id='bid',service='tiktok',name='test2')]),patch.object(bot.BufferClient,'posts',return_value=[]):
                task('fill',pid)
            task('profile',pid,name='pfm',channel='test2',org='Post for Me',buffer='pfm',cid='pfm:a',privacy='private')
            task('fill',pid)
            assert len(records)==2
        print('PASS switching back and forth with sent history')
