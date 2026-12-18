"""Audited subprocess worker (`./.venv/bin/python3 -B`) building the Package-03 bar panel and static
candidate features from whitelisted D10 single-contract 1m (-> 60m) and causal closed 5m parquets.

Installs `core_v2.guards.install_runtime_audit_hook` (subprocess, no spawn, realpath classification)
STRICTLY BEFORE importing numpy / pandas / pyarrow. Reads the sealed U20 mother pool ONLY through an
explicit non-outcome key/feature column projection (zero Y columns materialised) for exact reconciliation.

Outputs (gitignored `d_only_local/`):
  pkg03_bar_panel.parquet : every 60m bar of every whitelisted contract (< 1704067200), O/H/L/C, ATR60
  pkg03_rows.parquet      : one row per U20 endpoint (row_uid order), static EV10/EV11/EV12 features
"""
from __future__ import annotations

import json
import math
import os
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
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()

MOTHER_KEY_COLS = [
    "row_uid", "symbol", "contract_id", "bar_idx_strict", "side", "open_ts", "close_ts", "year",
    "close_px", "atr60", "disp_16", "signed_pos20", "mean_range_16_atr",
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
    """Byte-identical copy of the U20 / 01c session-bar 60m aggregation (pure OHLC)."""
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


def _rolling_atr(o, h, l, c, period, np):
    """Byte-identical copy of the U20 exact prefix-sum ATR (NaN window if any invalid TR)."""
    n = len(c)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= period:
        return out
    ok = np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c) & (o > 0) & (h > 0) & (l > 0) & (c > 0) & (h >= l)
    tr = np.full(n, np.nan, dtype=np.float64)
    vp = ok[1:] & ok[:-1]
    pc_ = c[:-1]
    tr_raw = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc_), np.abs(l[1:] - pc_)))
    tr[1:] = np.where(vp, tr_raw, np.nan)
    bad = (~np.isfinite(tr)).astype(np.int64)
    trc = np.where(np.isfinite(tr), tr, 0.0)
    cs_tr = np.cumsum(trc)
    cs_bad = np.cumsum(bad)
    idx = np.arange(period, n)
    w_sum = cs_tr[idx] - cs_tr[idx - period]
    w_bad = cs_bad[idx] - cs_bad[idx - period]
    val = w_sum / float(period)
    good = (w_bad == 0) & np.isfinite(val) & (val > 0.0)
    out[idx] = np.where(good, val, np.nan)
    return out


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
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="build_panel_worker", is_subprocess=True,
        parent_os_pid=parent_os_pid, allowed_parquet_rels=wl_parquets, allowed_metadata_rels=wl_meta,
        allowed_static_readonly_rels=(), allowed_subprocess_scripts=(), allow_subprocess_spawn=False,
        mode="production",
    )

    import numpy as np  # noqa: E402
    import pandas as pd  # noqa: E402
    import pyarrow.parquet as pq  # noqa: E402
    import pkg03_features_np as fnp  # noqa: E402

    # ---- 1. Mother pool keys (explicit NON-OUTCOME projection; zero Y columns materialised) ----
    mp_rel = pc.U20_REL + "/d_only_local/u20_mother_pool.parquet"
    if mp_rel not in wl_meta:
        raise RuntimeError("mother pool not registered")
    import hashlib
    h = hashlib.sha256()
    with (REPO_ROOT / mp_rel).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    if h.hexdigest() != pc.U20_MOTHER_POOL_SHA256:
        raise RuntimeError("U20 mother pool SHA-256 mismatch")
    for c in MOTHER_KEY_COLS:
        if c.startswith("y_") or c in ("r_h32", "D8_entry", "D32", "peak_r", "first_hit_bar"):
            raise RuntimeError("outcome column requested")
    with (REPO_ROOT / mp_rel).open("rb") as fh:
        mp = pq.read_table(fh, columns=MOTHER_KEY_COLS).to_pandas()
    if len(mp) != pc.U20_MOTHER_POOL_ROWS or not bool((mp["row_uid"].to_numpy() == np.arange(len(mp))).all()):
        raise RuntimeError("mother pool row_uid order mismatch")

    prim_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_primary_60m_source_contract_parquets"]}
    sub_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_causal_subbar_contract_parquets"]}

    n_rows = len(mp)
    ncols_static = {}
    feat = {}
    def _alloc(name: str, k: int) -> None:
        feat[name] = np.zeros((n_rows, k), dtype=np.float64)
    _alloc("seg32", 12); _alloc("seg32_mask", 1)
    _alloc("ep32", 4)
    _alloc("seg128", 12); _alloc("seg128_mask", 1)
    _alloc("micro", 7)
    _alloc("shape_pace", 10)
    contract_key = np.full(n_rows, -1, dtype=np.int64)

    panel_parts: List[Any] = []
    recon = {"rows_checked": 0, "close_ts_mismatch": 0, "close_px_max_abs_err": 0.0, "atr60_max_rel_err": 0.0,
             "disp16_max_abs_err": 0.0, "pos20_max_abs_err": 0.0, "mr16_max_abs_err": 0.0}
    parity = []
    mirror_max = 0.0
    prefix_max = 0.0
    max_close_ts = 0
    sub_stats = {"bars_with_ge2_subbars": 0, "bars_missing_5m": 0, "bars_15m_fallback": 0, "subbar_causal_violations": 0}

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
        atr60 = _rolling_atr(O, H, L, C, 60, np)
        panel_parts.append(pd.DataFrame({
            "contract_key": np.full(len(C), ck, dtype=np.int64), "symbol": sym, "contract_id": cid,
            "bar_idx": np.arange(len(C), dtype=np.int64), "open_ts": o_ts, "close_ts": c_ts,
            "open": O, "high": H, "low": L, "close": C, "atr60": atr60,
        }))
        contract_key[row_idx] = ck

        t = mp["bar_idx_strict"].to_numpy(np.int64)[row_idx]
        side = mp["side"].to_numpy(np.int64)[row_idx]
        A = atr60[t]
        # ---- exact reconciliation vs U20 mother pool ----
        recon["rows_checked"] += int(len(row_idx))
        recon["close_ts_mismatch"] += int(np.sum(c_ts[t] != mp["close_ts"].to_numpy(np.int64)[row_idx]))
        recon["close_px_max_abs_err"] = max(recon["close_px_max_abs_err"], float(np.max(np.abs(C[t] - mp["close_px"].to_numpy()[row_idx]))))
        a_mp = mp["atr60"].to_numpy()[row_idx]
        recon["atr60_max_rel_err"] = max(recon["atr60_max_rel_err"], float(np.max(np.abs(A - a_mp) / a_mp)))
        d16 = side * (C[t] - C[t - 16]) / A
        recon["disp16_max_abs_err"] = max(recon["disp16_max_abs_err"], float(np.max(np.abs(d16 - mp["disp_16"].to_numpy()[row_idx]))))
        mx20 = fnp.rolling_max(H, 20)[t]
        mn20 = fnp.rolling_min(L, 20)[t]
        sp20 = mx20 - mn20
        pos20 = np.where(sp20 > 0, side * (2.0 * (C[t] - mn20) / np.where(sp20 > 0, sp20, 1.0) - 1.0), 0.0)
        recon["pos20_max_abs_err"] = max(recon["pos20_max_abs_err"], float(np.max(np.abs(pos20 - mp["signed_pos20"].to_numpy()[row_idx]))))
        rng = H - L
        mr16 = np.array([np.mean(rng[x - 15: x + 1]) for x in t]) / A
        recon["mr16_max_abs_err"] = max(recon["mr16_max_abs_err"], float(np.max(np.abs(mr16 - mp["mean_range_16_atr"].to_numpy()[row_idx]))))

        # ---- static candidate features ----
        trip32, m32 = fnp.segment_triples_np(H, L, C, t, side, A, 4, 8)
        trip128, m128 = fnp.segment_triples_np(H, L, C, t, side, A, 4, 32)
        feat["seg32"][row_idx] = trip32
        feat["seg32_mask"][row_idx, 0] = m32
        feat["seg128"][row_idx] = trip128
        feat["seg128_mask"][row_idx, 0] = m128
        feat["ep32"][row_idx] = fnp.endpoint32_np(H, L, C, t, side, A)
        feat["shape_pace"][row_idx] = fnp.ev11_shape_pace_np(C, t, side, A)

        # ---- causal closed 5m micro summaries inside bar t ----
        if s_item["source_path"] == p_item["source_path"]:
            df_s = df_p
        else:
            df_s = _read_contract(s_item["source_path"], sym, wl_parquets, pq, pd)
        sub_min = int(s_item["subbar_minutes"])
        sot, sct, so, sh, sl, sc = _subbars(df_s, sub_min, np)
        left = np.searchsorted(sot, o_ts, side="left")
        right = np.searchsorted(sct, c_ts, side="right")
        uniq_t = np.unique(t)
        micro_raw: Dict[int, Tuple[float, ...]] = {}
        for bi in uniq_t.tolist():
            lo_i, hi_i = int(left[bi]), int(right[bi])
            subs = []
            for k in range(lo_i, hi_i):
                if int(sot[k]) < int(o_ts[bi]) or int(sct[k]) > int(c_ts[bi]):
                    sub_stats["subbar_causal_violations"] += 1
                    continue
                subs.append((float(so[k]), float(sh[k]), float(sl[k]), float(sc[k])))
            if len(subs) >= 2:
                sub_stats["bars_with_ge2_subbars"] += 1
                if sub_min != 5:
                    sub_stats["bars_15m_fallback"] += 1
            else:
                sub_stats["bars_missing_5m"] += 1
            micro_raw[bi] = tuple(subs)
        for loc, (bi, sd, a_) in enumerate(zip(t.tolist(), side.tolist(), A.tolist())):
            m = pc.micro5m_features(micro_raw[bi], int(sd), float(a_))
            feat["micro"][row_idx[loc]] = [m[k] for k in ("m5_hbl_order_s", "m5_path_eff_s", "m5_exc_ratio_s",
                                                           "m5u_mean_range", "m5u_max_range", "m5u_abs_body_sum",
                                                           "m5_mask_missing")]

        # ---- pure-Python parity + mirror + prefix-tamper spot check (first train long row with t >= 300) ----
        cand = [i for i, (tt_, sd_) in enumerate(zip(t.tolist(), side.tolist()))
                if sd_ == 1 and tt_ >= 300 and int(c_ts[tt_]) < pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE]
        if cand and len(parity) < 40 and not any(p["symbol"] == sym for p in parity[-3:]):
            i0 = cand[0]
            tt_ = int(t[i0])
            a_ = float(A[i0])
            Ol, Hl, Ll, Cl = O.tolist(), H.tolist(), L.tolist(), C.tolist()
            ref_seg, _ = pc.segment_triples(Hl, Ll, Cl, tt_, 1, a_)
            ref_128, _ = pc.segment_triples(Hl, Ll, Cl, tt_, 1, a_, 4, 32)
            ref_ep = pc.endpoint32(Hl, Ll, Cl, tt_, 1, a_)
            ref_sp = pc.ev11_shape_pace(Cl, tt_, 1, a_)
            ref_sp_v = [ref_sp[k] for k in pc.EV11_SHAPE_COLS + pc.EV11_PACE_COLS]
            ref_mi = pc.micro5m_features(micro_raw[tt_], 1, a_)
            ref_mi_v = [ref_mi[k] for k in ("m5_hbl_order_s", "m5_path_eff_s", "m5_exc_ratio_s", "m5u_mean_range",
                                             "m5u_max_range", "m5u_abs_body_sum", "m5_mask_missing")]
            vec = np.concatenate([trip32[i0], trip128[i0], feat["ep32"][row_idx[i0]], feat["shape_pace"][row_idx[i0]],
                                  feat["micro"][row_idx[i0]]])
            ref = np.array(ref_seg + ref_128 + ref_ep + ref_sp_v + ref_mi_v)
            par_err = float(np.max(np.abs(vec - ref)))
            # mirror: reflect about C_t, side -> -1 (micro sub-bars reflected likewise)
            c_ref = Cl[tt_]
            Om, Hm, Lm, Cm = pc.mirror_ohlc(Ol, Hl, Ll, Cl, c_ref)
            subs_m = tuple((2 * c_ref - o_, 2 * c_ref - l_, 2 * c_ref - h_, 2 * c_ref - c_) for (o_, h_, l_, c_) in micro_raw[tt_])
            mir_seg, _ = pc.segment_triples(Hm, Lm, Cm, tt_, -1, a_)
            mir_128, _ = pc.segment_triples(Hm, Lm, Cm, tt_, -1, a_, 4, 32)
            mir_ep = pc.endpoint32(Hm, Lm, Cm, tt_, -1, a_)
            mir_sp = pc.ev11_shape_pace(Cm, tt_, -1, a_)
            mir_mi = pc.micro5m_features(subs_m, -1, a_)
            mir = np.array(mir_seg + mir_128 + mir_ep + [mir_sp[k] for k in pc.EV11_SHAPE_COLS + pc.EV11_PACE_COLS]
                           + [mir_mi[k] for k in ("m5_hbl_order_s", "m5_path_eff_s", "m5_exc_ratio_s", "m5u_mean_range",
                                                  "m5u_max_range", "m5u_abs_body_sum", "m5_mask_missing")])
            mirror_max = max(mirror_max, float(np.max(np.abs(mir - ref))))
            # prefix tamper: corrupt every bar after t
            Ot, Ht, Lt, Ct = (list(x) for x in (Ol, Hl, Ll, Cl))
            for j in range(tt_ + 1, len(Ct)):
                Ot[j] *= 7.77; Ht[j] *= 9.99; Lt[j] *= 0.11; Ct[j] *= 3.33
            tam = np.array(pc.segment_triples(Ht, Lt, Ct, tt_, 1, a_)[0] + pc.segment_triples(Ht, Lt, Ct, tt_, 1, a_, 4, 32)[0]
                           + pc.endpoint32(Ht, Lt, Ct, tt_, 1, a_)
                           + [pc.ev11_shape_pace(Ct, tt_, 1, a_)[k] for k in pc.EV11_SHAPE_COLS + pc.EV11_PACE_COLS])
            prefix_max = max(prefix_max, float(np.max(np.abs(tam - ref[: len(tam)]))))
            parity.append({"symbol": sym, "contract_id": cid, "bar_idx": tt_, "max_parity_abs_err": par_err})
        ck += 1

    panel = pd.concat(panel_parts, ignore_index=True)
    out_dir = SANDBOX_DIR / "d_only_local"
    out_dir.mkdir(parents=True, exist_ok=True)
    panel_pq = out_dir / "pkg03_bar_panel.parquet"
    panel.to_parquet(panel_pq, index=False, compression="snappy")

    cols: Dict[str, Any] = {
        "row_uid": mp["row_uid"].to_numpy(np.int64),
        "contract_key": contract_key,
        "bar_idx": mp["bar_idx_strict"].to_numpy(np.int64),
        "side": mp["side"].to_numpy(np.int64),
    }
    for k, name in enumerate(pc.EV10_SEG_COLS):
        cols["s32_" + name] = feat["seg32"][:, k]
    cols["s32_mask_missing"] = feat["seg32_mask"][:, 0]
    for k, name in enumerate(pc.EV10_SEG_COLS):
        cols["s128_" + name] = feat["seg128"][:, k]
    cols["s128_mask_missing"] = feat["seg128_mask"][:, 0]
    for k, name in enumerate(pc.ENDPOINT32_COLS):
        cols[name] = feat["ep32"][:, k]
    for k, name in enumerate(("m5_hbl_order_s", "m5_path_eff_s", "m5_exc_ratio_s", "m5u_mean_range", "m5u_max_range",
                              "m5u_abs_body_sum", "m5_mask_missing")):
        cols[name] = feat["micro"][:, k]
    for k, name in enumerate(pc.EV11_SHAPE_COLS + pc.EV11_PACE_COLS):
        cols[name] = feat["shape_pace"][:, k]
    rows_df = pd.DataFrame(cols)
    if int((rows_df["contract_key"] < 0).sum()) != 0:
        raise RuntimeError("unmapped rows")
    num = rows_df.drop(columns=["row_uid", "contract_key", "bar_idx", "side"]).to_numpy()
    if not bool(np.all(np.isfinite(num))):
        raise RuntimeError("non-finite static feature")
    rows_pq = out_dir / "pkg03_rows.parquet"
    rows_df.to_parquet(rows_pq, index=False, compression="snappy")

    def _sha(p: Path) -> str:
        hh = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                hh.update(chunk)
        return hh.hexdigest()

    exact = (recon["close_ts_mismatch"] == 0 and recon["close_px_max_abs_err"] == 0.0 and recon["atr60_max_rel_err"] < 1e-12
             and recon["disp16_max_abs_err"] < 1e-9 and recon["pos20_max_abs_err"] < 1e-9 and recon["mr16_max_abs_err"] < 1e-9)
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    AUDIT_CONTROLLER.dump_trace_jsonl(trace_out, append=True)
    res = {
        "status": "PANEL_BUILT_OK" if exact else "PANEL_RECONCILIATION_FAILED",
        "u20_reconciliation_exact": bool(exact),
        "u20_reconciliation": recon,
        "contracts_built": ck,
        "panel_bars": int(len(panel)),
        "max_close_ts_shanghai": max_close_ts,
        "max_close_ts_lt_cutoff": bool(max_close_ts < D_CUTOFF_SHANGHAI_EXCLUSIVE),
        "subbar_stats": sub_stats,
        "parity_spot_checks": parity,
        "max_parity_abs_err": max(p["max_parity_abs_err"] for p in parity) if parity else None,
        "mirror_symmetry_max_abs_err": mirror_max,
        "prefix_truncation_tamper_max_abs_err": prefix_max,
        "seg128_missing_rows": int(feat["seg128_mask"].sum()),
        "seg32_missing_rows": int(feat["seg32_mask"].sum()),
        "micro_missing_rows": int(feat["micro"][:, 6].sum()),
        "panel_parquet": {"path": pc.SANDBOX_REL + "/d_only_local/pkg03_bar_panel.parquet", "rows": int(len(panel)),
                          "sha256": _sha(panel_pq), "gitignored": True},
        "rows_parquet": {"path": pc.SANDBOX_REL + "/d_only_local/pkg03_rows.parquet", "rows": int(len(rows_df)),
                         "columns": list(rows_df.columns), "sha256": _sha(rows_pq), "gitignored": True},
        "outcome_columns_materialised": 0,
        "audit_summary": AUDIT_CONTROLLER.summary(),
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 3),
        "peak_rss_bytes": _rss_bytes(),
    }
    sys.stdout.write(json.dumps(res, sort_keys=True))


if __name__ == "__main__":
    main()
