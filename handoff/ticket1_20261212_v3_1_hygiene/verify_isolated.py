"""Run hygiene checks against frozen owning modules without altering concurrent work."""
import importlib
import json
from pathlib import Path
import subprocess
import sys
import types

ROOT = Path(__file__).resolve().parents[2]
BASE = '0a216b761bf77b388338055b3d0867f67a8fd5fc'
sys.path.insert(0, str(ROOT))
PACKAGE = 'quant_lib.self_learner.phase3_atlas'


def install_baseline():
    parent = importlib.import_module(PACKAGE)
    for name in ('seed_fast_query', 'hinged_tube_memory', 'hinged_tube_render', 'hinged_tube_review'):
        fullname = PACKAGE + '.' + name
        module = types.ModuleType(fullname)
        module.__file__ = str(ROOT/'quant_lib/self_learner/phase3_atlas'/f'{name}.py')
        module.__package__ = PACKAGE
        sys.modules[fullname] = module
        setattr(parent, name, module)
        rel = str(Path(module.__file__).relative_to(ROOT))
        source = subprocess.check_output(['git', 'show', f'{BASE}:{rel}'], cwd=ROOT, text=True)
        exec(compile(source, module.__file__, 'exec'), module.__dict__)


if __name__ == '__main__':
    install_baseline()
    if sys.argv[1] == 'tests':
        import unittest
        sys.argv = ['unittest', *sys.argv[2:]]
        unittest.main(module=None)
    elif sys.argv[1] == 'cli':
        from quant_lib.self_learner.phase3_atlas import hinged_tube_cli
        sys.argv = ['hinged_tube_cli', *sys.argv[2:]]
        hinged_tube_cli.main()
    elif sys.argv[1] == 'forensics':
        import near_miss_forensics
        near_miss_forensics.main()
