"""Audited subprocess worker (`./.venv/bin/python3 -B`) building the EV16 bar panel and causal
big-bar shock feature table from whitelisted D10 single-contract 1m (-> 60m) and causal closed 5m parquets.

Installs `core_v2.guards.install_runtime_audit_hook` STRICTLY BEFORE importing numpy / pandas / pyarrow.
Reads ONLY non-outcome key/feature columns from `u20_mother_pool.parquet` (ZERO Y columns materialised).

Outputs (gitignored `d_only_local/`):
  ev16_bar_panel.parquet  : all 60m bars of all whitelisted D10 contracts (< 1704067200), O/H/L/C, ATR14/24/60
  ev16_shock_rows.parquet : 1 row per triggered shock bar (D8_shock >= 1.5, side == sign(C_t - O_t)),
                            all causal B_shock + C_shock features (ZERO Y columns).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import (  # noqa: E402
    AUDIT_CONTROLLER,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    D_CUTOFF_UTC_EXCLUSIVE,
    SHANGHAI_UTC_OFFSET_SEC,
    CutoffViolationError,
    install_runtime_audit_hook,
    validate_columns_dual_lock,
    validate_input_path,
    validate_symbol_d10,
)
import ev16_core as ec  # noqa: E402

REPO_ROOT = require_repo_root()

MOTHER_KEY_COLS = [
    "row_uid", "symbol", "contract_id", "bar_idx_strict", "side", "open_ts", "close_ts", "year",
    "close_px", "atr60", "bar_shock_d8", "signed_body", "h32_complete_window", "block_32_straddles_fold",
    "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key",
]


def _rss_bytes() -> int:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(ru) if sys.platform == "darwin" else int(ru) * 1024


def _read_contract(rel_path: str, symbol: str, wl: set, pq, pd) -> Any:
    validate_symbol_d10(symbol)
    abs_path, norm_rel = validate_input_path(rel_path, wl, REPO_ROOT)
    req = ["datetime", "open", "high", "low", "close"]
    with abs_path.open("rb") as fh:
        pf = pq.ParquetFile(fh)
        schema_names = list(pf.schema_arrow.names)
        proj = validate_columns_dual_lock(req, schema_columns=schema_names)
        if int(pf.metadata.num_rows) == 0 or pf.metadata.num_row_groups == 0:
            return pd.DataFrame(columns=proj)
        ci = schema_names.index("datetime")
        st = pf.metadata.row_group(0).column(ci).statistics
        mv = int(st.min) if (st is not None and st.has_min_max) else 0
        div = 1_000_000_000 if abs(mv) >= 10**15 else (1_000_000 if abs(mv) >= 10**12 else (1_000 if abs(mv) >= 10**10 else 1))
        cut_raw = int(D_CUTOFF_UTC_EXCLUSIVE) * int(div)
        fh.seek(0)
        table = pq.read_table(fh, columns=proj, filters=[("datetime", "<", cut_raw)])
    df = table.to_pandas()
    if not df.empty and int(df["datetime"].max()) >= cut_raw:
        raise CutoffViolationError("Pushdown cutoff breach: " + norm_rel)
    return df


def _to_sec(dt_raw, np):
    v = int(dt_raw[0])
    if abs(v) >= 10**15:
        return dt_raw // 1_000_000_000
    if abs(v) >= 10**12:
        return dt_raw // 1_000_000
    if abs(v) >= 10**10:
        return dt_raw // 1_000
    return dt_raw


def _aggregate_to_60m(df_sub, sub_minutes: int, np, pd):
    bars_per_bucket = 60 // int(sub_minutes)
    sub_sec = int(sub_minutes) * 60
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np.int64), np)
    bj_sec = sec + SHANGHAI_UTC_OFFSET_SEC
    bj_mod_min = (bj_sec % 86400) // 60
    diff_sec = np.diff(sec, prepend=sec[0])
    prev_mod_min = np.roll(bj_mod_min, 1)
    prev_mod_min[0] = bj_mod_min[0]
    is_new_day = (diff_sec >= 14400) & (prev_mod_min >= 480) & (prev_mod_min <= 960)
    is_new_day[0] = False
    session_ids = np.cumsum(is_new_day.astype(np.int64))
    _, counts = np.unique(session_ids, return_counts=True)
    day_starts = np.zeros(len(session_ids), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    day_offsets = np.maximum.accumulate(day_starts)
    intra_idx = np.arange(len(session_ids), dtype=np.int64) - day_offsets
    group_key = session_ids * 100000 + (intra_idx // bars_per_bucket)
    agg = (
        work.assign(_g=group_key, _sec=sec)
        .groupby("_g", sort=True)
        .agg(first_sec=("_sec", "first"), last_sec=("_sec", "last"), open=("open", "first"),
             high=("high", "max"), low=("low", "min"), close=("close", "last"))
        .reset_index(drop=True)
    )
    agg["open_ts"] = (agg["first_sec"] + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
    agg["close_ts"] = (agg["last_sec"] + sub_sec + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
    return agg[["open_ts", "close_ts", "open", "high", "low", "close"]]


def _subbars(df_sub, sub_minutes: int, np):
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np.int64), np)
    o_ts = sec + SHANGHAI_UTC_OFFSET_SEC
    c_ts = o_ts + int(sub_minutes) * 60
    keep = c_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE
    return (o_ts[keep].astype(np.int64), c_ts[keep].astype(np.int64),
            work["open"].to_numpy(np.float64)[keep], work["high"].to_numpy(np.float64)[keep],
            work["low"].to_numpy(np.float64)[keep], work["close"].to_numpy(np.float64)[keep])


def _sha(p: Path) -> str:
    hh = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            hh.update(chunk)
    return hh.hexdigest()


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    req = json.loads(sys.stdin.read())
    parent_os_pid = int(req["parent_os_pid"])
    trace_out = Path(req["trace_out"])
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    wl_parquets = set(im["whitelisted_parquet_rel_paths"])
    wl_meta = set(im["whitelisted_readonly_upstream_rel_paths"])

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=ec.SANDBOX_REL, proc_tag="build_shock_panel_worker", is_subprocess=True,
        parent_os_pid=parent_os_pid, allowed_parquet_rels=wl_parquets, allowed_metadata_rels=wl_meta,
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=(), allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402
    import ev16_features_np as fnp  # noqa: E402

    mp_rel = ec.U20_REL + "/d_only_local/u20_mother_pool.parquet"
    if mp_rel not in wl_meta or _sha(REPO_ROOT / mp_rel) != ec.U20_MOTHER_POOL_SHA256:
        raise RuntimeError("U20 mother pool anchor check failed")
    for c in MOTHER_KEY_COLS:
        if c.startswith("y_") or c in ("r_h32", "D8_entry", "D32", "peak_r", "first_hit_bar", "g_gap", "h_post_open", "DD8_peak"):
            raise RuntimeError("outcome column requested")
    with (REPO_ROOT / mp_rel).open("rb") as fh:
        mp = pq.read_table(fh, columns=MOTHER_KEY_COLS).to_pandas()
    if len(mp) != ec.U20_MOTHER_POOL_ROWS or not bool((mp["row_uid"].to_numpy() == np.arange(len(mp))).all()):
        raise RuntimeError("mother pool row_uid mismatch")

    prim_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_primary_60m_source_contract_parquets"]}
    sub_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_causal_subbar_contract_parquets"]}

    panel_parts: List[Any] = []
    shock_records: List[Dict[str, Any]] = []
    recon = {
        "rows_checked": 0, "close_ts_mismatch": 0, "close_px_max_abs_err": 0.0,
        "atr60_max_rel_err": 0.0, "bar_shock_d8_max_abs_err": 0.0, "bar_shock_d8_max_rel_err": 0.0,
        "shock_trigger_mismatch_count": 0, "shock_dir_mismatch_count": 0,
    }
    parity: List[Dict[str, Any]] = []
    mirror_max = 0.0
    prefix_max = 0.0
    max_close_ts = 0
    sub_stats = {"shock_bars_total": 0, "bars_with_ge2_subbars": 0, "bars_missing_5m": 0,
                 "bars_15m_fallback": 0, "subbar_causal_violations": 0}

    groups = mp.groupby(["symbol", "contract_id"], sort=True).indices
    ck = 0
    for (sym, cid), row_idx in sorted(groups.items()):
        row_idx = np.asarray(row_idx, dtype=np.int64)
        p_item = prim_map[(sym, cid)]
        s_item = sub_map[(sym, cid)]
        df_p = _read_contract(p_item["source_path"], sym, wl_parquets, pq, pd)
        agg = _aggregate_to_60m(df_p, int(p_item["sub_minutes"]), np, pd)
        agg = agg[agg["close_ts"] < D_CUTOFF_SHANGHAI_EXCLUSIVE].reset_index(drop=True)
        o_ts = agg["open_ts"].to_numpy(np.int64)
        c_ts = agg["close_ts"].to_numpy(np.int64)
        O = agg["open"].to_numpy(np.float64)
        H = agg["high"].to_numpy(np.float64)
        L = agg["low"].to_numpy(np.float64)
        C = agg["close"].to_numpy(np.float64)
        if len(C) and int(c_ts.max()) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            raise CutoffViolationError("60m close_ts >= cutoff")
        max_close_ts = max(max_close_ts, int(c_ts.max()))

        atr14 = fnp.rolling_atr_np(O, H, L, C, 14)
        atr24 = fnp.rolling_atr_np(O, H, L, C, 24)
        atr60 = fnp.rolling_atr_np(O, H, L, C, 60)
        panel_parts.append(pd.DataFrame({
            "contract_key": np.full(len(C), ck, dtype=np.int64), "symbol": sym, "contract_id": cid,
            "bar_idx": np.arange(len(C), dtype=np.int64), "open_ts": o_ts, "close_ts": c_ts,
            "open": O, "high": H, "low": L, "close": C, "atr14": atr14, "atr24": atr24, "atr60": atr60,
        }))

        # ---- Exact reconciliation on ALL rows of this contract (incl. bar_shock_d8!) ----
        t = mp["bar_idx_strict"].to_numpy(np.int64)[row_idx]
        side = mp["side"].to_numpy(np.int64)[row_idx]
        A = atr60[t]
        a24_prev = atr24[t - 1]
        d8_recomp = np.abs(C[t] - O[t]) / a24_prev
        d8_mp = mp["bar_shock_d8"].to_numpy(np.float64)[row_idx]

        recon["rows_checked"] += int(len(row_idx))
        recon["close_ts_mismatch"] += int(np.sum(c_ts[t] != mp["close_ts"].to_numpy(np.int64)[row_idx]))
        recon["close_px_max_abs_err"] = max(recon["close_px_max_abs_err"], float(np.max(np.abs(C[t] - mp["close_px"].to_numpy()[row_idx]))))
        a_mp = mp["atr60"].to_numpy()[row_idx]
        recon["atr60_max_rel_err"] = max(recon["atr60_max_rel_err"], float(np.max(np.abs(A - a_mp) / a_mp)))
        d8_abs = np.abs(d8_recomp - d8_mp)
        recon["bar_shock_d8_max_abs_err"] = max(recon["bar_shock_d8_max_abs_err"], float(np.max(d8_abs)))
        recon["bar_shock_d8_max_rel_err"] = max(recon["bar_shock_d8_max_rel_err"], float(np.max(d8_abs / np.maximum(d8_mp, 1e-12))))

        # ---- Identify shock-direction rows: D8_shock >= 1.5 AND side == sign(C_t - O_t) ----
        trig_raw = d8_recomp >= ec.SHOCK_TRIGGER_THRESHOLD
        trig_mp = d8_mp >= ec.SHOCK_TRIGGER_THRESHOLD
        recon["shock_trigger_mismatch_count"] += int(np.sum(trig_raw != trig_mp))
        s_raw = np.where(C[t] > O[t], 1, np.where(C[t] < O[t], -1, 0))
        sel_mask = trig_raw & (side == s_raw)
        sel_mp = trig_mp & (mp["signed_body"].to_numpy(np.float64)[row_idx] > 0.0)
        recon["shock_dir_mismatch_count"] += int(np.sum(sel_mask != sel_mp))

        sel_loc = np.flatnonzero(sel_mask)
        if sel_loc.size > 0:
            t_s = t[sel_loc]
            sd_s = side[sel_loc]
            A_s = A[sel_loc]
            a24p_s = a24_prev[sel_loc]
            d8_s = d8_recomp[sel_loc]
            ru_s = mp["row_uid"].to_numpy(np.int64)[row_idx[sel_loc]]
            pre_mat = fnp.pre_shock_structure_np(O, H, L, C, atr14, atr60, t_s, sd_s, A_s)

            # Read causal closed 5m sub-bars for shock bars in this contract
            if s_item["source_path"] == p_item["source_path"]:
                df_s = df_p
            else:
                df_s = _read_contract(s_item["source_path"], sym, wl_parquets, pq, pd)
            sub_min = int(s_item["subbar_minutes"])
            sot, sct, so, sh, sl, sc = _subbars(df_s, sub_min, np)
            left = np.searchsorted(sot, o_ts, side="left")
            right = np.searchsorted(sct, c_ts, side="right")

            for i_loc in range(len(t_s)):
                bi = int(t_s[i_loc])
                sd_i = int(sd_s[i_loc])
                A_i = float(A_s[i_loc])
                lo_i, hi_i = int(left[bi]), int(right[bi])
                subs = []
                for k_s in range(lo_i, hi_i):
                    if int(sot[k_s]) < int(o_ts[bi]) or int(sct[k_s]) > int(c_ts[bi]):
                        sub_stats["subbar_causal_violations"] += 1
                        continue
                    subs.append((float(so[k_s]), float(sh[k_s]), float(sl[k_s]), float(sc[k_s])))
                sub_stats["shock_bars_total"] += 1
                if len(subs) >= 2:
                    sub_stats["bars_with_ge2_subbars"] += 1
                    if sub_min != 5:
                        sub_stats["bars_15m_fallback"] += 1
                else:
                    sub_stats["bars_missing_5m"] += 1
                m5 = ec.shock_micro5m_features(subs, sd_i, A_i)
                rec = {
                    "row_uid": int(ru_s[i_loc]),
                    "contract_key": ck,
                    "bar_idx": bi,
                    "side": sd_i,
                    "bar_shock_d8_recomp": float(d8_s[i_loc]),
                    "log_atr24_prev_atr60": float(math.log(float(a24p_s[i_loc]) / A_i)),
                }
                for col_k in ec.EV16_MICRO5M_COLS:
                    rec[col_k] = float(m5[col_k])
                for col_j, col_k in enumerate(ec.EV16_PRE_STRUCT_COLS):
                    rec[col_k] = float(pre_mat[i_loc, col_j])
                shock_records.append(rec)

                # Pure-Python parity + mirror + prefix-tamper spot check (<= 2019 train shock bars)
                if bi >= 100 and int(c_ts[bi]) < ec.P_TRAIN_END_SHANGHAI_EXCLUSIVE and len(parity) < 40 and not any(p["symbol"] == sym for p in parity[-3:]):
                    Ol, Hl, Ll, Cl = O.tolist(), H.tolist(), L.tolist(), C.tolist()
                    d8_ref, s_ref = ec.causal_bar_shock_d8(Ol, Hl, Ll, Cl, bi)
                    ref_pre = ec.pre_shock_structure_features(Ol, Hl, Ll, Cl, bi, sd_i, A_i)
                    ref_vec = np.array([d8_ref] + [ref_pre[k] for k in ec.EV16_PRE_STRUCT_COLS] + [m5[k] for k in ec.EV16_MICRO5M_COLS])
                    vec_np = np.array([float(d8_s[i_loc])] + [float(pre_mat[i_loc, j]) for j in range(len(ec.EV16_PRE_STRUCT_COLS))] + [float(m5[k]) for k in ec.EV16_MICRO5M_COLS])
                    par_err = float(np.max(np.abs(vec_np - ref_vec)))
                    # Mirror symmetry: reflect OHLC around C_t; shock direction flips s -> -s automatically!
                    c_ref = Cl[bi]
                    Om, Hm, Lm, Cm = ec.mirror_ohlc(Ol, Hl, Ll, Cl, c_ref)
                    subs_m = [(2.0 * c_ref - o_, 2.0 * c_ref - l_, 2.0 * c_ref - h_, 2.0 * c_ref - c_) for (o_, h_, l_, c_) in subs]
                    d8_m, s_m = ec.causal_bar_shock_d8(Om, Hm, Lm, Cm, bi)
                    assert s_m == -s_ref
                    mir_pre = ec.pre_shock_structure_features(Om, Hm, Lm, Cm, bi, s_m, A_i)
                    mir_m5 = ec.shock_micro5m_features(subs_m, s_m, A_i)
                    mir_vec = np.array([d8_m] + [mir_pre[k] for k in ec.EV16_PRE_STRUCT_COLS] + [mir_m5[k] for k in ec.EV16_MICRO5M_COLS])
                    mirror_max = max(mirror_max, float(np.max(np.abs(mir_vec - ref_vec))))
                    # Prefix tamper: corrupt every bar after bi
                    Ot, Ht, Lt, Ct = (list(x) for x in (Ol, Hl, Ll, Cl))
                    for jj in range(bi + 1, len(Ct)):
                        Ot[jj] *= 7.77; Ht[jj] *= 9.99; Lt[jj] *= 0.11; Ct[jj] *= 3.33
                    d8_t, s_t = ec.causal_bar_shock_d8(Ot, Ht, Lt, Ct, bi)
                    assert s_t == s_ref
                    tam_pre = ec.pre_shock_structure_features(Ot, Ht, Lt, Ct, bi, sd_i, A_i)
                    tam_vec = np.array([d8_t] + [tam_pre[k] for k in ec.EV16_PRE_STRUCT_COLS])
                    prefix_max = max(prefix_max, float(np.max(np.abs(tam_vec - ref_vec[: len(tam_vec)]))))
                    parity.append({"symbol": sym, "contract_id": cid, "bar_idx": bi, "side": sd_i, "max_parity_abs_err": par_err})
        ck += 1

    panel = pd.concat(panel_parts, ignore_index=True)
    shock_df = pd.DataFrame(shock_records).sort_values("row_uid").reset_index(drop=True)
    num_cols = [c for c in shock_df.columns if c not in ("row_uid", "contract_key", "bar_idx", "side")]
    if not bool(np.all(np.isfinite(shock_df[num_cols].to_numpy(np.float64)))):
        raise RuntimeError("non-finite feature in ev16_shock_rows")

    out_dir = SANDBOX_DIR / "d_only_local"
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_pq = out_dir / "ev16_bar_panel.parquet"
    rows_pq = out_dir / "ev16_shock_rows.parquet"
    panel.to_parquet(panel_pq, index=False, compression="snappy")
    shock_df.to_parquet(rows_pq, index=False, compression="snappy")

    # Summary counts (features/timestamps only, zero Y)
    mp_s = mp.set_index("row_uid").loc[shock_df["row_uid"].to_numpy()]
    by_yr = {str(int(k)): int(v) for k, v in mp_s["year"].value_counts().sort_index().items()}
    scorable_s = mp_s["h32_complete_window"].to_numpy(bool) & (~mp_s["block_32_straddles_fold"].to_numpy(bool))
    by_yr_sc = {str(int(k)): int(v) for k, v in mp_s.loc[scorable_s, "year"].value_counts().sort_index().items()}

    exact = (
        recon["rows_checked"] == ec.U20_MOTHER_POOL_ROWS
        and recon["close_ts_mismatch"] == 0
        and recon["close_px_max_abs_err"] == 0.0
        and recon["atr60_max_rel_err"] < 1e-12
        and recon["bar_shock_d8_max_rel_err"] < 1e-12
        and recon["shock_trigger_mismatch_count"] == 0
        and recon["shock_dir_mismatch_count"] == 0
        and sub_stats["subbar_causal_violations"] == 0
    )
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    AUDIT_CONTROLLER.dump_trace_jsonl(trace_out, append=True)
    res = {
        "status": "PANEL_BUILT_OK" if exact else "PANEL_RECONCILIATION_FAILED",
        "u20_reconciliation_exact": bool(exact),
        "u20_reconciliation": recon,
        "contracts_built": ck,
        "panel_bars": int(len(panel)),
        "shock_trigger_counts": {
            "total_triggered_bars": int(len(shock_df)),
            "by_year_all": by_yr,
            "by_year_complete_non_straddling": by_yr_sc,
            "train_2016_2019_scorable": int(np.sum(scorable_s & (mp_s["year"].to_numpy() <= 2019))),
            "outer_2020_2023_scorable": int(np.sum(scorable_s & (mp_s["year"].to_numpy() >= 2020))),
            "long_shock_bars": int(np.sum(shock_df["side"].to_numpy() == 1)),
            "short_shock_bars": int(np.sum(shock_df["side"].to_numpy() == -1)),
            "unique_block_32_all_scorable": int(mp_s.loc[scorable_s, "d10_block_32_uid"].nunique()),
            "unique_block_32_train_scorable": int(mp_s.loc[scorable_s & (mp_s["year"].to_numpy() <= 2019), "d10_block_32_uid"].nunique()),
            "unique_block_32_outer_scorable": int(mp_s.loc[scorable_s & (mp_s["year"].to_numpy() >= 2020), "d10_block_32_uid"].nunique()),
        },
        "max_close_ts_shanghai": max_close_ts,
        "max_close_ts_lt_cutoff": bool(max_close_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE),
        "subbar_stats": sub_stats,
        "parity_spot_checks": parity,
        "max_parity_abs_err": max(p["max_parity_abs_err"] for p in parity) if parity else None,
        "mirror_symmetry_max_abs_err": mirror_max,
        "prefix_truncation_tamper_max_abs_err": prefix_max,
        "pre_seg32_missing_rows": int(shock_df["pre_seg32_mask_missing"].sum()),
        "pre_comp_missing_rows": int(shock_df["pre_comp_mask_missing"].sum()),
        "micro5m_missing_rows": int(shock_df["m5_mask_missing"].sum()),
        "bar_panel_parquet": {"path": ec.SANDBOX_REL + "/d_only_local/ev16_bar_panel.parquet",
                              "rows": int(len(panel)), "sha256": _sha(panel_pq), "gitignored": True},
        "shock_rows_parquet": {"path": ec.SANDBOX_REL + "/d_only_local/ev16_shock_rows.parquet",
                               "rows": int(len(shock_df)), "columns": list(shock_df.columns),
                               "sha256": _sha(rows_pq), "gitignored": True},
        "outcome_columns_materialised": 0,
        "audit_summary": AUDIT_CONTROLLER.summary(),
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 3),
        "peak_rss_bytes": _rss_bytes(),
    }
    sys.stdout.write(json.dumps(res, sort_keys=True))


if __name__ == "__main__":
    main()
