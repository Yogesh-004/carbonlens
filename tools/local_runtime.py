"""Run a module with optional offline dependency paths from a local config.

Normal installations should use python -m MODULE directly.
"""
import json
import runpy
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
config = root / '.runtime-paths.json'
if config.exists():
    sys.path[:0] = [str(root), *json.loads(config.read_text())]
else:
    sys.path.insert(0, str(root))
module = sys.argv.pop(1)
sys.argv[0] = module
runpy.run_module(module, run_name='__main__', alter_sys=True)
