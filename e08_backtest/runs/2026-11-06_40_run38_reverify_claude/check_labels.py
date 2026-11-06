"""Bar-time labelling check: is `time` the bucket start? Print one night+day session for p 60m/15m/120m/30m."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter

for tf in ("120m", "60m", "30m", "15m"):
    bars = data_adapter.bars(ROOT, "KQ.i@DCE.p", tf, contract_id="tianqin:KQ.i@DCE.p", copy_result=False)["bars"]
    tail = [b["source_time"][5:16] for b in bars[-40:]]
    print(tf, " ".join(tail[-24:]))
