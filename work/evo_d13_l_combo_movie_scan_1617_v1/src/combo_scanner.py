"""Vectorized 4-TF 4-layer MA movie combo scanner, ablations, and backward forensics."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from pathlib import Path
import time
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from features_and_rulers import (
    ACT_PAIRS, ACT_TYPES, BG_PAIRS, BG_STATES, K_GRID, K_STATES, ME_LEVELS,
    PAD_GAP, REFRACTORY_BARS, UNIQUE_TRIPLES, VALID_PAIR_COMBOS,
    compute_segment_causal_signals, compute_segment_rulers, effective_c, refractory_dedup,
)
from intake_multitf_1617 import CUTOFF_TS, ME_CLEAN, ME_MODERATE, ME_SPIKY_TINY

ALL_ME_SLICES: Tuple[str, ...] = ("ALL_BARS", "ME_CLEAN", "ME_SPIKY_TINY")
TFS: Tuple[str, ...] = ("5m", "15m", "30m", "60m")
PRIMARY_ACTS: Tuple[str, ...] = (
    "MOV_CROSS_HOLD", "MOV_CASCADE_CROSS", "MOV_SMOOTH_S",
    "MOV_UGLY_S", "MOV_PRIOR_STEEP_REL", "MOV_PULL_MA_FOLLOW",
)
CANONICAL_TRIPLE = (10, 20, 35)


def _pack_bits(mask: np.ndarray) -> np.ndarray:
    pad = (-len(mask)) % 64
    if pad:
        mask = np.concatenate([mask, np.zeros(pad, dtype=bool)])
    return np.packbits(mask, bitorder="little").view(np.uint64)


def _unpack_nonzero(packed: np.ndarray, total_len: int) -> np.ndarray:
    nz = np.flatnonzero(packed)
    if len(nz) == 0:
        return np.empty(0, dtype=np.int64)
    bits = np.unpackbits(packed[nz].view(np.uint8), bitorder="little").reshape(len(nz), 64)
    wi, bi = np.nonzero(bits)
    pos = nz[wi].astype(np.int64) * 64 + bi.astype(np.int64)
    return pos[pos < total_len] if (len(pos) and pos[-1] >= total_len) else pos


def _any_in_prev30(mask: np.ndarray) -> np.ndarray:
    cs = np.concatenate([[0], np.cumsum(mask.astype(np.int32))])
    idx = np.arange(len(mask), dtype=np.int32)
    return (cs[idx + 1] - cs[np.maximum(0, idx - 29)]) > 0


def _pad_cat(arrays: List[np.ndarray], fill, dtype) -> np.ndarray:
    pad = np.full(PAD_GAP, fill, dtype=dtype)
    parts = [x for a in arrays for x in (a.astype(dtype, copy=False), pad)]
    return np.concatenate(parts) if parts else np.empty(0, dtype=dtype)


def _build_segment_bundle(args: Tuple[str, str, pd.DataFrame, int]) -> Dict:
    sym, seg_id, seg_df, sym_code = args
    n = len(seg_df)
    seg_out = {"symbol": sym, "segment_id": seg_id, "sym_code": sym_code, "n": n, "dirs": {}}
    c_arr = seg_df["close"].to_numpy(dtype=np.float64)
    a_arr = seg_df["atr60"].to_numpy(dtype=np.float64)
    o_ts = seg_df["open_ts"].to_numpy(dtype=np.int64)
    c_ts = seg_df["close_ts"].to_numpy(dtype=np.int64)
    me_arr = seg_df["me_code"].to_numpy(dtype=np.int8)
    a_pos = np.isfinite(a_arr) & (a_arr > 0.0)
    a_s = np.where(a_pos, a_arr, np.nan)

    for s in (1, -1):
        sig = compute_segment_causal_signals(seg_df, s)
        rul = compute_segment_rulers(seg_df, s, sig["mas"], sig["d1"])
        unc = rul["uncensored"]

        m10, m20, m35 = sig["mas"][10], sig["mas"][20], sig["mas"][35]
        bg35_sup = (
            sig["bg_masks"][((35, 60), "BG_THIN_RAIL")]
            | sig["bg_masks"][((35, 60), "BG_FAN_OPEN")]
            | sig["bg_masks"][((35, 60), "BG_FRESH_RELAY")]
        )
        pre30_src = {
            "PRE30_ME_CLEAN": sig["me_masks"]["ME_CLEAN"],
            "PRE30_BG_THIN_RAIL_35_60": sig["bg_masks"][((35, 60), "BG_THIN_RAIL")],
            "PRE30_BG_FAN_OPEN_35_60": sig["bg_masks"][((35, 60), "BG_FAN_OPEN")],
            "PRE30_BG_FRESH_RELAY_35_60": sig["bg_masks"][((35, 60), "BG_FRESH_RELAY")],
            "PRE30_BG_THIN_RAIL_60_120": sig["bg_masks"][((60, 120), "BG_THIN_RAIL")],
            "PRE30_BG_FAN_OPEN_60_120": sig["bg_masks"][((60, 120), "BG_FAN_OPEN")],
            "PRE30_BG_FRESH_RELAY_60_120": sig["bg_masks"][((60, 120), "BG_FRESH_RELAY")],
            "PRE30_CROSS_HOLD_10_20_K5": sig["act_pair_masks"][((10, 20), "MOV_CROSS_HOLD", 5)],
            "PRE30_CROSS_HOLD_20_35_K5": sig["act_pair_masks"][((20, 35), "MOV_CROSS_HOLD", 5)],
            "PRE30_CASCADE_10_20_ON_35_60": sig["act_cascade_masks"][((35, 60), (10, 20), 5)],
            "PRE30_CASCADE_20_35_ON_60_120": sig["act_cascade_masks"][((60, 120), (20, 35), 5)],
            "PRE30_SMOOTH_S_10_20_35": sig["act_triple_masks"][((10, 20, 35), "MOV_SMOOTH_S", 5)],
            "PRE30_UGLY_S_10_20_35": sig["act_triple_masks"][((10, 20, 35), "MOV_UGLY_S", 5)],
            "PRE30_PRIOR_STEEP_REL_10_20": sig["act_pair_masks"][((10, 20), "MOV_PRIOR_STEEP_REL", 5)],
            "PRE30_PULL_MA_FOLLOW_10_20": sig["act_pair_masks"][((10, 20), "MOV_PULL_MA_FOLLOW", 5)],
            "PRE30_PULL_NO_FOLLOW_10_20": sig["act_pair_masks"][((10, 20), "MOV_PULL_NO_FOLLOW", 5)],
            "PRE30_K_ON_RAIL_10_20": sig["k_pair_masks"][((10, 20), "K_ON_RAIL")],
            "PRE30_K_DIP_RECLAIM_10_20_35": sig["k_dip_masks"][(10, 20, 35)],
            "PRE30_K_OVEREXT_10_20": sig["k_pair_masks"][((10, 20), "K_OVEREXT")],
            "PRE30_CH10_20_X_BG35_60": sig["act_pair_masks"][((10, 20), "MOV_CROSS_HOLD", 5)] & bg35_sup,
        }
        pre30 = {name: (_any_in_prev30(m) & unc) for name, m in pre30_src.items()}
        pre30["T0_ME_CLEAN"] = sig["me_masks"]["ME_CLEAN"] & unc
        pre30["T0_MA_SQUEEZE_10_35"] = a_pos & (np.abs(m10 - m35) / a_s <= 0.35) & unc
        pre30["T0_ALIGNED_10_20_35"] = a_pos & (s * (m10 - m20) > 0.0) & (s * (m20 - m35) > 0.0) & unc
        pre30["T0_COUNTER_BELOW_MA20"] = a_pos & (s * (c_arr - m20) < 0.0) & unc

        r2w_ep = refractory_dedup(np.flatnonzero(rul["r2_h64_wide"] & (np.arange(n) >= 64)), REFRACTORY_BARS)
        neg_idx = np.flatnonzero(unc & (~rul["r2_h64_wide"]) & (np.arange(n) >= 64))
        neg_ep = neg_idx[::120] if len(neg_idx) else np.empty(0, dtype=np.int64)
        traj_items, ma_sel = [], [sig["mas"][p] for p in (3, 5, 10, 20, 60)]
        for lbl, ep_arr in ((1, r2w_ep), (0, neg_ep)):
            for ti in ep_arr:
                ti, at, ct = int(ti), float(a_arr[int(ti)]), float(c_arr[int(ti)])
                if not np.isfinite(at) or at <= 0.0:
                    continue
                pre_c = (s * (c_arr[ti - 63 : ti + 1] - ct) / at).astype(np.float32)
                post_c = (s * (c_arr[ti + 1 : ti + 65] - ct) / at).astype(np.float32)
                pre_ma = np.stack([(s * (mk[ti - 63 : ti + 1] - ct) / at).astype(np.float32) for mk in ma_sel], axis=-1)
                if np.all(np.isfinite(pre_c)) and np.all(np.isfinite(post_c)) and np.all(np.isfinite(pre_ma)):
                    traj_items.append((
                        lbl, sym, seg_id, s, int(o_ts[ti]), int(c_ts[ti]), int(rul["max_fwd_close_ts"][ti]),
                        int(me_arr[ti]), bool(rul["r2_h32"][ti]), bool(rul["r2_h64_wide"][ti]),
                        float(rul["mfe64"][ti]), float(rul["mae64"][ti]), pre_c, post_c, pre_ma,
                    ))

        seg_out["dirs"][s] = {
            "me_u": {k: v & unc for k, v in sig["me_masks"].items()},
            "bg_u": {k: v & unc for k, v in sig["bg_masks"].items()},
            "ap_u": {k: v & unc for k, v in sig["act_pair_masks"].items()},
            "at_u": {k: v & unc for k, v in sig["act_triple_masks"].items()},
            "ac_u": {k: v & unc for k, v in sig["act_cascade_masks"].items()},
            "kp_u": {k: v & unc for k, v in sig["k_pair_masks"].items()},
            "kd_u": {k: v & unc for k, v in sig["k_dip_masks"].items()},
            "pre30": pre30, "unc": unc, "r2_h32": rul["r2_h32"], "r2_h64_wide": rul["r2_h64_wide"],
            "mfe64_ge35": rul["mfe64_ge35"], "mae64": rul["mae64"], "r1_20": rul["r1_20"],
            "r1_40": rul["r1_40"], "r1_streak": rul["r1_streak"], "r3_16": rul["r3_16"],
            "traj_items": traj_items,
        }
    return seg_out


def _scan_tf(tf: str, priv_dir: Path) -> Tuple[pd.DataFrame, Dict, Dict, List]:
    t0 = time.time()
    df = pq.read_table(priv_dir / f"bars_{tf}_1617.parquet").to_pandas()
    assert int(df["close_ts"].max()) < CUTOFF_TS
    syms = sorted(df["symbol"].unique().tolist())
    sym_to_id, n_syms_total = {s: i for i, s in enumerate(syms)}, len(syms)
    seg_tasks = [
        (str(sym), str(seg_id), g.sort_values("close_ts").reset_index(drop=True), sym_to_id[str(sym)])
        for (sym, seg_id), g in df.groupby(["symbol", "segment_id"], sort=True)
    ]
    with ProcessPoolExecutor(max_workers=8) as ex:
        bundles = list(ex.map(_build_segment_bundle, seg_tasks))

    blocks = [b["dirs"][s] for b in bundles for s in (1, -1)]
    sym_flat = _pad_cat([np.full(b["n"], b["sym_code"], dtype=np.int16) for b in bundles for _ in (1, -1)], -1, np.int16)
    total_len = len(sym_flat)

    unc_flat = _pad_cat([bl["unc"] for bl in blocks], False, bool)
    r2_32_flat = _pad_cat([bl["r2_h32"] for bl in blocks], False, bool)
    r2_64_flat = _pad_cat([bl["r2_h64_wide"] for bl in blocks], False, bool)
    mfe35_flat = _pad_cat([bl["mfe64_ge35"] for bl in blocks], False, bool)
    mae64_flat = _pad_cat([bl["mae64"] for bl in blocks], np.nan, np.float32)

    r1_20_flat = {tr: _pad_cat([bl["r1_20"][tr] for bl in blocks], False, bool) for tr in UNIQUE_TRIPLES}
    r1_40_flat = {tr: _pad_cat([bl["r1_40"][tr] for bl in blocks], False, bool) for tr in UNIQUE_TRIPLES}
    r1_st_flat = {tr: _pad_cat([bl["r1_streak"][tr] for bl in blocks], 0, np.int16) for tr in UNIQUE_TRIPLES}
    r3_16_flat = {tr: _pad_cat([bl["r3_16"][tr] for bl in blocks], False, bool) for tr in UNIQUE_TRIPLES}

    me_bool = {m: _pad_cat([bl["me_u"][m] for bl in blocks], False, bool) for m in ALL_ME_SLICES}
    me_bits = {m: _pack_bits(v) for m, v in me_bool.items()}
    bg_bits = {(bp, bs): _pack_bits(_pad_cat([bl["bg_u"][(bp, bs)] for bl in blocks], False, bool)) for bp in BG_PAIRS for bs in BG_STATES}
    ap_bits = {
        (ap, at, k): _pack_bits(_pad_cat([bl["ap_u"][(ap, at, k)] for bl in blocks], False, bool))
        for ap in ACT_PAIRS for at in ("MOV_CROSS_HOLD", "MOV_PRIOR_STEEP_REL", "MOV_PULL_MA_FOLLOW", "MOV_PULL_NO_FOLLOW") for k in K_GRID
    }
    at_bits = {
        (tr, at, k): _pack_bits(_pad_cat([bl["at_u"][(tr, at, k)] for bl in blocks], False, bool))
        for tr in UNIQUE_TRIPLES for at in ("MOV_SMOOTH_S", "MOV_UGLY_S") for k in K_GRID
    }
    ac_bits = {(bg, ap, k): _pack_bits(_pad_cat([bl["ac_u"][(bg, ap, k)] for bl in blocks], False, bool)) for bg, ap in VALID_PAIR_COMBOS for k in K_GRID}
    kp_bits = {(ap, ks): _pack_bits(_pad_cat([bl["kp_u"][(ap, ks)] for bl in blocks], False, bool)) for ap in ACT_PAIRS for ks in ("K_ON_RAIL", "K_OVEREXT")}
    kd_bits = {tr: _pack_bits(_pad_cat([bl["kd_u"][tr] for bl in blocks], False, bool)) for tr in UNIQUE_TRIPLES}

    # Exact (ME, triple) base rates
    base_rates: Dict[str, Dict] = {}
    for m_name in ALL_ME_SLICES:
        m_idx = np.flatnonzero(me_bool[m_name])
        mfe_sub = m_idx[mfe35_flat[m_idx]]
        mv = mae64_flat[mfe_sub]
        mv = mv[np.isfinite(mv)]
        triples_d = {
            f"{tr[0]}_{tr[1]}_{tr[2]}": {
                "r1_rate": float(r1_20_flat[tr][m_idx].mean()) if len(m_idx) else 0.0,
                "r1_40_rate": float(r1_40_flat[tr][m_idx].mean()) if len(m_idx) else 0.0,
                "r1_streak_p50": float(np.median(r1_st_flat[tr][m_idx])) if len(m_idx) else 0.0,
                "r3_rate": float(r3_16_flat[tr][m_idx].mean()) if len(m_idx) else 0.0,
            }
            for tr in UNIQUE_TRIPLES
        }
        base_rates[m_name] = {
            "n_uncensored_dir_slots": int(len(m_idx)),
            "r2_h32_rate": float(r2_32_flat[m_idx].mean()) if len(m_idx) else 0.0,
            "r2_h64_rate": float(r2_64_flat[m_idx].mean()) if len(m_idx) else 0.0,
            "mfe64_ge35_count": int(len(mfe_sub)),
            "mae_nat_p50": float(np.median(mv)) if len(mv) else float("nan"),
            "mae_nat_p75": float(np.quantile(mv, 0.75)) if len(mv) else float("nan"),
            "triples": triples_d,
        }

    # Ch.1 per-symbol summary
    act_df = df[df["is_active"] & (df["me_code"] >= 0)]
    sym_table = {}
    canon_key = f"{CANONICAL_TRIPLE[0]}_{CANONICAL_TRIPLE[1]}_{CANONICAL_TRIPLE[2]}"
    for sym, g in act_df.groupby("symbol", sort=True):
        sid = sym_to_id[sym]
        s_all = np.flatnonzero(me_bool["ALL_BARS"] & (sym_flat == sid))
        s_cln = np.flatnonzero(me_bool["ME_CLEAN"] & (sym_flat == sid))
        s_mae = mae64_flat[s_all[mfe35_flat[s_all]]]
        s_mae = s_mae[np.isfinite(s_mae)]
        sym_table[sym] = {
            "n_active_valid": int(len(g)), "n_uncensored_dir_slots": int(len(s_all)),
            "me_clean_pct": round(float((g["me_code"] == ME_CLEAN).mean()) * 100.0, 2),
            "me_moderate_pct": round(float((g["me_code"] == ME_MODERATE).mean()) * 100.0, 2),
            "me_spiky_pct": round(float((g["me_code"] == ME_SPIKY_TINY).mean()) * 100.0, 2),
            "amp_ticks_p50": round(float(g["amp_ticks"].median()), 2),
            "body_ratio_p50": round(float(g["body_ratio_w20"].median()), 4),
            "er_w20_p50": round(float(g["er_w20"].median()), 4),
            "zero_range_p50": round(float(g["zero_range_w20"].median()), 4),
            "base_r1_all": round(float(r1_20_flat[CANONICAL_TRIPLE][s_all].mean()) * 100.0, 2) if len(s_all) else 0.0,
            "base_r2_h32_all": round(float(r2_32_flat[s_all].mean()) * 100.0, 2) if len(s_all) else 0.0,
            "base_r2_h64_all": round(float(r2_64_flat[s_all].mean()) * 100.0, 2) if len(s_all) else 0.0,
            "base_r3_all": round(float(r3_16_flat[CANONICAL_TRIPLE][s_all].mean()) * 100.0, 2) if len(s_all) else 0.0,
            "base_r2_h32_clean": round(float(r2_32_flat[s_cln].mean()) * 100.0, 2) if len(s_cln) else 0.0,
            "base_r2_h64_clean": round(float(r2_64_flat[s_cln].mean()) * 100.0, 2) if len(s_cln) else 0.0,
            "mae_nat_p50": round(float(np.median(s_mae)), 3) if len(s_mae) else None,
            "mae_nat_p75": round(float(np.quantile(s_mae, 0.75)), 3) if len(s_mae) else None,
        }

    # Ch.6 Backward Forensics on ALL deduplicated uncensored R2_H64_WIDE == 1 episodes
    r2w_pos = refractory_dedup(np.flatnonzero(r2_64_flat), REFRACTORY_BARS)
    r2w_neg = np.flatnonzero(unc_flat & (~r2_64_flat))
    forensics = {"n_r2w_true_episodes": int(len(r2w_pos)), "n_non_trend_slots": int(len(r2w_neg)), "structures": {}}
    for pname in blocks[0]["pre30"].keys():
        pf = _pad_cat([bl["pre30"][pname] for bl in blocks], False, bool)
        pr = float(pf[r2w_pos].mean()) if len(r2w_pos) else 0.0
        nr = float(pf[r2w_neg].mean()) if len(r2w_neg) else 0.0
        forensics["structures"][pname] = {
            "pos_count": int(pf[r2w_pos].sum()) if len(r2w_pos) else 0,
            "pos_rate": round(pr, 6), "neg_rate": round(nr, 6),
            "enrichment_lift": round(pr / nr, 4) if nr > 1e-9 else 0.0,
        }

    # 8-thread bit-packed 4-layer scan
    def _scan_pair(pair_item: Tuple[Tuple[int, int], Tuple[int, int]]) -> List[Tuple]:
        bg_pair, act_pair = pair_item
        tr = (act_pair[0], act_pair[1], effective_c(bg_pair, act_pair))
        tr_key = f"{tr[0]}_{tr[1]}_{tr[2]}"
        r1_20, r1_40, r1_st, r3_16 = r1_20_flat[tr], r1_40_flat[tr], r1_st_flat[tr], r3_16_flat[tr]
        bg_str, act_str = f"{bg_pair[0]}_{bg_pair[1]}", f"{act_pair[0]}_{act_pair[1]}"
        k_map = {"K_ON_RAIL": kp_bits[(act_pair, "K_ON_RAIL")], "K_DIP_RECLAIM": kd_bits[tr], "K_OVEREXT": kp_bits[(act_pair, "K_OVEREXT")]}
        rows: List[Tuple] = []
        for me_name in ALL_ME_SLICES:
            me_b, br = me_bits[me_name], base_rates[me_name]
            b_r1, b_r3 = br["triples"][tr_key]["r1_rate"], br["triples"][tr_key]["r3_rate"]
            b_r2_32, b_r2_64 = br["r2_h32_rate"], br["r2_h64_rate"]
            for bg_state in BG_STATES:
                mb = me_b & bg_bits[(bg_pair, bg_state)]
                if not np.any(mb):
                    continue
                for act_type in ACT_TYPES:
                    for k in K_GRID:
                        ab = at_bits[(tr, act_type, k)] if act_type in ("MOV_SMOOTH_S", "MOV_UGLY_S") else (
                            ac_bits[(bg_pair, act_pair, k)] if act_type == "MOV_CASCADE_CROSS" else ap_bits[(act_pair, act_type, k)]
                        )
                        mba = mb & ab
                        if not np.any(mba):
                            continue
                        for k_state in K_STATES:
                            inter = mba & k_map[k_state]
                            if not np.any(inter):
                                continue
                            ep = refractory_dedup(_unpack_nonzero(inter, total_len), REFRACTORY_BARS)
                            n_ep = len(ep)
                            if n_ep == 0:
                                continue
                            ep_syms = sym_flat[ep]
                            scnt = np.bincount(ep_syms, minlength=n_syms_total)
                            n_sym = int(np.count_nonzero(scnt))
                            r1_v, r2_32_v, r2_64_v, r3_v = r1_20[ep], r2_32_flat[ep], r2_64_flat[ep], r3_16[ep]
                            r1_r, r2_32_r, r2_64_r, r3_r = float(r1_v.mean()), float(r2_32_v.mean()), float(r2_64_v.mean()), float(r3_v.mean())
                            mfe_hit = ep[mfe35_flat[ep]]
                            n_mfe35 = len(mfe_hit)
                            mv = mae64_flat[mfe_hit] if n_mfe35 else None
                            n_sym_cons = sum(
                                1 for si in range(n_syms_total)
                                if scnt[si] >= 5 and ((r2_32_v[ep_syms == si].mean() > b_r2_32) or (r2_64_v[ep_syms == si].mean() > b_r2_64))
                            )
                            rows.append((
                                tf, me_name, bg_str, bg_state, act_str, act_type, int(k), k_state,
                                n_ep, n_sym, n_sym_cons,
                                r1_r, r1_r / b_r1 if b_r1 > 1e-9 else 0.0, float(r1_40[ep].mean()), float(np.median(r1_st[ep])),
                                r2_32_r, r2_32_r / b_r2_32 if b_r2_32 > 1e-9 else 0.0,
                                r2_64_r, r2_64_r / b_r2_64 if b_r2_64 > 1e-9 else 0.0,
                                r3_r, r3_r / b_r3 if b_r3 > 1e-9 else 0.0, n_mfe35,
                                float(np.median(mv)) if n_mfe35 else float("nan"),
                                float(np.quantile(mv, 0.75)) if n_mfe35 else float("nan"),
                            ))
        return rows

    with ThreadPoolExecutor(max_workers=8) as ex:
        all_rows = [r for chunk in ex.map(_scan_pair, VALID_PAIR_COMBOS) for r in chunk]
    cols = [
        "tf", "me_level", "bg_pair", "bg_state", "act_pair", "act_type", "k", "k_state",
        "n_ep", "n_sym", "n_sym_consistent",
        "r1_rate", "r1_lift", "r1_40_rate", "r1_streak_p50",
        "r2_h32_rate", "r2_h32_lift", "r2_h64_rate", "r2_h64_lift",
        "r3_rate", "r3_lift", "n_mfe64_ge35", "mae_nat_p50", "mae_nat_p75",
    ]
    grid_df = pd.DataFrame(all_rows, columns=cols)

    pos_t = [(tf,) + it for b in bundles for s in (1, -1) for it in b["dirs"][s]["traj_items"] if it[0] == 1]
    neg_t = [(tf,) + it for b in bundles for s in (1, -1) for it in b["dirs"][s]["traj_items"] if it[0] == 0]
    if len(pos_t) > 2000:
        pos_t = [pos_t[int(i * len(pos_t) / 2000.0)] for i in range(2000)]
    if len(neg_t) > 2000:
        neg_t = [neg_t[int(i * len(neg_t) / 2000.0)] for i in range(2000)]

    tf_ch1 = {
        "symbols": sym_table,
        "base_rates": {
            m: {
                "n_uncensored_dir_slots": base_rates[m]["n_uncensored_dir_slots"],
                "r2_h32_rate": round(base_rates[m]["r2_h32_rate"], 6),
                "r2_h64_rate": round(base_rates[m]["r2_h64_rate"], 6),
                "mfe64_ge35_count": base_rates[m]["mfe64_ge35_count"],
                "mae_nat_p50": round(base_rates[m]["mae_nat_p50"], 4) if np.isfinite(base_rates[m]["mae_nat_p50"]) else None,
                "mae_nat_p75": round(base_rates[m]["mae_nat_p75"], 4) if np.isfinite(base_rates[m]["mae_nat_p75"]) else None,
                "canonical_10_20_35_r1_rate": round(base_rates[m]["triples"][canon_key]["r1_rate"], 6),
                "canonical_10_20_35_r1_40_rate": round(base_rates[m]["triples"][canon_key]["r1_40_rate"], 6),
                "canonical_10_20_35_r1_streak_p50": round(base_rates[m]["triples"][canon_key]["r1_streak_p50"], 2),
                "canonical_10_20_35_r3_rate": round(base_rates[m]["triples"][canon_key]["r3_rate"], 6),
            }
            for m in ALL_ME_SLICES
        },
        "elapsed_sec": round(time.time() - t0, 2),
        "non_empty_combo_rows": int(len(grid_df)),
    }
    return grid_df, tf_ch1, forensics, pos_t + neg_t


def _extract_stable_plateaus(grid: pd.DataFrame) -> Dict:
    sub = grid[grid["me_level"].isin(ME_LEVELS) & grid["act_type"].isin(PRIMARY_ACTS)].copy()
    sub["r2_best_lift"] = np.maximum(sub["r2_h32_lift"], sub["r2_h64_lift"])
    sub["struct_best_lift"] = np.maximum(sub["r1_lift"], sub["r3_lift"])
    sub["pass_k"] = (sub["n_ep"] >= 60) & (sub["n_sym"] >= 5) & (sub["r2_best_lift"] >= 1.35) & (sub["struct_best_lift"] >= 1.35)

    group_cols = ["tf", "me_level", "bg_pair", "bg_state", "act_pair", "act_type", "k_state"]
    plateaus, near_miss = [], []
    thresh_sens = {f"{t:.2f}x": {tf: 0 for tf in TFS} for t in (1.35, 1.30, 1.25, 1.20)}

    def _pack(key, gp: pd.DataFrame, run_ks: List[int], tier: str) -> Dict:
        a1, a23, a26, a2b, a3 = (
            float(gp["r1_lift"].mean()), float(gp["r2_h32_lift"].mean()),
            float(gp["r2_h64_lift"].mean()), float(gp["r2_best_lift"].mean()), float(gp["r3_lift"].mean()),
        )
        m50, m75 = gp["mae_nat_p50"].dropna(), gp["mae_nat_p75"].dropna()
        return {
            "tier": tier, "tf": key[0], "me_level": key[1], "bg_pair": key[2], "bg_state": key[3],
            "act_pair": key[4], "act_type": key[5], "k_state": key[6],
            "k_plateau": run_ks, "k_plateau_len": len(run_ks),
            "min_r2_best_lift": round(float(gp["r2_best_lift"].min()), 4),
            "n_ep_min": int(gp["n_ep"].min()), "n_ep_max": int(gp["n_ep"].max()), "n_ep_mean": round(float(gp["n_ep"].mean()), 1),
            "n_sym_min": int(gp["n_sym"].min()), "n_sym_consistent_mean": round(float(gp["n_sym_consistent"].mean()), 1),
            "r1_rate_pct": round(float(gp["r1_rate"].mean()) * 100.0, 2), "r1_lift": round(a1, 3),
            "r1_40_rate_pct": round(float(gp["r1_40_rate"].mean()) * 100.0, 2), "r1_streak_p50": round(float(gp["r1_streak_p50"].mean()), 1),
            "r2_h32_rate_pct": round(float(gp["r2_h32_rate"].mean()) * 100.0, 2), "r2_h32_lift": round(a23, 3),
            "r2_h64_rate_pct": round(float(gp["r2_h64_rate"].mean()) * 100.0, 2), "r2_h64_lift": round(a26, 3),
            "r3_rate_pct": round(float(gp["r3_rate"].mean()) * 100.0, 2), "r3_lift": round(a3, 3),
            "mae_nat_p50": round(float(m50.mean()), 3) if len(m50) else None,
            "mae_nat_p75": round(float(m75.mean()), 3) if len(m75) else None,
            "plateau_geo_lift": round(float((max(a1, 0.01) * max(a2b, 0.01) * max(a3, 0.01)) ** (1.0 / 3.0)), 4),
        }

    for key, g in sub.groupby(group_cols, sort=False):
        if len(g) < 3:
            continue
        g = g.sort_values("k")
        for thr in (1.35, 1.30, 1.25, 1.20):
            pk = (g["n_ep"] >= 60) & (g["n_sym"] >= 5) & (g["r2_best_lift"] >= thr) & (g["struct_best_lift"] >= thr)
            ks = sorted(g.loc[pk, "k"].astype(int).tolist())
            if len(ks) >= 3:
                ki = [K_GRID.index(x) for x in ks]
                if any(ki[j + 2] - ki[j] == 2 for j in range(len(ki) - 2)):
                    thresh_sens[f"{thr:.2f}x"][key[0]] += 1

        pass_ks = sorted(g.loc[g["pass_k"], "k"].astype(int).tolist())
        best_run: List[int] = []
        if len(pass_ks) >= 3:
            k_idx = [K_GRID.index(kv) for kv in pass_ks]
            cur = [K_GRID[k_idx[0]]]
            for i in range(1, len(k_idx)):
                cur = cur + [K_GRID[k_idx[i]]] if k_idx[i] == k_idx[i - 1] + 1 else [K_GRID[k_idx[i]]]
                if len(cur) > len(best_run):
                    best_run = cur
            if len(cur) > len(best_run):
                best_run = cur
        if len(best_run) >= 3:
            plateaus.append(_pack(key, g[g["k"].isin(best_run)], best_run, "PASS_STRICT_1.35X"))
        else:
            best_nm = None
            for win in ([3, 5, 8], [5, 8, 12]):
                dw = g[g["k"].isin(win)]
                if len(dw) == 3 and (dw["n_ep"] >= 60).all() and (dw["n_sym"] >= 5).all() and (dw["struct_best_lift"] >= 1.35).all():
                    mr2 = float(dw["r2_best_lift"].min())
                    if mr2 >= 1.20 and (best_nm is None or mr2 > best_nm[0]):
                        best_nm = (mr2, dw, win)
            if best_nm is not None:
                near_miss.append(_pack(key, best_nm[1], best_nm[2], "NEAR_MISS_1.30_1.35" if best_nm[0] >= 1.30 else "NEAR_MISS_1.20_1.30"))

    plateaus.sort(key=lambda x: (-x["plateau_geo_lift"], -x["r2_h64_lift"], -x["n_ep_mean"]))
    near_miss.sort(key=lambda x: (-x["min_r2_best_lift"], -x["plateau_geo_lift"], -x["n_ep_mean"]))
    return {
        "total_stable_plateaus": len(plateaus),
        "by_tf_counts": {tf: sum(1 for p in plateaus if p["tf"] == tf) for tf in TFS},
        "threshold_sensitivity": thresh_sens,
        "strict_plateaus": plateaus,
        "top25_global": (plateaus + near_miss)[:25],
        "top5_per_tf": {tf: ([p for p in plateaus if p["tf"] == tf] + [p for p in near_miss if p["tf"] == tf])[:5] for tf in TFS},
    }


def _extract_bg_ablation(grid: pd.DataFrame) -> Dict:
    sub = grid[grid["me_level"].isin(ME_LEVELS) & grid["act_type"].isin(PRIMARY_ACTS) & (grid["n_ep"] >= 30)].copy()
    keys = ["tf", "me_level", "bg_pair", "act_pair", "act_type", "k", "k_state"]
    metrics = ["r1_rate", "r1_lift", "r2_h32_rate", "r2_h32_lift", "r2_h64_rate", "r2_h64_lift", "r3_rate", "r3_lift"]
    merged = sub[sub["bg_state"] != "BG_ANY"].merge(sub[sub["bg_state"] == "BG_ANY"][keys + ["n_ep"] + metrics], on=keys, suffixes=("", "_any"))
    for m in ("r1_rate", "r2_h32_rate", "r2_h64_rate", "r3_rate"):
        merged[f"d_{m}_pp"] = (merged[m] - merged[f"{m}_any"]) * 100.0
    for m in ("r1_lift", "r2_h32_lift", "r2_h64_lift", "r3_lift"):
        merged[f"d_{m}"] = merged[m] - merged[f"{m}_any"]

    def _agg(d: pd.DataFrame) -> Dict:
        if len(d) == 0:
            return {"n_matched": 0}
        return {
            "n_matched": int(len(d)), "avg_n_ep": round(float(d["n_ep"].mean()), 1),
            "r1_rate_pct": round(float(d["r1_rate"].mean()) * 100.0, 2), "d_r1_pp": round(float(d["d_r1_rate_pp"].mean()), 2), "d_r1_lift": round(float(d["d_r1_lift"].mean()), 3),
            "r2_h32_rate_pct": round(float(d["r2_h32_rate"].mean()) * 100.0, 2), "d_r2_h32_pp": round(float(d["d_r2_h32_rate_pp"].mean()), 2), "d_r2_h32_lift": round(float(d["d_r2_h32_lift"].mean()), 3),
            "r2_h64_rate_pct": round(float(d["r2_h64_rate"].mean()) * 100.0, 2), "d_r2_h64_pp": round(float(d["d_r2_h64_rate_pp"].mean()), 2), "d_r2_h64_lift": round(float(d["d_r2_h64_lift"].mean()), 3),
            "r3_rate_pct": round(float(d["r3_rate"].mean()) * 100.0, 2), "d_r3_pp": round(float(d["d_r3_rate_pp"].mean()), 2), "d_r3_lift": round(float(d["d_r3_lift"].mean()), 3),
            "pct_improved_r2_h64": round(float((d["d_r2_h64_rate_pp"] > 0).mean()) * 100.0, 1),
        }

    bgs = ("BG_THIN_RAIL", "BG_FAN_OPEN", "BG_FRESH_RELAY")
    return {
        "overall_by_state": {bs: _agg(merged[merged["bg_state"] == bs]) for bs in bgs},
        "by_tf_and_state": {tf: {bs: _agg(merged[(merged["tf"] == tf) & (merged["bg_state"] == bs)]) for bs in bgs} for tf in TFS},
        "by_bg_pair_and_state": {f"{p[0]}_{p[1]}": {bs: _agg(merged[(merged["bg_pair"] == f"{p[0]}_{p[1]}") & (merged["bg_state"] == bs)]) for bs in bgs} for p in BG_PAIRS},
    }


def _extract_contrasts(grid: pd.DataFrame) -> Dict:
    sub = grid[grid["me_level"].isin(ME_LEVELS) & (grid["n_ep"] >= 20)].copy()
    keys = ["tf", "me_level", "bg_pair", "bg_state", "act_pair", "k", "k_state"]

    def _pair(pos_act: str, neg_act: str) -> Dict:
        m = sub[sub["act_type"] == pos_act].merge(sub[sub["act_type"] == neg_act], on=keys, suffixes=("_pos", "_neg"))
        def _s(d: pd.DataFrame) -> Dict:
            if len(d) == 0:
                return {"n_matched_cells": 0}
            wp, wn = d["n_ep_pos"].to_numpy(dtype=np.float64), d["n_ep_neg"].to_numpy(dtype=np.float64)
            return {
                "n_matched_cells": int(len(d)), "pos_ep_sum": int(wp.sum()), "neg_ep_sum": int(wn.sum()),
                "pos_r1_pct": round(float(np.average(d["r1_rate_pos"], weights=wp)) * 100.0, 2),
                "neg_r1_pct": round(float(np.average(d["r1_rate_neg"], weights=wn)) * 100.0, 2),
                "pos_r1_lift": round(float(np.average(d["r1_lift_pos"], weights=wp)), 3),
                "neg_r1_lift": round(float(np.average(d["r1_lift_neg"], weights=wn)), 3),
                "pos_r2_h32_pct": round(float(np.average(d["r2_h32_rate_pos"], weights=wp)) * 100.0, 2),
                "neg_r2_h32_pct": round(float(np.average(d["r2_h32_rate_neg"], weights=wn)) * 100.0, 2),
                "pos_r2_h32_lift": round(float(np.average(d["r2_h32_lift_pos"], weights=wp)), 3),
                "neg_r2_h32_lift": round(float(np.average(d["r2_h32_lift_neg"], weights=wn)), 3),
                "pos_r2_h64_pct": round(float(np.average(d["r2_h64_rate_pos"], weights=wp)) * 100.0, 2),
                "neg_r2_h64_pct": round(float(np.average(d["r2_h64_rate_neg"], weights=wn)) * 100.0, 2),
                "pos_r2_h64_lift": round(float(np.average(d["r2_h64_lift_pos"], weights=wp)), 3),
                "neg_r2_h64_lift": round(float(np.average(d["r2_h64_lift_neg"], weights=wn)), 3),
                "pos_r3_pct": round(float(np.average(d["r3_rate_pos"], weights=wp)) * 100.0, 2),
                "neg_r3_pct": round(float(np.average(d["r3_rate_neg"], weights=wn)) * 100.0, 2),
                "pos_r3_lift": round(float(np.average(d["r3_lift_pos"], weights=wp)), 3),
                "neg_r3_lift": round(float(np.average(d["r3_lift_neg"], weights=wn)), 3),
                "cell_win_rate_r2_h64_pct": round(float((d["r2_h64_rate_pos"] > d["r2_h64_rate_neg"]).mean()) * 100.0, 1),
                "cell_win_rate_r1_pct": round(float((d["r1_rate_pos"] > d["r1_rate_neg"]).mean()) * 100.0, 1),
            }
        return {"overall": _s(m), "by_tf": {tf: _s(m[m["tf"] == tf]) for tf in TFS}, "by_me": {me: _s(m[m["me_level"] == me]) for me in ME_LEVELS}}

    return {"smooth_s_vs_ugly_s": _pair("MOV_SMOOTH_S", "MOV_UGLY_S"), "pull_ma_follow_vs_no_follow": _pair("MOV_PULL_MA_FOLLOW", "MOV_PULL_NO_FOLLOW")}


def _extract_pseudo_blacklist(grid: pd.DataFrame) -> Dict:
    sub = grid.copy()
    sub["max_lift"] = sub[["r1_lift", "r2_h32_lift", "r2_h64_lift", "r3_lift"]].max(axis=1)
    traps = sub[(sub["n_ep"] >= 100) & (sub["n_sym"] >= 4) & (sub["max_lift"] <= 1.05)].copy()
    # Deduplicate equivalent BG_ANY cells sharing the same c anchor (e.g. 20_35 vs 20_50 under BG_ANY)
    traps["bg_dedup_key"] = np.where(traps["bg_state"] == "BG_ANY", "ANY_c" + traps["bg_pair"].str.split("_").str[0], traps["bg_pair"] + ":" + traps["bg_state"])
    dedup = traps.sort_values(["n_ep", "max_lift"], ascending=[False, True]).drop_duplicates(
        subset=["tf", "me_level", "bg_dedup_key", "act_pair", "act_type", "k_state"], keep="first"
    )
    def _recs(d: pd.DataFrame, lim: int) -> List[Dict]:
        return [{
            "tf": r.tf, "me_level": r.me_level, "bg_pair": r.bg_pair, "bg_state": r.bg_state,
            "act_pair": r.act_pair, "act_type": r.act_type, "k": int(r.k), "k_state": r.k_state,
            "n_ep": int(r.n_ep), "n_sym": int(r.n_sym),
            "r1_rate_pct": round(float(r.r1_rate) * 100.0, 2), "r1_lift": round(float(r.r1_lift), 3),
            "r2_h32_rate_pct": round(float(r.r2_h32_rate) * 100.0, 2), "r2_h32_lift": round(float(r.r2_h32_lift), 3),
            "r2_h64_rate_pct": round(float(r.r2_h64_rate) * 100.0, 2), "r2_h64_lift": round(float(r.r2_h64_lift), 3),
            "r3_rate_pct": round(float(r.r3_rate) * 100.0, 2), "r3_lift": round(float(r.r3_lift), 3),
            "max_lift": round(float(r.max_lift), 3),
        } for r in d.head(lim).itertuples()]

    return {
        "summary": {
            "total_raw_trap_cells": int(len(traps)), "total_distinct_trap_families": int(len(dedup)),
            "k_overext_trap_cells": int((traps["k_state"] == "K_OVEREXT").sum()),
            "me_spiky_trap_cells": int((traps["me_level"] == "ME_SPIKY_TINY").sum()),
            "pull_no_follow_trap_cells": int((traps["act_type"] == "MOV_PULL_NO_FOLLOW").sum()),
            "ugly_s_trap_cells": int((traps["act_type"] == "MOV_UGLY_S").sum()),
        },
        "top15_high_freq_traps": _recs(dedup, 15),
        "top5_k_overext_traps": _recs(dedup[dedup["k_state"] == "K_OVEREXT"], 5),
        "top5_me_spiky_traps": _recs(dedup[dedup["me_level"] == "ME_SPIKY_TINY"], 5),
    }


def _aggregate_forensics(tf_forensics: Dict[str, Dict]) -> Dict:
    names = list(next(iter(tf_forensics.values()))["structures"].keys())
    tot_pos = sum(v["n_r2w_true_episodes"] for v in tf_forensics.values())
    tot_neg = sum(v["n_non_trend_slots"] for v in tf_forensics.values())
    pooled = []
    for name in names:
        p_cnt = sum(tf_forensics[tf]["structures"][name]["pos_count"] for tf in TFS)
        n_est = sum(tf_forensics[tf]["structures"][name]["neg_rate"] * tf_forensics[tf]["n_non_trend_slots"] for tf in TFS)
        pr, nr = p_cnt / max(tot_pos, 1), n_est / max(tot_neg, 1)
        row = {"structure": name, "pooled_pos_count": int(p_cnt), "pooled_pos_rate_pct": round(pr * 100.0, 2),
               "pooled_neg_rate_pct": round(nr * 100.0, 2), "pooled_enrichment_lift": round(pr / nr, 3) if nr > 1e-9 else 0.0}
        for tf in TFS:
            st = tf_forensics[tf]["structures"][name]
            row[f"{tf}_pos_rate_pct"], row[f"{tf}_lift"] = round(st["pos_rate"] * 100.0, 2), round(st["enrichment_lift"], 3)
        pooled.append(row)
    by_prev = sorted(pooled, key=lambda x: (-x["pooled_pos_rate_pct"], -x["pooled_enrichment_lift"]))
    by_enr = sorted(pooled, key=lambda x: (-x["pooled_enrichment_lift"], -x["pooled_pos_rate_pct"]))
    return {
        "total_r2_h64_wide_true_episodes": int(tot_pos),
        "by_tf_episode_counts": {tf: int(tf_forensics[tf]["n_r2w_true_episodes"]) for tf in TFS},
        "top10_by_prevalence": by_prev[:10], "top10_by_enrichment": by_enr[:10], "all_structures": by_prev,
    }


def _save_traj64(all_traj: List, priv_dir: Path) -> Dict:
    meta_rows, pre_c, post_c, pre_ma, lbls = [], [], [], [], []
    for tf, lbl, sym, seg_id, s, o_ts, c_ts, max_fwd, me_c, r23, r26, mfe, mae, pc, qc, pm in all_traj:
        assert c_ts < CUTOFF_TS and max_fwd < CUTOFF_TS
        meta_rows.append((tf, sym, seg_id, int(s), int(o_ts), int(c_ts), int(max_fwd), int(me_c), bool(r23), bool(r26), float(mfe), float(mae), int(lbl)))
        pre_c.append(pc); post_c.append(qc); pre_ma.append(pm); lbls.append(int(lbl))
    meta_df = pd.DataFrame(meta_rows, columns=[
        "tf", "symbol", "segment_id", "direction", "open_ts", "close_ts", "max_fwd_close_ts",
        "me_code", "r2_h32", "r2_h64_wide", "mfe64", "mae64", "label",
    ])
    pq.write_table(pa.Table.from_pandas(meta_df, preserve_index=False), priv_dir / "traj64_meta_1617.parquet")
    np.savez_compressed(
        priv_dir / "traj64_summary_1617.npz",
        pre64_rel_close=np.stack(pre_c, axis=0) if pre_c else np.empty((0, 64), dtype=np.float32),
        post64_rel_close=np.stack(post_c, axis=0) if post_c else np.empty((0, 64), dtype=np.float32),
        pre64_ma_gaps=np.stack(pre_ma, axis=0) if pre_ma else np.empty((0, 64, 5), dtype=np.float32),
        labels_r2_h64_wide=np.asarray(lbls, dtype=np.uint8),
    )
    return {
        "n_trajectories": int(len(meta_df)), "n_positive_r2w": int((meta_df["label"] == 1).sum()),
        "n_negative_sample": int((meta_df["label"] == 0).sum()),
        "max_close_ts_utc": int(meta_df["close_ts"].max()) if len(meta_df) else 0,
        "max_fwd_close_ts_utc": int(meta_df["max_fwd_close_ts"].max()) if len(meta_df) else 0,
        "tensor_shapes": {"pre64_rel_close": [len(pre_c), 64], "post64_rel_close": [len(post_c), 64], "pre64_ma_gaps": [len(pre_ma), 64, 5]},
    }


def run_full_scan(card_dir: Path) -> Dict:
    t0, priv, ev = time.time(), card_dir / "private_local", card_dir / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    tf_grids, ch1_by_tf, tf_for, all_traj = [], {}, {}, []
    for tf in TFS:
        gdf, ch1, fd, traj = _scan_tf(tf, priv)
        tf_grids.append(gdf); ch1_by_tf[tf] = ch1; tf_for[tf] = fd; all_traj.extend(traj)

    full_grid = pd.concat(tf_grids, ignore_index=True)
    pq.write_table(pa.Table.from_pandas(full_grid, preserve_index=False), priv / "combo_grid_all_1617.parquet")
    ch2, ch3, ch4 = _extract_stable_plateaus(full_grid), _extract_bg_ablation(full_grid), _extract_contrasts(full_grid)
    ch5, ch6, traj_s = _extract_pseudo_blacklist(full_grid), _aggregate_forensics(tf_for), _save_traj64(all_traj, priv)

    for name, obj in [
        ("me_and_baselines_1617.json", {"schema_version": "D13_L_ME_BASELINES_V1", "by_tf": ch1_by_tf}),
        ("stable_plateaus_top25.json", {"schema_version": "D13_L_STABLE_PLATEAUS_V1", **ch2}),
        ("bg_ablation_1617.json", {"schema_version": "D13_L_BG_ABLATION_V1", **ch3}),
        ("contrasts_s_and_pull_1617.json", {"schema_version": "D13_L_CONTRASTS_V1", **ch4}),
        ("pseudo_blacklist_top15.json", {"schema_version": "D13_L_BLACKLIST_V1", **ch5}),
        ("backward_forensics_r2w.json", {"schema_version": "D13_L_BACKWARD_FORENSICS_V1", **ch6}),
    ]:
        (ev / name).write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")

    summary = {
        "schema_version": "D13_L_COMBO_MOVIE_SUMMARY_V1", "work_order": "D13-L-COMBO-MOVIE-SCAN-1617-01",
        "version": "V1.0", "cutoff_ts_utc_exclusive": CUTOFF_TS, "gpu_hours": 0,
        "total_non_empty_combo_rows": int(len(full_grid)),
        "total_stable_plateaus": int(ch2["total_stable_plateaus"]),
        "stable_plateaus_by_tf": ch2["by_tf_counts"],
        "total_r2_h64_wide_true_episodes": int(ch6["total_r2_h64_wide_true_episodes"]),
        "pseudo_blacklist_distinct_families": int(ch5["summary"]["total_distinct_trap_families"]),
        "traj64_summary": traj_s, "total_scan_elapsed_sec": round(time.time() - t0, 2),
    }
    (ev / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_full_scan(Path.cwd() / "work/evo_d13_l_combo_movie_scan_1617_v1"), indent=2))
