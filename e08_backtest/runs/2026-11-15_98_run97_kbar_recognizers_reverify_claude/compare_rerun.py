"""Compare my re-run of the byte-copied Run 97 self-check with antigravity's JSON (Claude, Run 98)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
RUN97 = next(OUT.parent.glob("2026-11-15_97_*"))


def diffs(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                yield f"{path}/{k}: only in one side"
            else:
                yield from diffs(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield f"{path}: list length {len(a)} vs {len(b)}"
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                yield from diffs(x, y, f"{path}[{i}]")
    elif a != b:
        yield f"{path}: {a!r} vs {b!r}"


def main() -> None:
    theirs = json.loads((RUN97 / "self_check_results.json").read_text())
    mine = json.loads((OUT / "self_check_results.json").read_text())
    d = list(diffs(theirs, mine))
    scripts = {}
    for name in ("s_kbar_recognizers.py", "self_check_recognizers.py", "build_report.py"):
        h1 = hashlib.sha256((RUN97 / name).read_bytes()).hexdigest()
        h2 = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
        scripts[name] = {"sha256": h1, "copy_matches": h1 == h2}
    out = {
        "run_id": 98,
        "scripts": scripts,
        "their_json_sha256": hashlib.sha256((RUN97 / "self_check_results.json").read_bytes()).hexdigest(),
        "my_json_sha256": hashlib.sha256((OUT / "self_check_results.json").read_bytes()).hexdigest(),
        "value_differences": len(d),
        "first_differences": d[:20],
    }
    (OUT / "compare_rerun.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
