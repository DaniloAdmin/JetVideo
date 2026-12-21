"""Offline restart simulations. External processes and network must stay off."""
import json,sys,tempfile,threading
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/'source'))
from next_core import Core
from split_recovery import SplitRecovery
import work_recovery
from copy import deepcopy

with tempfile.TemporaryDirectory() as tmp,patch('subprocess.Popen',side_effect=AssertionError('no child process')),patch('socket.socket.connect',side_effect=AssertionError('no network')):
    root=Path(tmp)
    c=Core(root)
    pid=c.store.selected().id
    def task(cmd,**kw):return c.task(cmd,dict(pid=pid,**kw))
    p=root/'1.mp4'
    p.write_bytes(b'fake offline video')
    info=c.register(p)
    id=info['id']
    c.library[id]=info
    info.update(kind='video',duration=190,audio=True)
    c.montage.info[id]=info
    roles=['bg','main','label','music','title','loop']
    layers={k:dict(visible=True,font='Rubik',text='Episode {episode}') for k in roles}
    project=dict(order=roles,layers=layers,clips=[dict(id=id,start=0,end=190,episode='1')])
    def check():
        return task('flowPreflight',ids=[id],project=project)
    assert not check()['errors'],check()
    layers['main']['visible']=False
    assert check()['errors']
    layers['main']['visible']=True
    layers['loop']['id']='missing'
    assert check()['errors']
    del layers['loop']['id']
    project['clips'][0]['end']=200
    assert check()['errors']
    project['clips'][0]['end']=190
    with patch('shutil.disk_usage',return_value=SimpleNamespace(free=12)):
        assert check()['errors']
    layers['label']['text']='{wrong}'
    assert check()['warnings']
    layers['label']['text']='{episode}'
    old=deepcopy(project)
    project['clips'][0]['start']=3
    history=dict(undo=[dict(project=old,pos=9,role='title')],redo=[],pos=5,role='main')
    task('mxSave',project=project,history=history)
    task('mxSave',project=project,history=history)
    key='f'*32
    state=dict(projectId=key,step=2,project=project,rows=[info])
    sample=c.out/'sample.mp4'
    sample.write_bytes(b'preview')
    state['sample']=c.register(sample)
    task('flowSave',state=state)
    task('flowSave',state=state)
    work_recovery.begin(c,'renderMontage',dict(flowKey=key,project=project))
    c=Core(root)
    c.montage.info[id]=info
    assert task('workRecovery')['key']==key
    assert task('mxLoad')['history']==history
    (c.montage.root/'project.json').write_text('{')
    assert task('mxLoad')['backup']
    c.auto_edit.project_path(key).write_text('{')
    saved=task('flowLoad',key=key)
    assert saved['backup'] and saved['state']['sample']==state['sample']
    sample.write_bytes(b'changed sample')
    assert 'sample' not in task('flowLoad',key=key)['state']
    task('flowSave',state=state)
    assert not task('flowLoad',key=key)['backup']
    work_recovery.begin(c,'speech',dict(id=id))
    c=Core(root)
    assert task('restoreSource',id=id)==id
    c.montage.info[id]=info
    # Interruption after the second of three simulated blocks.
    owner=SimpleNamespace(cancel_event=threading.Event())
    calls=[]
    def process(owner,args,*rest):
        calls.append(args[-1])
        if len(calls)==3:raise InterruptedError
        Path(args[-1]).write_bytes(b'complete')
    def run():
        with patch.object(c.montage,'encoder',return_value=None),patch.object(c.montage,'part',return_value=[]),patch.object(c.montage,'process',side_effect=process):
            return c.montage.render(project,owner)
    try:run()
    except InterruptedError:pass
    else:raise AssertionError
    paths=sorted((c.montage.root/'Рендер').glob('*/*.mov'))
    assert len(paths)==2
    paths[1].write_bytes(b'badxxxxx')
    c=Core(root)
    c.register(p)
    c.montage.info[id]=info
    run()
    assert len(calls)==6,calls
    assert sum('Восстановлен готовый блок' in s for s in c.lines)==1
    target=root/'parts'
    target.mkdir()
    split=SplitRecovery.create(root/'cut.json',dict(output=str(target),videos=[str(p)],flowKey=key))
    assert task('workRecovery')['split']['token']==split.data['id']
    try:task('split',resume=True,token='wrong',flowKey=key,length='00:01:00',start=1,template='{part}',fast=False)
    except ValueError as e:assert 'изменилась' in str(e)
    else:raise AssertionError
    assert (root/'cut.json').is_file() and not c.jobs.locked()
    p.write_bytes(b'changed')
    assert check()['errors']
    print('PASS offline preflight, backup, restart, undo persistence, split ownership, damaged block replacement')
