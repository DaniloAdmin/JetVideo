# CI entry point for the repository's standalone EXE test.
from pathlib import Path
import sys
import json
import tempfile
from next_app import Core, BASE, launch, exclusive_workspace
from next_features import guide


def smoke(report):
    report.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        core = Core(Path(tmp)/'empty')
        state = core.snapshot()
        assert not state['library'] and not state['watch']
        assert guide('автомонтаж')[0][0] == 'auto-edit'
        assert (Path(__file__).parent/'web'/'index.html').is_file()
        report.write_text(json.dumps(dict(ok=True, profiles=len(state['profiles']))), 'utf-8')


if __name__ == '__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--smoke-test':
        smoke(Path(sys.argv[2]))
    elif sys.argv[1:]==['--apply-update'] and getattr(sys,'frozen',False):
        import updater
        updater.apply()
    else:
        home = BASE/'JetVideo Data'
        with exclusive_workspace(home/'next-instance'):
            launch(Core(home))
