"""Copy installed, compatible runtime distributions into this project venv.

Used only when registry access is unavailable. Never modifies the source installs.
The active interpreter/import paths must already have passed runtime smoke tests.
"""
from importlib import metadata
from pathlib import Path
import json
import shutil
import sys
from packaging.requirements import Requirement

root = Path(__file__).resolve().parent.parent
target = root/'.venv/Lib/site-packages'
assert Path(sys.prefix).resolve() == (root/'.venv').resolve(), 'Run with the project virtual environment.'
queue = ['fastapi','uvicorn','sqlalchemy','pydantic','python-dotenv','python-multipart','pytest',
         'httpx','pandas','numpy','scipy','joblib','reportlab','pypdf','pypdfium2','opencv-python','pillow']
copied = {}
while queue:
    name = queue.pop(0).lower().replace('_','-')
    if name in copied: continue
    try: distribution=metadata.distribution(name)
    except metadata.PackageNotFoundError:
        copied[name]={'status':'unavailable'}
        continue
    source = Path(distribution.locate_file('')).resolve()
    copied[name]={'version':distribution.version,'status':'copied'}
    for item in distribution.files or []:
        relative=Path(str(item))
        if relative.is_absolute() or '..' in relative.parts or relative.suffix=='.pyc': continue
        original=(source/relative).resolve()
        destination=(target/relative).resolve()
        if not original.is_relative_to(source) or not destination.is_relative_to(target.resolve()): continue
        if original==destination or not original.is_file(): continue
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(original,destination)
    for raw in distribution.requires or []:
        requirement=Requirement(raw)
        if requirement.marker is None or requirement.marker.evaluate({'extra':''}): queue.append(requirement.name)
(root/'.venv/offline-install.json').write_text(json.dumps(copied,indent=2))
print(json.dumps(copied,indent=2))
