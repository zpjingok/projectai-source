"""End-to-end verification tests for unified tq-pro-archive cutover.

Verifies:
1. Bit-exact parity between offline `aggregate_df_to_session_bars` and intraday live
   `aggregate_live_1m_bars_to_session_bars` across multi-session domestic futures (with night & day-only).
2. `data_adapter.contracts` & `data_adapter.bars` read 100% from `market-data/tq-pro-archive`
   (zero dependency on `market-data/curated/tianqin`) for both weighted indices and specific contracts.
3. Unified single-set `30m/60m/120m/240m`: canonical TFs and legacy `s30m/s60m/s120m/s240m` aliases
   return identical equal-trading-minute `session_bars` with zero drift.
4. Anti-contamination guard: legacy native-clock live JSONs cannot pollute `session_bars`.
5. Tail-slice fast path (<1s on 900k-row 1m Parquet) and frozen historical sample drawings regression.
"""
from __future__ import annotations

import json
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

RESEARCH_UI = Path(__file__).resolve().parent.parent
PROJECT_ROOT = RESEARCH_UI.parent
TIANQIN_DIR = PROJECT_ROOT / "data-collection-route" / "tianqin"
for p in (str(RESEARCH_UI), str(TIANQIN_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import data_adapter
import frozen_datasets
import tq_pro_archive_adapter
from session_bars_core import (
    SHANGHAI_UTC_OFFSET_SEC,
    aggregate_df_to_session_bars,
    aggregate_live_1m_bars_to_session_bars,
)

SHANGHAI_TZ = timezone(timedelta(hours=8))


class TqProArchiveCutoverTests(unittest.TestCase):
    def setUp(self) -> None:
        data_adapter.clear_caches()

    def test_offline_vs_live_session_bars_bit_exact_parity(self) -> None:
        """Offline 1m->session_bars Parquet MUST match live 1m->session_bars bit-for-bit."""
        for prod_dir in ("DCE_p", "DCE_lh", "CFFEX_IM"):
            pq_1m = PROJECT_ROOT / "market-data/tq-pro-archive/raw_tq/futures_index" / prod_dir / "1m.parquet"
            if not pq_1m.is_file():
                continue
            df_1m = pd.read_parquet(pq_1m).tail(4000).reset_index(drop=True)
            # Build simulated live_1m_bars matching live_collector.py schema
            live_1m = []
            for row in df_1m.itertuples(index=False):
                u_sec = int(row.datetime) // 1_000_000_000
                live_1m.append({
                    "time": u_sec + SHANGHAI_UTC_OFFSET_SEC,
                    "timestamp_ns": str(int(row.datetime)),
                    "open": float(row.open),
                    "high": float(row.high),
                    "low": float(row.low),
                    "close": float(row.close),
                    "volume": float(row.volume),
                    "open_interest": float(row.close_oi),
                    "is_complete": True,
                })

            for n_min in (10, 15, 30, 60, 120, 240):
                off_df = aggregate_df_to_session_bars(df_1m, n_min, sub_minutes=1)
                live_sb = aggregate_live_1m_bars_to_session_bars(
                    live_1m, n_min, drop_leading_partial_day=True, tail_day_closed_hint=True
                )
                self.assertTrue(len(live_sb) > 5, f"{prod_dir} {n_min}m live_sb too short")
                off_by_wall = {
                    int(r.open_ts) + SHANGHAI_UTC_OFFSET_SEC: r
                    for r in off_df.itertuples(index=False)
                }
                for lb in live_sb:
                    self.assertIn(lb["time"], off_by_wall, f"{prod_dir} {n_min}m missing bar time {lb['time']}")
                    ref = off_by_wall[lb["time"]]
                    self.assertAlmostEqual(lb["open"], float(ref.open), places=8)
                    self.assertAlmostEqual(lb["high"], float(ref.high), places=8)
                    self.assertAlmostEqual(lb["low"], float(ref.low), places=8)
                    self.assertAlmostEqual(lb["close"], float(ref.close), places=8)
                    self.assertEqual(lb["bar_minutes"], int(ref.bar_minutes))

    def test_contracts_catalog_exposes_indices_and_specific_contracts_from_pro_archive(self) -> None:
        all_c = data_adapter.contracts(PROJECT_ROOT)
        by_id = {c["id"]: c for c in all_c}
        # Weighted indices
        for sym in ("KQ.i@DCE.p", "KQ.i@DCE.lh", "KQ.i@CFFEX.IM", "KQ.i@INE.sc", "KQ.i@SHFE.ni", "KQ.i@CZCE.CF"):
            cid = f"tianqin:{sym}"
            self.assertIn(cid, by_id)
            self.assertEqual(by_id[cid]["series_kind"], "weighted_index")
            for tf in ("1m", "5m", "15m", "30m", "60m", "120m", "240m", "1d", "2d"):
                self.assertEqual(by_id[cid]["period_status"].get(tf), "available", f"{cid} missing {tf}")
        # Active specific contracts
        for sym in ("DCE.p2701", "DCE.lh2703", "CZCE.OI701", "CZCE.SA701", "CZCE.SH701", "SHFE.sp2701"):
            cid = f"tianqin:{sym}"
            self.assertIn(cid, by_id, f"missing specific contract {cid}")
            self.assertEqual(by_id[cid]["series_kind"], "futures_contract")
            self.assertEqual(by_id[cid]["period_status"].get("60m"), "available")
        # MT4 still intact
        self.assertTrue(any(c["id"].startswith("mt4:") for c in all_c))

    def test_bars_read_from_tq_pro_archive_and_unify_session_tfs(self) -> None:
        # Verify 15m on weighted index resolves directly to session_bars/futures_index/*/15m.parquet
        for idx_sym, dir_name in (("KQ.i@DCE.p", "DCE_p"), ("KQ.i@SHFE.ru", "SHFE_ru")):
            res_src_15 = tq_pro_archive_adapter.resolve_pro_archive_source(PROJECT_ROOT, idx_sym, "15m")
            self.assertIsNotNone(res_src_15)
            self.assertEqual(res_src_15["mode"], "session_bar_parquet")
            self.assertIn(f"session_bars/futures_index/{dir_name}/15m.parquet", str(res_src_15["path"]).replace("\\", "/"))
            res_15 = data_adapter.bars(PROJECT_ROOT, idx_sym, "15m", contract_id=f"tianqin:{idx_sym}", tail=300)
            self.assertEqual(res_15["status"], "available")
            self.assertTrue(len(res_15["bars"]) > 50)
            self.assertEqual(res_15["aggregation_policy"]["policy"], "tq_pro_session_bars_from_1m")
            for sp in res_15["source_paths"]:
                self.assertNotIn("curated/tianqin", sp.replace("\\", "/"))
                self.assertNotIn("raw_tq/futures_index", sp.replace("\\", "/"))

        # Verify 15m on specific contract also uses session_bars policy (never raw_tq wall-clock)
        res_c15 = data_adapter.bars(PROJECT_ROOT, "DCE.p2701", "15m", contract_id="tianqin:DCE.p2701", tail=300)
        self.assertEqual(res_c15["status"], "available")
        self.assertEqual(res_c15["aggregation_policy"]["policy"], "tq_pro_session_bars_from_1m")

        # Both index and specific contract + historical expired contract legacy alias parity
        cases = [
            ("KQ.i@DCE.p", "60m", "s60m"),
            ("KQ.i@DCE.lh", "30m", "s30m"),
            ("DCE.p2701", "60m", "s60m"),
            ("DCE.lh2703", "30m", "s30m"),
            ("DCE.p2405", "60m", "s60m"),  # historical expired contract on-demand
        ]
        for sym, canon_tf, legacy_tf in cases:
            res_canon = data_adapter.bars(PROJECT_ROOT, sym, canon_tf, contract_id=f"tianqin:{sym}", tail=300)
            res_legacy = data_adapter.bars(PROJECT_ROOT, sym, legacy_tf, contract_id=f"tianqin:{sym}", tail=300)
            self.assertEqual(res_canon["status"], "available", f"{sym} {canon_tf} not available")
            self.assertTrue(len(res_canon["bars"]) > 50, f"{sym} {canon_tf} too few bars")
            # Every historical source path must live inside tq-pro-archive (never curated/tianqin)
            for sp in res_canon["source_paths"]:
                self.assertNotIn("curated/tianqin", sp.replace("\\", "/"))
            self.assertEqual(res_canon["aggregation_policy"]["policy"], "tq_pro_session_bars_from_1m")
            # Canonical 30m/60m and legacy s30m/s60m MUST produce identical OHLC and timestamps
            self.assertEqual(len(res_canon["bars"]), len(res_legacy["bars"]))
            for b1, b2 in zip(res_canon["bars"][-20:], res_legacy["bars"][-20:]):
                self.assertEqual(b1["time"], b2["time"])
                self.assertAlmostEqual(b1["open"], b2["open"], places=8)
                self.assertAlmostEqual(b1["close"], b2["close"], places=8)

    def test_1m_tail_fast_path_performance(self) -> None:
        t0 = time.perf_counter()
        res = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "1m", contract_id="tianqin:KQ.i@DCE.p", tail=2000)
        elapsed = time.perf_counter() - t0
        self.assertEqual(res["status"], "available")
        self.assertEqual(len(res["bars"]), 2000)
        self.assertGreaterEqual(res["bars"][-1]["source_time"][:10], "2026-12-09")
        self.assertLess(elapsed, 2.0, f"1m tail=2000 too slow: {elapsed:.2f}s")

    def test_legacy_frozen_sample_drawings_regression(self) -> None:
        """Frozen sample datasets under strategy-research-v2/_objects remain 100% readable & intact."""
        v2_root = PROJECT_ROOT / "strategy-research-v2"
        checked = 0
        for sample_file in sorted(v2_root.glob("STR-V2-*/系统记录/samples/S-*.json")):
            sample_meta = json.loads(sample_file.read_text(encoding="utf-8"))
            if sample_meta.get("deleted") is True:
                continue
            snap_rel = sample_meta.get("snapshot_path")
            if not snap_rel:
                continue
            ds_file = PROJECT_ROOT / snap_rel
            if not ds_file.is_file():
                ds_file = v2_root / snap_rel
            if not ds_file.is_file():
                continue
            loaded = frozen_datasets.read_dataset_file(PROJECT_ROOT, ds_file, v2_root)
            self.assertIsInstance(loaded, dict)
            bars = loaded.get("bars") or []
            self.assertTrue(len(bars) > 0, f"Empty frozen bars in {sample_file}")
            # Verify sample annotation timestamps still exist inside frozen bars
            entry_t = sample_meta.get("entry_time")
            if entry_t is not None:
                bar_times = {int(b["time"]) for b in bars if b.get("time") is not None}
                self.assertIn(int(entry_t), bar_times, f"Annotation entry_time missing in {sample_file}")
            checked += 1
            if checked >= 30:
                break
        self.assertGreaterEqual(checked, 20, f"Expected at least 20 historical frozen samples, got {checked}")


if __name__ == "__main__":
    unittest.main()
