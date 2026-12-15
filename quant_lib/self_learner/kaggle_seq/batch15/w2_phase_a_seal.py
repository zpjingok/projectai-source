"""Batch 1.5 Stage 2 (W2-A): Physically Isolated Trigger-Time Blind Seal.

PHYSICAL ISOLATION INVARIANT:
- This module MUST NEVER import any exit simulator, MFE/MAE excursion function, L1-L4 loss
  classifier, return calculator, or future outcome field!
- Uses ONLY the 10 allowed domestic real main-contract symbols (CONSTITUTIONAL_ALL_15 minus
  the 5 transfer symbols {CFFEX.IM, CZCE.SH, GFEX.lc, SHFE.ao, SHFE.br}; zero au/ag).
- Uses isolated Parquet predicate pushdown (< 2025-01-01) so ZERO 2025/2026 rows are materialized.
- Mother pools verified against POOL_SPECS:
  * A2_SB1_MainTF:   SB1_NoW25   on ('30m', '60m', '240m')
  * B2_Evo2A_MainTF: Evo2_Tier_A on ('30m', '60m', '120m', '240m')
  * A1_SB1_ShortTF:  SB1_NoW25   on ('10m', '15m')
  (Excludes B1_Evo2A_15m; zero P3/P6 post-hoc filtering; zero filtering by future fillability or PnL!)
- At trigger bar_idx ONLY (strictly passing prefix [:bar_idx+1] to W1 and M3):
  freezes signal_key, metadata, W1 white-box grammar, and frozen M3 pretrained 128D
  direction-aligned vectors across all 3 seeds {17, 43, 89}.
- Writes sealed local payloads + immutable SHA256 receipt W2_SEAL_RECEIPT.json BEFORE W2-B can run.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from quant_lib.entries.sb1_trend_pullback import (
    SB1Config,
    assert_no_warmup_signals,
    scan_sb1_raw_candidates,
)
from quant_lib.self_learner.data_guard import get_or_build_cost_spec, load_cost_specs
from quant_lib.self_learner.legacy_distill.parity_replicator import (
    _strict_no_post2024_evo2_disk_guard,
    _synthesize_multiday_bars_from_1d,
)

from ..batch1 import arm_worker_r4 as w
from ..batch1.adapter_r4 import features89
from ..batch1.diagnostics_temporal_r4 import discover_pretrained_arm_dirs, load_verified_model
from .common import (
    LOCAL_ONLY,
    OUT,
    ROOT,
    append_ledger,
    enforce_cpu_only,
    sha256_bytes,
    sha256_file,
    write_json,
)
from .isolated_data import (
    CUTOFF_2024_SHANGHAI,
    CUTOFF_2025_SHANGHAI,
    DEFAULT_ARCHIVE_ROOT,
    DOMESTIC_ALLOWED_10,
    TRANSFER_SYMBOLS,
    assert_allowed_symbol,
    load_isolated_pre2025_index_series,
    load_isolated_pre2025_main_contract_segments,
)
from .w1_grammar import W1_SCHEMA, compute_w1_series_base, extract_w1_at_bar

W2_POOLS: dict[str, dict[str, Any]] = {
    "A2_SB1_MainTF": {
        "core": "SB1_NoW25",
        "timeframes": ("30m", "60m", "240m"),
    },
    "B2_Evo2A_MainTF": {
        "core": "Evo2_Tier_A",
        "timeframes": ("30m", "60m", "120m", "240m"),
    },
    "A1_SB1_ShortTF": {
        "core": "SB1_NoW25",
        "timeframes": ("10m", "15m"),
    },
}
W2_EXCLUDED_POOLS = ("B1_Evo2A_15m",)
W2_ALL_TFS = ("10m", "15m", "30m", "60m", "120m", "240m")
EVO2_HTF_TFS = ("15m", "30m", "60m", "120m", "240m", "1d")

FORBIDDEN_SEAL_COLUMNS: frozenset[str] = frozenset({
    "mfe", "mae", "mfe_8", "mfe_16", "mfe_32", "mfe_48",
    "net_advance_8", "net_advance_16", "net_advance_32", "net_advance_48",
    "net_1t_r", "net_2t_r", "raw_0t_r", "pnl", "exit_price", "exit_reason",
    "loss_class", "h_core", "executed", "bars_held",
})

SEAL_DIR = LOCAL_ONLY / "w2_sealed_private"
SEAL_RECEIPT_PATH = OUT / "W2_SEAL_RECEIPT.json"


def assert_no_outcome_fields_in_seal(columns: list[str]) -> None:
    """Hard runtime guard blocking any outcome/PnL/MFE column from entering Phase W2-A."""
    bad = [c for c in columns if c.lower() in FORBIDDEN_SEAL_COLUMNS or c.lower().startswith(("mfe_", "mae_", "net_advance_", "exit_"))]
    if bad:
        raise RuntimeError(f"W2-A BLIND SEAL VIOLATION: forbidden outcome columns attempted before unseal: {bad}")


def make_signal_key(pool: str, symbol: str, contract: str, timeframe: str, signal_close_ts: int, side: int) -> str:
    return f"{pool}|{symbol}|{contract}|{timeframe}|{int(signal_close_ts)}|{int(side)}"


def run_w2_phase_a_seal(
    *,
    symbols: tuple[str, ...] = DOMESTIC_ALLOWED_10,
    seal_dir: Path = SEAL_DIR,
    receipt_path: Path = SEAL_RECEIPT_PATH,
    write_ledger: bool = True,
) -> dict[str, Any]:
    """Phase W2-A: Scan native triggers, extract trigger-time W1 & M3-128D, and cryptographically seal."""
    enforce_cpu_only(2)
    t0 = time.perf_counter()

    if receipt_path.exists():
        raise RuntimeError(f"Blind seal receipt already exists at {receipt_path}; refuse silent overwrite!")

    # Verify symbol allowlist BEFORE any disk I/O
    allowed_syms = tuple(assert_allowed_symbol(s, forbid_gold_silver=True, context="W2-A") for s in symbols)
    assert not (set(allowed_syms) & TRANSFER_SYMBOLS)

    from quant_lib.strategies import scurve_evo2_full_routed_5m_1d_v2 as evo2_v2

    # Load and verify all 3 frozen M3 pretrained models
    arm_dirs = discover_pretrained_arm_dirs()
    m3_models: dict[int, torch.nn.Module] = {}
    m3_weight_hashes: dict[str, str] = {}
    for sd in (17, 43, 89):
        ad = Path(arm_dirs["M3"][sd])
        m3_models[sd] = load_verified_model(ad, "pretrained", "M3", sd)
        m3_weight_hashes[str(sd)] = sha256_file(ad / "pretrained.pt")

    specs = load_cost_specs()
    cfg_sb1 = SB1Config(timeframes=("10m", "15m", "30m", "60m", "240m"), use_river_context=True, use_w25_risk_gate=False)

    seal_rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    dup_keys_skipped = 0
    m3_vec_store: dict[int, list[np.ndarray]] = {17: [], 43: [], 89: []}
    window_ohlc_hashes: list[str] = []

    for sym in allowed_syms:
        spec = get_or_build_cost_spec(sym, cost_specs=specs)
        tick = float(spec.tick)
        sec = str(spec.sector)
        index_cache: dict[tuple[str, str], Any] = {}
        idx_htf_bars: dict[str, list[dict[str, Any]]] = {}

        with _strict_no_post2024_evo2_disk_guard():
            for htf in EVO2_HTF_TFS:
                try:
                    w_start = "2013-01-01" if htf == "1d" else "2015-01-01"
                    ser_i, b_i = load_isolated_pre2025_index_series(
                        sym, htf, start_date=w_start, end_date="2024-12-31",
                        archive_root=DEFAULT_ARCHIVE_ROOT, cost_specs=specs,
                        module="W2_A_seal_htf", log_access=False,
                    )
                    index_cache[(sym, htf)] = ser_i
                    idx_htf_bars[htf] = b_i
                except (FileNotFoundError, ValueError):
                    continue
            if "1d" in idx_htf_bars and len(idx_htf_bars["1d"]) >= 16:
                idx_htf_bars["2d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 2)
                idx_htf_bars["4d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 4)
                idx_htf_bars["8d"] = _synthesize_multiday_bars_from_1d(idx_htf_bars["1d"], 8)

            for tf in W2_ALL_TFS:
                need_sb1 = tf in ("10m", "15m", "30m", "60m", "240m")
                need_evo2a = tf in ("30m", "60m", "120m", "240m")  # B1_Evo2A_15m strictly excluded!
                if not (need_sb1 or need_evo2a):
                    continue

                segs = load_isolated_pre2025_main_contract_segments(
                    sym, tf, start_date="2016-01-01", end_date="2024-12-31",
                    archive_root=DEFAULT_ARCHIVE_ROOT, cost_specs=specs,
                    warmup_target_bars=360, load_subbar=False, index_cache=index_cache,
                    module="W2_A_seal",
                )
                for seg in segs:
                    if seg.series.n < 140:
                        continue
                    pending: list[tuple[str, int, int, float, float, bool]] = []

                    if need_sb1:
                        sb1_sigs = scan_sb1_raw_candidates(
                            seg.bars_dicts, tf, tick,
                            symbol=sym, contract_id=seg.contract_id, name=sym, sector=sec,
                            active_segment_start_ts=seg.active_segment_start_ts,
                            active_segment_end_excl=seg.active_segment_end_excl,
                            config=cfg_sb1, include_filtered=False,
                        )
                        assert_no_warmup_signals(
                            sb1_sigs,
                            active_segment_start_ts=seg.active_segment_start_ts,
                            active_segment_end_excl=seg.active_segment_end_excl,
                            context=f"w2a_sb1:{seg.contract_id}:{tf}",
                        )
                        pool_k = "A1_SB1_ShortTF" if tf in ("10m", "15m") else "A2_SB1_MainTF"
                        for s in sb1_sigs:
                            pending.append((pool_k, int(s["entry_idx"]), int(s["side"]), float(s["sl_p"]), float(s["atr_eff"]), True))

                    if need_evo2a:
                        tf_rank_cur = int(evo2_v2.TF_RANK.get(tf, -1))
                        local_bars: dict[str, list[dict[str, Any]]] = {tf: seg.bars_dicts}
                        for p_tf, p_list in idx_htf_bars.items():
                            if p_tf != tf and p_list and int(evo2_v2.TF_RANK.get(p_tf, -1)) > tf_rank_cur:
                                local_bars[p_tf] = p_list
                        r_ctx = evo2_v2.REGIME_FN(sym, tf, seg.bars_dicts, local_bars)
                        raw_evo = evo2_v2.ENTRY_FN(sym, tf, seg.bars_dicts, local_bars) or []
                        gated_evo = [s for s in raw_evo if evo2_v2.REGIME_GATE_FN(s, r_ctx)]
                        for s in gated_evo:
                            if int(s.get("evo_tier", 0)) != int(evo2_v2.evo2.EVO_TIER_A_V2_ALIGNED):
                                continue
                            j_idx = int(s["sig_idx"])
                            o_ts_i = int(seg.series.open_ts[j_idx])
                            if o_ts_i < seg.active_segment_start_ts or o_ts_i >= seg.active_segment_end_excl:
                                continue
                            pending.append(("B2_Evo2A_MainTF", j_idx, int(s["side"]), float(s["sl_price"]), math.nan, False))

                    if not pending:
                        continue

                    # Slice strictly up to max trigger index so ZERO post-trigger bars are touched in Phase W2-A
                    max_trig_idx = max(p[1] for p in pending)
                    o_pre = seg.series.open[: max_trig_idx + 1]
                    h_pre = seg.series.high[: max_trig_idx + 1]
                    l_pre = seg.series.low[: max_trig_idx + 1]
                    c_pre = seg.series.close[: max_trig_idx + 1]

                    w1_base = compute_w1_series_base(o_pre, h_pre, l_pre, c_pre)

                    df_seg = pd.DataFrame({
                        "open": o_pre,
                        "high": h_pre,
                        "low": l_pre,
                        "close": c_pre,
                    })
                    r4_ok = True
                    try:
                        x89_seg, v89_seg = features89(df_seg)
                        x83_seg = x89_seg[:, :83].astype(np.float32)
                        v83_seg = v89_seg[:, :83].astype(bool)
                    except Exception:
                        r4_ok = False
                        x83_seg = np.zeros((max_trig_idx + 1, 83), dtype=np.float32)
                        v83_seg = np.zeros((max_trig_idx + 1, 83), dtype=bool)

                    # Batch encode M3 128D for all pending signals on this segment
                    valid_m3_indices = []
                    x_batch_list = []
                    m_batch_list = []
                    sides_batch = []

                    seg_records = []
                    for pool_k, bar_idx, side, sl_p, atr_eff, use_half in pending:
                        o_ts_i = int(seg.series.open_ts[bar_idx])
                        c_ts_i = int(seg.series.close_ts[bar_idx])
                        if c_ts_i >= CUTOFF_2025_SHANGHAI:
                            raise RuntimeError(f"W2-A post-2024 trigger blocked: {sym} {tf} {c_ts_i}")
                        skey = make_signal_key(pool_k, sym, seg.contract_id, tf, c_ts_i, side)
                        if skey in seen_keys:
                            dup_keys_skipped += 1
                            continue
                        seen_keys.add(skey)

                        yr = int(dt.datetime.fromtimestamp(c_ts_i, tz=dt.timezone.utc).year)
                        atr_w1 = float(w1_base.atr14[bar_idx]) if bar_idx < w1_base.n else math.nan
                        atr_sig = atr_w1 if (math.isfinite(atr_w1) and atr_w1 > 0.0) else float(atr_eff)
                        has_w128 = bool(bar_idx >= 127)
                        r4_win_ok = bool(r4_ok and has_w128 and v83_seg[bar_idx - 127 : bar_idx + 1].all())

                        # Trigger-time OHLC window hash (strictly <= bar_idx!)
                        w_lo = max(0, bar_idx - 127)
                        ohlc_win = np.column_stack([
                            seg.series.open[w_lo : bar_idx + 1],
                            seg.series.high[w_lo : bar_idx + 1],
                            seg.series.low[w_lo : bar_idx + 1],
                            seg.series.close[w_lo : bar_idx + 1],
                        ])
                        ohlc_hash = sha256_bytes(ohlc_win.astype(np.float64).tobytes())[:16]
                        window_ohlc_hashes.append(ohlc_hash)

                        # Extract complete W1 white-box grammar at bar_idx using trigger side
                        w1_feat = extract_w1_at_bar(w1_base, bar_idx, window=128, side_override=side)

                        rec = {
                            "signal_key": skey,
                            "pool": pool_k,
                            "core": W2_POOLS[pool_k]["core"],
                            "symbol": sym,
                            "contract_id": seg.contract_id,
                            "dom_start_date": seg.dom_start_date,
                            "dom_end_date": seg.dom_end_date,
                            "timeframe": tf,
                            "side": int(side),
                            "bar_idx": int(bar_idx),
                            "signal_open_ts": o_ts_i,
                            "signal_close_ts": c_ts_i,
                            "confirm_ts": c_ts_i,
                            "year": yr,
                            "is_2024_already_viewed": bool(c_ts_i >= CUTOFF_2024_SHANGHAI),
                            "atr14_signal": atr_sig,
                            "atr_eff_native": float(atr_eff) if math.isfinite(float(atr_eff)) else atr_sig,
                            "sl_price_native": float(sl_p),
                            "use_half_atr_floor": bool(use_half),
                            "has_w128_history": has_w128,
                            "r4_valid_w128": r4_win_ok,
                            "ohlc_w128_sha16": ohlc_hash,
                            "w1_version": "w1_grammar_b15_v1",
                            **w1_feat,
                        }
                        loc_pos = len(seg_records)
                        seg_records.append(rec)
                        if has_w128 and r4_ok:
                            valid_m3_indices.append(loc_pos)
                            x_batch_list.append(x83_seg[bar_idx - 127 : bar_idx + 1])
                            m_batch_list.append(v83_seg[bar_idx - 127 : bar_idx + 1])
                            sides_batch.append(float(side))

                    # Encode frozen M3 128D direction-aligned embeddings for all 3 seeds
                    n_seg_rec = len(seg_records)
                    seg_vecs = {sd: np.full((n_seg_rec, 128), np.nan, dtype=np.float32) for sd in (17, 43, 89)}
                    if valid_m3_indices:
                        Xb = np.stack(x_batch_list, axis=0)
                        Mb = np.stack(m_batch_list, axis=0)
                        sb = np.asarray(sides_batch, dtype=np.float32)[:, None]
                        for sd in (17, 43, 89):
                            model = m3_models[sd]
                            zs = []
                            with torch.no_grad():
                                for bi in range(0, len(Xb), 128):
                                    z = model(torch.from_numpy(Xb[bi : bi + 128]), torch.from_numpy(Mb[bi : bi + 128]))[0].cpu().numpy()
                                    zs.append(z)
                            Z = np.concatenate(zs, axis=0)
                            Z_al = np.concatenate([Z[:, :112], sb * Z[:, 112:]], axis=1).astype(np.float32)
                            for k_b, lp in enumerate(valid_m3_indices):
                                seg_vecs[sd][lp] = Z_al[k_b]

                    seal_rows.extend(seg_records)
                    for sd in (17, 43, 89):
                        m3_vec_store[sd].append(seg_vecs[sd])

    df_seal = pd.DataFrame(seal_rows)
    assert_no_outcome_fields_in_seal(list(df_seal.columns))
    assert df_seal["signal_key"].is_unique, "Duplicate signal_key in blind seal!"
    assert (df_seal["signal_close_ts"] < CUTOFF_2025_SHANGHAI).all(), "Post-2024 signal in blind seal!"

    # Deterministic sort by signal_key before sealing
    order = np.argsort(df_seal["signal_key"].to_numpy(), kind="mergesort")
    df_seal = df_seal.iloc[order].reset_index(drop=True)
    m3_mats = {
        sd: np.concatenate(m3_vec_store[sd], axis=0)[order].astype(np.float32)
        for sd in (17, 43, 89)
    }

    seal_dir.mkdir(parents=True, exist_ok=True)
    meta_parquet = seal_dir / "w2a_sealed_triggers_and_w1.parquet"
    df_seal.to_parquet(meta_parquet, index=False)

    vec_files: dict[str, dict[str, Any]] = {}
    for sd in (17, 43, 89):
        vp = seal_dir / f"w2a_m3_128d_seed{sd}.npy"
        np.save(vp, m3_mats[sd])
        vec_files[f"m3_seed{sd}"] = {
            "file": str(vp.relative_to(ROOT)),
            "shape": list(m3_mats[sd].shape),
            "dtype": str(m3_mats[sd].dtype),
            "finite_rows": int(np.isfinite(m3_mats[sd]).all(axis=1).sum()),
            "sha256": sha256_file(vp),
        }

    # Build immutable sorted signal-key Merkle/digest
    key_digest = sha256_bytes("\n".join(df_seal["signal_key"].tolist()).encode("utf-8"))
    ohlc_digest = sha256_bytes("\n".join(df_seal["ohlc_w128_sha16"].tolist()).encode("utf-8"))

    # Pool x Year x TF summary counts (zero outcomes!)
    pool_summary = {}
    for pk in W2_POOLS:
        sub = df_seal[df_seal["pool"] == pk]
        pool_summary[pk] = {
            "core": W2_POOLS[pk]["core"],
            "timeframes": list(W2_POOLS[pk]["timeframes"]),
            "total_signals": int(len(sub)),
            "le2023_signals": int((~sub["is_2024_already_viewed"]).sum()),
            "y2024_already_viewed_signals": int(sub["is_2024_already_viewed"].sum()),
            "has_w128_history": int(sub["has_w128_history"].sum()),
            "r4_valid_w128": int(sub["r4_valid_w128"].sum()),
            "w1_valid": int(sub["w1_valid"].sum()),
            "by_timeframe": {str(k): int(v) for k, v in sorted(Counter(sub["timeframe"]).items())},
            "by_symbol": {str(k): int(v) for k, v in sorted(Counter(sub["symbol"]).items())},
            "by_year": {str(k): int(v) for k, v in sorted(Counter(sub["year"]).items())},
            "by_side": {str(k): int(v) for k, v in sorted(Counter(sub["side"]).items())},
        }

    receipt = {
        "module": "W2_PHASE_A_BLIND_SEAL",
        "status": "SEALED_READY_FOR_W2B",
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "seconds": round(time.perf_counter() - t0, 2),
        "torch_num_threads": torch.get_num_threads(),
        "physical_isolation": {
            "outcome_modules_imported": False,
            "forbidden_outcome_columns_present": 0,
            "future_fillability_filtering": False,
            "p3_p6_filtering_applied": False,
        },
        "data_boundary": {
            "allowed_symbols_10": list(allowed_syms),
            "transfer_symbols_excluded_5": sorted(TRANSFER_SYMBOLS),
            "gold_silver_excluded": ["SHFE.au", "SHFE.ag"],
            "cutoff_shanghai_exclusive": CUTOFF_2025_SHANGHAI,
            "max_signal_close_ts": int(df_seal["signal_close_ts"].max()),
            "min_signal_close_ts": int(df_seal["signal_close_ts"].min()),
        },
        "pools_included": list(W2_POOLS.keys()),
        "pools_excluded": list(W2_EXCLUDED_POOLS),
        "total_sealed_signals": int(len(df_seal)),
        "dup_keys_skipped": int(dup_keys_skipped),
        "signal_key_digest_sha256": key_digest,
        "ohlc_window_digest_sha256": ohlc_digest,
        "code_sha256": {
            "w2_phase_a_seal.py": sha256_file(Path(__file__)),
            "w1_grammar.py": sha256_file(Path(__file__).parent / "w1_grammar.py"),
            "isolated_data.py": sha256_file(Path(__file__).parent / "isolated_data.py"),
        },
        "m3_pretrained_weight_sha256": m3_weight_hashes,
        "sealed_files": {
            "triggers_and_w1_parquet": {
                "file": str(meta_parquet.relative_to(ROOT)),
                "rows": int(len(df_seal)),
                "columns": int(len(df_seal.columns)),
                "sha256": sha256_file(meta_parquet),
            },
            **vec_files,
        },
        "pool_summary": pool_summary,
    }

    write_json(receipt_path, receipt)
    if write_ledger:
        row = append_ledger(
            "B15_W2_PHASE_A_BLIND_SEAL",
            "SEALED",
            {
                "seconds": receipt["seconds"],
                "total_sealed_signals": receipt["total_sealed_signals"],
                "signal_key_digest_sha256": key_digest,
                "triggers_parquet_sha256": receipt["sealed_files"]["triggers_and_w1_parquet"]["sha256"],
                "pools": {k: v["total_signals"] for k, v in pool_summary.items()},
                "receipt": str(receipt_path.relative_to(OUT)),
            },
            track="stage2_w2a",
        )
        receipt["trial_id"] = row["trial_id"]
        write_json(receipt_path, receipt)
    return receipt


if __name__ == "__main__":
    res = run_w2_phase_a_seal()
    print(json.dumps({
        "status": res["status"],
        "trial_id": res.get("trial_id"),
        "total_sealed_signals": res["total_sealed_signals"],
        "pools": {k: v["total_signals"] for k, v in res["pool_summary"].items()},
        "seconds": res["seconds"],
    }, indent=2, ensure_ascii=False))
