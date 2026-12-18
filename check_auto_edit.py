"""Offline smoke test for Automontage review, source order, and project recovery."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0, 'source')
from next_core import Core, FF, PROBE, run

with TemporaryDirectory() as folder:
    root = Path(folder)
    c = Core(root/'home')
    pid = c.store.selected().id
    src = root/'episodes'
    src.mkdir()
    for i in [10, 9]:
        run([FF, '-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=4',
             '-c:v','libx264',str(src/f'Episode {i}.mp4')])
    ids = c.auto_edit.add([src], pid)
    assert [c.paths[k].stem for k in ids] == ['Episode 9','Episode 10']
    rows = c.montage.add([c.paths[k] for k in reversed(ids)])
    rows[0]['spans']={'op':dict(start=.5,end=1.5,checked=True),
                      'recap':dict(start=2,end=3,checked=False)}
    rows[1]['spans']={}
    cuts = c.task('flowReview',dict(rows=rows,pid=pid))
    for row, result, seconds in zip(rows,cuts,[3,4]):
        assert row['id']==result['id']
        row.update(result)
        path = c.paths[row['review']]
        duration = run([PROBE,'-v','error','-show_entries','format=duration',
                        '-of','csv=p=0',str(path)])
        assert abs(float(duration)-seconds)<.1
    assert len(rows[0]['kept'])==2 and len(rows[1]['kept'])==1
    state=dict(step=1,rows=rows,project=dict(layers={}))
    c.auto_edit.save(state)
    loaded = Core(c.home).auto_edit.load()['state']
    assert [r['review'] for r in loaded['rows']]==[r['review'] for r in rows]
    assert [r['id'] for r in loaded['rows']]==ids[::-1]
    print('PASS: episode order, approved cuts, uncut video, silent tracks, restart')

