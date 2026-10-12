"""Small local benchmark for the adapter cache.

This intentionally reports one machine/run measurement only.  It is a
diagnostic aid, not a performance guarantee and is not part of the test suite.
Run from research-ui with: python tests/benchmark_adapter_cache.py
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import data_adapter as adapter


def main():
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        (root / "research-ui").mkdir()
        (root / "market-data" / "catalog").mkdir(parents=True)
        source = root / "bars.csv"
        with source.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["time", "open", "high", "low", "close"])
            writer.writeheader()
            for index in range(1000):
                price = 100 + index / 100
                writer.writerow({"time": f"2026-01-01 00:{index // 60:02d}:{index % 60:02d}",
                                 "open": price, "high": price + 1, "low": price - 1, "close": price + .5})
        (root / "research-ui" / "registered-datasets.json").write_text(json.dumps({"datasets": [{
            "source": "Wind Excel 导出", "symbol": "BENCH", "frequency": "1m",
            "path": source.name, "manifest": "manifest.json"}]}), encoding="utf-8")
        (root / "manifest.json").write_text(json.dumps({"status": "benchmark"}), encoding="utf-8")
        adapter.clear_caches()
        started = time.perf_counter()
        adapter.bars(root, "BENCH", "1m", contract_id="wind:BENCH")
        cold = time.perf_counter() - started
        started = time.perf_counter()
        adapter.bars(root, "BENCH", "1m", contract_id="wind:BENCH")
        warm = time.perf_counter() - started
        print(json.dumps({"cold_seconds": cold, "warm_seconds": warm,
                          "speedup_observed": (cold / warm if warm else None),
                          "scope": "single temporary CSV dataset on this machine/run",
                          "claim": "measurement only; not a general performance guarantee"}, indent=2))


if __name__ == "__main__":
    main()
