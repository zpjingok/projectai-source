import datetime as dt, json, sys
from pathlib import Path
sys.dont_write_bytecode = True
ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter
import e08_backtest.core_v1 as core

SD = ROOT / "strategy-research-v2/STR-V2-0015_行情演变研究_NiceTrend/系统记录/samples"
f = lambda t: dt.datetime.fromtimestamp(int(t), dt.timezone.utc).strftime("%m-%d %H:%M")
SYM = "KQ.i@DCE.lh"
for sid, fast, slow, step in (("S-0377", 20, 35, 1), ("S-0379", 20, 35, 2), ("S-0381", 5, 10, 1)):
    S = json.loads((SD / f"{sid}.json").read_text(encoding="utf-8"))
    tf = S["timeframe"]
    print(f"\n===== {sid} {tf} pair MA{fast}/MA{slow}  narrative: {S['narrative']!r}")
    for seg in S["ma_segments"]:
        print("  seg MA%s %s ~ %s role=%s note=%r" % (seg["period"], f(seg["start_time"]), f(seg["end_time"]), seg.get("annotation_role"), seg.get("note")))
    pbs = [p["time"] for p in S["pullback_end_points"]]
    print("  pullback_end:", [f(t) for t in pbs], " entry box:", S.get("entry_candles") and (f(S["entry_candles"]["start_time"]), S["entry_candles"]["low"], S["entry_candles"]["high"]))
    raw = data_adapter.bars(ROOT, SYM, tf, limit=200000, contract_id=f"tianqin:{SYM}", copy_result=False)["bars"]
    bb = [b for b in raw if b.get("is_complete", True)]
    p = core.prepare_series(bb, include_long_mas=True)
    M, A, C = p["M"], p["A"], p["C"]
    t0 = min(s["start_time"] for s in S["ma_segments"]); t1 = max(s["end_time"] for s in S["ma_segments"])
    idx = [i for i, b in enumerate(bb) if t0 <= int(b["time"]) <= t1]
    print(f"  bars in window {len(idx)}; last bar in data {f(bb[-1]['time'])}")
    print("  time        |     C | MA%-2d    MA%-2d   | sF     sS     accS  | spread | tailS  | C-MAf" % (fast, slow))
    for n, i in enumerate(idx):
        a = A[i] or 1
        sF = (M[fast][i] - M[fast][i - 1]) / a
        sS = (M[slow][i] - M[slow][i - 1]) / a
        sS3 = (M[slow][i - 3] - M[slow][i - 4]) / a
        # drop-off: close leaving slow window next bar vs current close (in ATR): negative = tailwind for long
        tail = (C[i + 1 - slow] - C[i]) / a
        tag = " <PB" if int(bb[i]["time"]) in pbs else ""
        if n % step == 0 or tag:
            print("  %s | %6.0f | %7.1f %7.1f | %+.3f %+.3f %+.3f | %+6.2f | %+6.2f | %+.2f%s" % (
                f(bb[i]["time"]), C[i], M[fast][i], M[slow][i], sF, sS, sS - sS3, (M[fast][i] - M[slow][i]) / a, tail, (C[i] - M[fast][i]) / a, tag))
