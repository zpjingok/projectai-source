#!/usr/bin/env python3
"""逐个数值比较两份 Run 56 结果 JSON（原始 vs 复现），输出差异统计到 compare_<tag>.json。
用法：python -B compare_json.py run56_results_original.json run56_results.json <tag>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def leaves(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from leaves(v, f"{path}[{i}]")
    else:
        yield path, obj


def main() -> None:
    a = json.loads((HERE / sys.argv[1]).read_text(encoding="utf-8"))
    b = json.loads((HERE / sys.argv[2]).read_text(encoding="utf-8"))
    tag = sys.argv[3]
    la, lb = dict(leaves(a)), dict(leaves(b))
    common = sorted(set(la) & set(lb))
    diffs = []
    for p in common:
        x, y = la[p], lb[p]
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool):
            if abs(float(x) - float(y)) > 1e-9:
                diffs.append({"path": p, "original": x, "repro": y, "abs_diff": round(abs(float(x) - float(y)), 4)})
        elif x != y:
            diffs.append({"path": p, "original": x, "repro": y, "abs_diff": None})
    by_section = {}
    for d in diffs:
        sec = d["path"].split("/")[1]
        by_section[sec] = by_section.get(sec, 0) + 1
    numeric = [d for d in diffs if d["abs_diff"] is not None]
    sum_diffs = [d for d in numeric if d["path"].endswith("/sum")]
    out = {
        "leaves_original": len(la),
        "leaves_repro": len(lb),
        "only_in_original": sorted(set(la) - set(lb))[:20],
        "only_in_repro": sorted(set(lb) - set(la))[:20],
        "n_diff": len(diffs),
        "n_diff_by_section": by_section,
        "max_abs_diff_of_R_sums": max((d["abs_diff"] for d in sum_diffs), default=0.0),
        "largest_sum_diffs": sorted(sum_diffs, key=lambda d: -d["abs_diff"])[:12],
        "non_numeric_diffs": [d for d in diffs if d["abs_diff"] is None][:12],
    }
    (HERE / f"compare_{tag}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("leaves_original", "leaves_repro", "n_diff", "n_diff_by_section", "max_abs_diff_of_R_sums")}, ensure_ascii=False))
    for d in out["largest_sum_diffs"][:8]:
        print("  ", d["path"], d["original"], "->", d["repro"])


if __name__ == "__main__":
    main()
