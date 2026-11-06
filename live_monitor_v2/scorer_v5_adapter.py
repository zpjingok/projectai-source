"""Read-only V5 access: the backtest owns the sole scorer and resource loader."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
for p in (PROJECT_ROOT, PROJECT_ROOT / "research-ui", PROJECT_ROOT / "e08_backtest"):
    if str(p) not in sys.path: sys.path.insert(0, str(p))

def load_resources(project: Path = PROJECT_ROOT):
    from e08_backtest.dual_engine import load_resources as shared
    return shared(project)

def score_v5(model, candidate, bar_context):
    from e08_backtest.scorer_v5 import score_v5 as shared
    return shared(model, candidate, bar_context)
