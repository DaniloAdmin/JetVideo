import io, hashlib, tempfile, sys, zipfile, threading
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,'source')
import updater as u
from next_app import Bridge

def archive(name):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        z.writestr(u.EXE_NAME,b'updated')
        z.writestr(name,b'loop')
    return b.getvalue()
def info(data):
    return dict(size=len(data),digest=hashlib.sha256(data).hexdigest())
raw=archive('tools/balls/01.mp4')
a=dict(name=u.filename('2.0.1'),size=len(raw),digest='sha256:'+info(raw)['digest'])
release=dict(tag_name='v2.0.1',assets=[a])
assert u.candidate(release,'2.0.1-dev')['version']=='2.0.1'
assert u.candidate(release,'2.0.1') is None
assert u.candidate(release,'2.0.10') is None
assert u.candidate(dict(release,prerelease=True),'2.0.0') is None
assert u.candidate(dict(release,assets=[]),'2.0.0')['manual']
assert u.version('2.10.0') > u.version('2.9.9')
tampered = (raw[:-1], raw[:-1]+b'?')
for other in (*tampered, archive('../test'), archive('JetVideo Data/config.json')):
    with tempfile.TemporaryDirectory() as d:
        try:u.unpack(io.BytesIO(other),info(raw if other in tampered else other),Path(d),lambda n:None)
        except ValueError:pass
        else:raise AssertionError('unsafe package accepted')
with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve()
    exe=root/u.EXE_NAME
    exe.write_bytes(b'old')
    loop=root/'tools/balls/01.mp4'
    loop.parent.mkdir(parents=True)
    loop.write_bytes(b'old loop')
    config=root/'JetVideo Data/config.json'
    config.parent.mkdir()
    config.write_bytes(b'settings')
    model=root/'tools/whisper.bin'
    model.write_bytes(b'model')
    stage=root/'staging'
    stage.mkdir()
    u.unpack(io.BytesIO(raw),info(raw),stage,lambda n:None)
    orig=u.os.replace
    def fail(src,dst):
        if dst==exe:raise OSError('test failure')
        orig(src,dst)
    with patch.object(u.os,'replace',fail):
        try:u.replace_files(root,stage)
        except OSError:pass
        else:raise AssertionError()
    assert exe.read_bytes()==b'old' and loop.read_bytes()==b'old loop'
    stage=root/'second'
    stage.mkdir()
    u.unpack(io.BytesIO(raw),info(raw),stage,lambda n:None)
    u.replace_files(root,stage)
    assert exe.read_bytes()==b'updated' and loop.read_bytes()==b'loop'
    assert config.read_bytes()==b'settings' and model.read_bytes()==b'model'
    class Core:
        jobs=threading.Lock()
        watching=['test']
        cut=None
        def log(self,msg):pass
    bridge=Bridge(Core())
    bridge._updates.stage=stage
    assert 'error' in bridge.call('updateInstall',{})
    Core.watching=[]
    with Core.jobs:assert 'error' in bridge.call('updateInstall',{})
print('OK: versions, archive validation, rollback, replacement, settings, models, WATCH and busy guards')

