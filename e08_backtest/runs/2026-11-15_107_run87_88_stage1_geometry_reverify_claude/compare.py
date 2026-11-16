"""usage: compare.py <orig json> <new json> — list differing JSON paths (elapsed_sec ignored)."""
import json
import sys


def diffs(a, b, p=""):
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k == "elapsed_sec":
                continue
            out += diffs(a.get(k), b.get(k), f"{p}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out += diffs(x, y, f"{p}[{i}]")
    elif a != b:
        out.append(p)
    return out


if __name__ == "__main__":
    a, b = (json.load(open(f, encoding="utf-8")) for f in sys.argv[1:3])
    d = diffs(a, b)
    print(len(d), "diffs")
    for x in d[:40]:
        print(" ", x)
