"""How long does each macro bar really span? Compare time + tf_sec with the true end of its contents."""
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(sys.argv[1])
sys.path.insert(0, str(ROOT / "research-ui"))
import data_adapter  # noqa: E402

SYM = sys.argv[2] if len(sys.argv) > 2 else "KQ.i@DCE.p"
SEC = {"60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400, "2d": 172800, "4d": 345600, "5d": 432000, "8d": 691200, "20d": 1728000}


def load(tf):
    rows = data_adapter.bars(ROOT, SYM, tf, contract_id=f"tianqin:{SYM}", copy_result=False)["bars"]
    return [b for b in rows if b.get("is_complete", True)]


def wall(ts):
    return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %a %H:%M")


fine = {"240m": "60m", "120m": "60m", "1d": "60m", "2d": "1d", "4d": "1d", "5d": "1d", "8d": "1d", "20d": "1d"}
for tf, ftf in fine.items():
    big = load(tf)
    small = load(ftf)
    s_times = [b["time"] for b in small]
    s_sec = SEC[ftf]
    late = []  # true content end minus assumed close (time + sec), in hours
    for k in range(len(big) - 1):
        t0, t1 = big[k]["time"], big[k + 1]["time"]
        inside = [t for t in s_times if t0 <= t < t1]
        if not inside:
            continue
        true_end = inside[-1] + s_sec  # close of the last finer bar contained in this big bar
        assumed = t0 + SEC[tf]
        late.append((true_end - assumed) / 3600.0)
    if not late:
        print(tf, "no overlap with", ftf)
        continue
    pos = [x for x in late if x > 1e-9]
    print(f"{SYM} {tf:4s} vs {ftf}: bars={len(late)}  assumed-close-too-early in {len(pos)} bars "
          f"({100*len(pos)/len(late):.0f}%)  median_late_h={sorted(late)[len(late)//2]:+.1f}  max_late_h={max(late):+.1f}")
    if tf in ("240m", "2d", "20d"):
        for b in big[-4:-1]:
            print("     ", tf, "open", wall(b["time"]), "| assumed close", wall(b["time"] + SEC[tf]))
    starts = Counter(datetime.fromtimestamp(int(b["time"]), timezone.utc).strftime("%H:%M") for b in big[-200:])
    print("      start clock times (last 200):", dict(starts.most_common(6)))
