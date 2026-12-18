# Inspect only the files included in the repository, without exporting their contents.
import json
from pathlib import Path
import subprocess
from source.release_security import inspect_bytes

paths = subprocess.check_output(['git','ls-files','-z']).decode('utf8').split(chr(0))
issues = []
for name in filter(bool, paths):
    issues.extend(inspect_bytes(name,Path(name).read_bytes()))
print(json.dumps({'files':len(paths)-1,'findings':issues}))
raise SystemExit(bool(issues))
