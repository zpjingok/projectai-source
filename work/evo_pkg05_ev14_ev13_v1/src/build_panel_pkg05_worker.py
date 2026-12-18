"""Audited subprocess worker (`./.venv/bin/python3 -B`) for Package 05 / EV14: builds the strict same-contract
240m parent / 60m child panel, the H8 (+H4/H32 diagnostic) 4-state first-passage targets, the lead-lag
diagnostic columns, the full pool and the physically blinded (<= 2019 Y only) mirror.

Installs `core_v2.guards.install_runtime_audit_hook` (subprocess, no spawn) BEFORE importing numpy/pandas/pyarrow.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import datetime as dt
import hashlib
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
import pkg05_core as pc  # noqa: E402
from u20_core import D10_SYMBOLS, classify_session_bucket, compute_sync_30d_block_id, ts_to_year  # noqa: E402

REPO_ROOT = require_repo_root()
Y_COLS_INT = ("y_fp_h8_4state", "y_fp_h4_4state", "y_fp_h32_4state", "first_hit_parent_h32")
DIAG_FUTURE_COLS_DROP_IN_BLIND = ("r_h8", "resolved_by_h32") + tuple(
    "ll_disp_c%d" % k for k in pc.LEAD_LAG_LANDMARKS_60M) + tuple("ll_unres_c%d" % k for k in pc.LEAD_LAG_LANDMARKS_60M) + (
    "ll_first_touch_child", "ll_children_in_h8")


def _rss() -> int:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(r) if sys.platform == "darwin" else int(r) * 1024


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _day_start(ds: str) -> int:
    d = dt.date.fromisoformat(ds[:10])
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())


def _day_end_excl(ds: str) -> int:
    d = dt.date.fromisoformat(ds[:10]) + dt.timedelta(days=1)
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())


def _read_pushdown(rel: str, sym: str, wl: set, pq, pd) -> Any:
    validate_symbol_d10(sym)
    abs_path, norm_rel = validate_input_path(rel, wl, REPO_ROOT)
    with abs_path.open("rb") as fh:
        pf = pq.ParquetFile(fh)
        names = list(pf.schema_arrow.names)
        cols = validate_columns_dual_lock(["datetime", "open", "high", "low", "close"], schema_columns=names)
        if int(pf.metadata.num_rows) == 0 or pf.metadata.num_row_groups == 0:
            return pd.DataFrame(columns=cols)
        st = pf.metadata.row_group(0).column(names.index("datetime")).statistics
        mn = int(st.min) if (st is not None and st.has_min_max) else 0
        div = 1_000_000_000 if abs(mn) >= 10**15 else (1_000_000 if abs(mn) >= 10**12 else (1_000 if abs(mn) >= 10**10 else 1))
        cut = int(D_CUTOFF_UTC_EXCLUSIVE) * div
        fh.seek(0)
        df = pq.read_table(fh, columns=cols, filters=[("datetime", "<", cut)]).to_pandas()
    if not df.empty and int(df["datetime"].max()) >= cut:
        raise CutoffViolationError("pushdown breach " + norm_rel)
    return df


def _to_sec(dt_raw, np):
    a0 = abs(int(dt_raw[0]))
    if a0 >= 10**15:
        return dt_raw // 1_000_000_000
    if a0 >= 10**12:
        return dt_raw // 1_000_000
    if a0 >= 10**10:
        return dt_raw // 1_000
    return dt_raw


def _session_bars(df_sub, sub_min: int, np, pd) -> Dict[str, Any]:
    """Identical E01/01c/U20 session-bar algorithm, producing BOTH 60m and 240m bars from 1m (15m on CZCE.OI701)
    rows + the child -> parent map (60m bucket j of a session belongs to 240m bucket j // 4 of the same session)."""
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np.int64), np)
    bj = sec + SHANGHAI_UTC_OFFSET_SEC
    mod_min = (bj % 86400) // 60
    diff = np.diff(sec, prepend=sec[0])
    prev_mod = np.roll(mod_min, 1)
    prev_mod[0] = mod_min[0]
    new_day = (diff >= 14400) & (prev_mod >= 480) & (prev_mod <= 960)
    new_day[0] = False
    sid = np.cumsum(new_day.astype(np.int64))
    _, counts = np.unique(sid, return_counts=True)
    day_starts = np.zeros(len(sid), dtype=np.int64)
    if len(counts) > 1:
        cum = np.cumsum(counts[:-1])
        day_starts[cum] = cum
    intra = np.arange(len(sid), dtype=np.int64) - np.maximum.accumulate(day_starts)
    out: Dict[str, Any] = {}
    sm = int(sub_min)
    for tf in (60, 240):
        g = sid * 100000 + (intra // (tf // sm))
        agg = (work.assign(_g=g, _sec=sec).groupby("_g", sort=True)
               .agg(first_sec=("_sec", "first"), last_sec=("_sec", "last"), open=("open", "first"),
                    high=("high", "max"), low=("low", "min"), close=("close", "last"), n1m=("_sec", "size"))
               .reset_index())
        agg["open_ts"] = (agg["first_sec"] + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
        agg["close_ts"] = (agg["last_sec"] + sm * 60 + SHANGHAI_UTC_OFFSET_SEC).astype("int64")
        agg = agg[agg["close_ts"] < D_CUTOFF_SHANGHAI_EXCLUSIVE].reset_index(drop=True)
        out[tf] = agg
    a60 = out[60]
    sid60 = a60["_g"].to_numpy(np.int64) // 100000
    j60 = a60["_g"].to_numpy(np.int64) % 100000
    a60["parent_key"] = sid60 * 100000 + (j60 // 4)
    return out


def _subbars(df_sub, sub_min: int, np) -> Dict[str, Any]:
    if df_sub.empty:
        z = np.zeros(0)
        return {"ot": z.astype(np.int64), "ct": z.astype(np.int64), "o": z, "h": z, "l": z}
    work = df_sub.sort_values("datetime").drop_duplicates(subset=["datetime"], keep="last").reset_index(drop=True)
    sec = _to_sec(work["datetime"].to_numpy(dtype=np.int64), np)
    ot = sec + SHANGHAI_UTC_OFFSET_SEC
    ct = ot + int(sub_min) * 60
    k = ct < D_CUTOFF_SHANGHAI_EXCLUSIVE
    return {"ot": ot[k].astype(np.int64), "ct": ct[k].astype(np.int64), "o": work["open"].to_numpy(np.float64)[k],
            "h": work["high"].to_numpy(np.float64)[k], "l": work["low"].to_numpy(np.float64)[k]}


def _rolling_atr(H, L, C, period: int, np):
    n = len(C)
    out = np.full(n, np.nan)
    if n <= period:
        return out
    tr = np.full(n, np.nan)
    tr[1:] = np.maximum(H[1:] - L[1:], np.maximum(np.abs(H[1:] - C[:-1]), np.abs(L[1:] - C[:-1])))
    cs = np.cumsum(np.where(np.isfinite(tr), tr, 0.0))
    idx = np.arange(period, n)
    val = (cs[idx] - cs[idx - period]) / float(period)
    out[idx] = np.where(np.isfinite(val) & (val > 0.0), val, np.nan)
    return out


class _Seg:
    """Per-contract arrays (python lists) + lazy parent/child/subbar accessors for pc.first_passage_4state."""

    def __init__(self, P, ch, cs, cn, sub, sl, sr) -> None:
        self.P = P
        self.ch = ch
        self.cs = cs
        self.cn = cn
        self.sub = sub
        self.sl = sl
        self.sr = sr

    def parent(self, p: int) -> "_LP":
        return _LP(self, p)

    def children(self, p: int) -> List[Dict[str, float]]:
        s0 = self.cs[p]
        return [{"open": self.ch["o"][k], "high": self.ch["h"][k], "low": self.ch["l"][k], "close": self.ch["c"][k],
                 "open_ts": self.ch["ot"][k], "close_ts": self.ch["ct"][k], "contract_id": self.ch["cid"]}
                for k in range(s0, s0 + self.cn[p])]


class _LC(dict):
    def __init__(self, seg: _Seg, k: int) -> None:
        super().__init__(open=seg.ch["o"][k], high=seg.ch["h"][k], low=seg.ch["l"][k], close=seg.ch["c"][k])
        self._seg = seg
        self._k = k

    def get(self, key, default=None):  # type: ignore[override]
        if key == "subbars":
            sg, k = self._seg, self._k
            bo, bc = sg.ch["ot"][k], sg.ch["ct"][k]
            res = []
            for q in range(sg.sl[k], sg.sr[k]):
                if sg.sub["ot"][q] >= bo and sg.sub["ct"][q] <= bc:
                    res.append({"open": sg.sub["o"][q], "high": sg.sub["h"][q], "low": sg.sub["l"][q]})
            return res
        return super().get(key, default)


class _LP(dict):
    def __init__(self, seg: _Seg, p: int) -> None:
        super().__init__(open=seg.P["o"][p], high=seg.P["h"][p], low=seg.P["l"][p], close=seg.P["c"][p])
        self._seg = seg
        self._p = p

    def get(self, key, default=None):  # type: ignore[override]
        if key == "children":
            s0 = self._seg.cs[self._p]
            return [_LC(self._seg, k) for k in range(s0, s0 + self._seg.cn[self._p])]
        return super().get(key, default)


def main() -> None:
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    req = json.loads(sys.stdin.read())
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    wl = set(im["whitelisted_parquet_rel_paths"])
    wl_cal = set(im["whitelisted_calendar_rel_paths"])
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="build_panel_pkg05_worker", is_subprocess=True,
        parent_os_pid=int(req["parent_os_pid"]), allowed_parquet_rels=wl,
        allowed_metadata_rels=wl_cal | {pc.CLOCK_EDGES_REL}, allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(), allow_subprocess_spawn=False, mode="production",
    )
    import numpy as np
    import pandas as pd
    import pyarrow.parquet as pq

    cal_map = {x["symbol"]: x for x in im["d10_calendar_manifest_inputs"]}
    prim_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_primary_contract_parquets_1m"]}
    sub_map = {(x["symbol"], x["contract_id"]): x for x in im["d10_causal_subbar_contract_parquets"]}

    ce_cols = ["symbol", "contract_id", "bar_idx_strict", "open_ts", "close_ts", "has_closed_parent_240m", "parent_240m_close_ts"]
    with (REPO_ROOT / pc.CLOCK_EDGES_REL).open("rb") as fh:
        ce = pq.read_table(fh, columns=ce_cols).to_pandas()
    ce_groups = {k: g for k, g in ce.groupby(["symbol", "contract_id"], sort=False)}

    acc: Dict[str, List[Any]] = defaultdict(list)
    pcm: Dict[str, Any] = {"per_symbol": {}}
    io_stats = {"complete_parents": 0, "order_differs_from_sorted": 0, "high_child_idx": Counter(), "low_child_idx": Counter(),
                "high_before_low": 0, "low_before_high": 0, "high_low_same_child": 0, "tied_triples": 0}
    resolved_by_counter: Counter = Counter()
    checks = {"parent_child_ohlc_max_abs_err": 0.0, "parent_child_ts_mismatch": 0, "child_close_after_parent_close": 0,
              "cross_contract_children": 0, "children_gt_4": 0, "atr60_pure_vs_numpy_max_rel_err": 0.0,
              "mirror_symmetry_max_abs_err": 0.0, "mirror_fp_state_mismatch": 0, "prefix_truncation_tamper_max_abs_err": 0.0,
              "clock_edges_rows_compared": 0, "clock_edges_parent_close_mismatch": 0, "clock_edges_60m_ts_mismatch": 0,
              "clock_edges_unclosed_parent_intercepted": 0, "spot_checks": 0}
    max_close_seen = 0
    row_uid = 0
    uid_off = 0
    seg_seq = 0
    seen_keys: set = set()

    for sym in D10_SYMBOLS:
        rows_cal = json.loads(validate_input_path(cal_map[sym]["source_path"], wl_cal, REPO_ROOT)[0].read_text(encoding="utf-8"))
        vk = next(k for k in rows_cal[0] if k != "date")
        segs: List[List[str]] = []
        for r in rows_cal:
            ds = str(r["date"])[:10]
            if ds < "2016-01-01" or ds > "2023-12-31":
                continue
            c = str(r.get(vk) or "").strip()
            if not c:
                continue
            if not segs or segs[-1][0] != c:
                segs.append([c, ds, ds])
            else:
                segs[-1][2] = ds
        sym_seq = 0
        sym_max_b = -1
        sps = {"segments": 0, "parents_240m_total": 0, "children_60m_total": 0, "eligible_parents": 0,
               "eligible_complete_4_children": 0, "eligible_child_count_hist": Counter(), "rej_insufficient_atr60_warmup": 0,
               "rej_outside_dominant_window": 0, "clock_edges_parent_close_mismatch": 0, "clock_edges_rows_compared": 0}
        spot_done = False
        for cid, d0, d1 in segs:
            seg_seq += 1
            sps["segments"] += 1
            pi = prim_map[(sym, cid)]
            si = sub_map[(sym, cid)]
            df1 = _read_pushdown(pi["source_path"], sym, wl, pq, pd)
            dfs = _read_pushdown(si["source_path"], sym, wl, pq, pd)
            bars = _session_bars(df1, int(pi["sub_minutes"]), np, pd)
            b60, b240 = bars[60], bars[240]
            cot_full = b60["open_ts"].to_numpy(np.int64)
            cct_full = b60["close_ts"].to_numpy(np.int64)
            n240 = len(b240)
            sps["parents_240m_total"] += n240
            sps["children_60m_total"] += len(b60)
            if n240 == 0:
                continue
            max_close_seen = max(max_close_seen, int(b240["close_ts"].max()), int(b60["close_ts"].max()))
            pkeys = b240["_g"].to_numpy(np.int64)
            ch_par = np.searchsorted(pkeys, b60["parent_key"].to_numpy(np.int64))
            if np.any(ch_par >= n240) or np.any(pkeys[np.minimum(ch_par, n240 - 1)] != b60["parent_key"].to_numpy(np.int64)):
                # a 60m child whose 240m parent was cut at the cutoff is not mappable -> drop only if beyond cutoff
                okm = (ch_par < n240)
                okm[okm] = pkeys[ch_par[okm]] == b60["parent_key"].to_numpy(np.int64)[okm]
                b60 = b60[okm].reset_index(drop=True)
                ch_par = ch_par[okm]
            cn = np.bincount(ch_par, minlength=n240).astype(np.int64)
            cs = np.zeros(n240, dtype=np.int64)
            cs[1:] = np.cumsum(cn)[:-1]
            if int(cn.max()) > 4:
                checks["children_gt_4"] += int(np.sum(cn > 4))
            P = {k: b240[c].to_numpy(np.float64) for k, c in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}
            pot = b240["open_ts"].to_numpy(np.int64)
            pct = b240["close_ts"].to_numpy(np.int64)
            CH = {k: b60[c].to_numpy(np.float64) for k, c in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}
            cot = b60["open_ts"].to_numpy(np.int64)
            cct = b60["close_ts"].to_numpy(np.int64)
            # Parent / child OHLC + clock parity (exact)
            has = cn > 0
            fo = CH["o"][cs[has]]
            lc = CH["c"][cs[has] + cn[has] - 1]
            mh = np.maximum.reduceat(CH["h"], cs[has]) if has.all() else np.array([CH["h"][a:a + b].max() for a, b in zip(cs[has], cn[has])])
            ml = np.minimum.reduceat(CH["l"], cs[has]) if has.all() else np.array([CH["l"][a:a + b].min() for a, b in zip(cs[has], cn[has])])
            err = max(float(np.max(np.abs(fo - P["o"][has]))), float(np.max(np.abs(lc - P["c"][has]))),
                      float(np.max(np.abs(mh - P["h"][has]))), float(np.max(np.abs(ml - P["l"][has]))))
            checks["parent_child_ohlc_max_abs_err"] = max(checks["parent_child_ohlc_max_abs_err"], err)
            checks["parent_child_ts_mismatch"] += int(np.sum(cot[cs[has]] != pot[has])) + int(np.sum(cct[cs[has] + cn[has] - 1] != pct[has]))
            checks["child_close_after_parent_close"] += int(np.sum(cct > pct[ch_par]))

            # 01c clock_edges as-of parity (60m <-> 240m)
            g = ce_groups.get((sym, cid))
            if g is not None:
                gi = g["bar_idx_strict"].to_numpy(np.int64)
                ok_i = (gi >= 0) & (gi < len(cct_full))
                ts_mis = int(np.sum(~ok_i)) + int(np.sum((cct_full[gi[ok_i]] != g["close_ts"].to_numpy(np.int64)[ok_i]) |
                                                         (cot_full[gi[ok_i]] != g["open_ts"].to_numpy(np.int64)[ok_i])))
                checks["clock_edges_60m_ts_mismatch"] += ts_mis
                hp = g["has_closed_parent_240m"].to_numpy(bool)
                gct = g["close_ts"].to_numpy(np.int64)
                pidx = np.searchsorted(pct, gct, side="right") - 1
                mine = np.where(pidx >= 0, pct[np.maximum(pidx, 0)], -1)
                theirs = g["parent_240m_close_ts"].to_numpy(np.float64)
                mis = int(np.sum(hp & (mine.astype(np.float64) != theirs))) + int(np.sum((~hp) & (pidx >= 0)))
                checks["clock_edges_rows_compared"] += int(len(g))
                checks["clock_edges_parent_close_mismatch"] += mis
                sps["clock_edges_rows_compared"] += int(len(g))
                sps["clock_edges_parent_close_mismatch"] += mis
                # unclosed parent interception: child close strictly inside its own (unclosed) parent
                own = np.searchsorted(pot, gct, side="right") - 1
                checks["clock_edges_unclosed_parent_intercepted"] += int(np.sum((own >= 0) & (pct[np.maximum(own, 0)] > gct)))

            sb = _subbars(dfs, int(si["subbar_minutes"]), np)
            sl = np.searchsorted(sb["ot"], cot, side="left")
            sr = np.searchsorted(sb["ct"], cct, side="right")
            a14 = _rolling_atr(P["h"], P["l"], P["c"], 14, np)
            a60 = _rolling_atr(P["h"], P["l"], P["c"], 60, np)
            Pl = {k: v.tolist() for k, v in P.items()}
            CHl = {k: v.tolist() for k, v in CH.items()}
            CHl["ot"] = cot.tolist()
            CHl["ct"] = cct.tolist()
            CHl["cid"] = cid
            SBl = {k: v.tolist() for k, v in sb.items()}
            seg = _Seg(Pl, CHl, cs.tolist(), cn.tolist(), SBl, sl.tolist(), sr.tolist())
            ds0 = _day_start(d0)
            de1 = min(_day_end_excl(d1), D_CUTOFF_SHANGHAI_EXCLUSIVE)
            seg_key = "%s|%s|%s" % (cid, d0, d1)
            O_, H_, L_, C_ = Pl["o"], Pl["h"], Pl["l"], Pl["c"]
            for bi in range(n240):
                if not (ds0 <= int(pot[bi]) < de1):
                    continue
                o, h, l, c = O_[bi], H_[bi], L_[bi], C_[bi]
                if not (min(o, h, l, c) > 0.0 and h >= l and math.isfinite(o + h + l + c)):
                    continue
                if bi < 60 or not (math.isfinite(a60[bi]) and a60[bi] > 0.0):
                    sps["rej_insufficient_atr60_warmup"] += 1
                    continue
                ct_i = int(pct[bi])
                key = (sym, ct_i)
                if key in seen_keys:
                    raise RuntimeError("duplicate active key %s %d" % key)
                seen_keys.add(key)
                n_ch = int(cn[bi])
                sps["eligible_parents"] += 1
                sps["eligible_child_count_hist"][n_ch] += 1
                if n_ch == 4:
                    sps["eligible_complete_4_children"] += 1
                yr = ts_to_year(ct_i)
                fold = "train_2016_2019" if yr <= 2019 else "val_%d" % yr
                b8 = sym_seq // pc.BLOCK_LEN
                sym_max_b = max(sym_max_b, b8)
                sym_seq += 1
                rem = (n240 - 1) - bi
                kids = seg.children(bi)
                if any(k["close_ts"] > ct_i for k in kids):
                    raise RuntimeError("child after parent close")
                purge_end = int(pct[bi + pc.H_PRIMARY + pc.PURGE_BUFFER_BARS]) if bi + 12 < n240 else -1
                mat8 = int(pct[bi + 8]) if rem >= 8 else -1
                sess = classify_session_bucket(int(pot[bi]))
                s30 = compute_sync_30d_block_id(ct_i)
                futs = [seg.parent(bi + j) for j in range(1, min(32, rem) + 1)]
                # complete-parent intrabar order stats (no Y)
                if n_ch == 4:
                    hi_k = max(range(4), key=lambda k: (kids[k]["high"], -k))
                    lo_k = min(range(4), key=lambda k: (kids[k]["low"], k))
                    io_stats["complete_parents"] += 1
                    io_stats["high_child_idx"][hi_k] += 1
                    io_stats["low_child_idx"][lo_k] += 1
                    if hi_k < lo_k:
                        io_stats["high_before_low"] += 1
                    elif lo_k < hi_k:
                        io_stats["low_before_high"] += 1
                    else:
                        io_stats["high_low_same_child"] += 1
                for side in (1, -1):
                    f = pc.parent_baseline_features(O_, H_, L_, C_, bi, side, n_ch)
                    rel_e = abs(f["atr60_240m"] - float(a60[bi])) / float(a60[bi])
                    if rel_e > checks["atr60_pure_vs_numpy_max_rel_err"]:
                        checks["atr60_pure_vs_numpy_max_rel_err"] = rel_e
                    A = f["atr60_240m"]
                    cb = pc.candidate_blocks_with_fallback(kids, C_[bi - 1], A, side)
                    if side == 1 and cb["complete"]:
                        if cb["ordered"] != cb["multiset"]:
                            io_stats["order_differs_from_sorted"] += 1
                        trs = [tuple(cb["ordered"][3 * k: 3 * k + 3]) for k in range(4)]
                        if len(set(trs)) < 4:
                            io_stats["tied_triples"] += 1
                    fp = pc.first_passage_4state(side, c, A, 32, futs, rem)
                    fh = int(fp["first_hit_parent"])
                    resolved_by_counter[fp["resolved_by"]] += 1

                    def _st(hz: int) -> int:
                        if fp["state"] >= 0 and 0 < fh <= hz:
                            return int(fp["state"])
                        if fp["state"] in (pc.FP_CLEAN_ADVANCE, pc.FP_EARLY_BREAKDOWN, pc.FP_AMBIGUOUS_SAME_BAR) and fh > hz:
                            return pc.FP_UNRESOLVED_DRIFT if rem >= hz else pc.FP_RIGHT_CENSORED
                        return pc.FP_UNRESOLVED_DRIFT if rem >= hz else pc.FP_RIGHT_CENSORED

                    # lead-lag diagnostic: subsequent closed 60m children up to the H8 cutoff (never backfilled)
                    s_f = float(side)
                    up = c + s_f * pc.UP_WALL_A * A
                    dn = c - s_f * pc.DN_WALL_A * A
                    ll_closes: List[float] = []
                    first_touch = 0
                    for j in range(1, min(8, rem) + 1):
                        p_j = bi + j
                        for k in range(cs[p_j], cs[p_j] + cn[p_j]):
                            ll_closes.append(CHl["c"][k])
                            if first_touch == 0:
                                hk, lk = CHl["h"][k], CHl["l"][k]
                                tu = (hk >= up) if side == 1 else (lk <= up)
                                td = (lk <= dn) if side == 1 else (hk >= dn)
                                if tu or td:
                                    first_touch = len(ll_closes)
                    acc["row_uid"].append(row_uid)
                    row_uid += 1
                    acc["symbol"].append(sym)
                    acc["contract_id"].append(cid)
                    acc["segment_key"].append(seg_key)
                    acc["d10_segment_seq"].append(seg_seq)
                    acc["bar_idx_240m"].append(bi)
                    acc["open_ts"].append(int(pot[bi]))
                    acc["close_ts"].append(ct_i)
                    acc["year"].append(yr)
                    acc["fold"].append(fold)
                    acc["side"].append(side)
                    acc["session_bucket"].append(sess)
                    acc["block_8_240m_sym"].append(b8)
                    acc["block_8_240m_uid"].append(uid_off + b8)
                    acc["sync_30d_block_id"].append(s30)
                    acc["symbol_30d_block_key"].append("%s::S30D_%03d" % (sym, s30))
                    acc["close_px"].append(c)
                    acc["n_children_60m"].append(n_ch)
                    acc["complete_4_children"].append(n_ch == 4)
                    for nm in pc.BASE_FEATURES:
                        acc[nm].append(f[nm])
                    acc["atr60_240m"].append(A)
                    for j, nm in enumerate(pc.ORDERED_COLS):
                        acc[nm].append(cb["ordered"][j] if cb["complete"] else float("nan"))
                    for j, nm in enumerate(pc.MULTISET_COLS):
                        acc[nm].append(cb["multiset"][j] if cb["complete"] else float("nan"))
                    acc["rem_same_contract_240m"].append(rem)
                    acc["h8_complete_window"].append(rem >= 8)
                    acc["maturity_close_ts_h8"].append(mat8)
                    acc["purge_end_ts_h8_plus4"].append(purge_end)
                    acc["y_fp_h8_4state"].append(_st(8))
                    acc["y_fp_h4_4state"].append(_st(4))
                    acc["y_fp_h32_4state"].append(_st(32))
                    acc["first_hit_parent_h32"].append(fh)
                    acc["resolved_by_h32"].append(fp["resolved_by"])
                    acc["r_h8"].append(s_f * (C_[bi + 8] - c) / A if rem >= 8 else float("nan"))
                    acc["ll_first_touch_child"].append(first_touch)
                    acc["ll_children_in_h8"].append(len(ll_closes) if rem >= 8 else -1)
                    for kk in pc.LEAD_LAG_LANDMARKS_60M:
                        if rem >= 8 and kk <= len(ll_closes):
                            acc["ll_disp_c%d" % kk].append(s_f * (ll_closes[kk - 1] - c) / A)
                            acc["ll_unres_c%d" % kk].append(first_touch == 0 or first_touch > kk)
                        else:
                            acc["ll_disp_c%d" % kk].append(float("nan"))
                            acc["ll_unres_c%d" % kk].append(False)
                # Spot checks: mirror symmetry & prefix-truncation tamper (1 eligible bar per symbol with complete children)
                if (not spot_done) and n_ch == 4 and bi >= 100 and rem >= 32:
                    spot_done = True
                    checks["spot_checks"] += 1
                    f0 = pc.parent_baseline_features(O_, H_, L_, C_, bi, 1, n_ch)
                    cb0 = pc.candidate_blocks_with_fallback(kids, C_[bi - 1], f0["atr60_240m"], 1)
                    fp0 = pc.first_passage_4state(1, c, f0["atr60_240m"], 32, futs, rem)
                    Om, Hm, Lm, Cm = pc.mirror_ohlc(O_, H_, L_, C_, c)
                    kids_m = [{"open": 2 * c - k["open"], "high": 2 * c - k["low"], "low": 2 * c - k["high"], "close": 2 * c - k["close"]} for k in kids]
                    fm = pc.parent_baseline_features(Om, Hm, Lm, Cm, bi, -1, n_ch)
                    cbm = pc.candidate_blocks_with_fallback(kids_m, Cm[bi - 1], fm["atr60_240m"], -1)
                    futs_m = [{"open": 2 * c - x["open"], "high": 2 * c - x["low"], "low": 2 * c - x["high"], "close": 2 * c - x["close"],
                               "children": [{"open": 2 * c - y["open"], "high": 2 * c - y["low"], "low": 2 * c - y["high"], "close": 2 * c - y["close"],
                                             "subbars": [{"open": 2 * c - z["open"], "high": 2 * c - z["low"], "low": 2 * c - z["high"]} for z in y.get("subbars")]}
                                            for y in x.get("children")]} for x in futs]
                    fpm = pc.first_passage_4state(-1, c, fm["atr60_240m"], 32, futs_m, rem)
                    d_m = 0.0
                    for nm in pc.BASE_FEATURES:
                        a_, b_ = f0[nm], fm[nm]
                        if not (math.isnan(a_) and math.isnan(b_)):
                            d_m = max(d_m, abs(a_ - b_))
                    d_m = max(d_m, max(abs(a_ - b_) for a_, b_ in zip(cb0["ordered"] + cb0["multiset"], cbm["ordered"] + cbm["multiset"])))
                    checks["mirror_symmetry_max_abs_err"] = max(checks["mirror_symmetry_max_abs_err"], d_m)
                    checks["mirror_fp_state_mismatch"] += int(fp0["state"] != fpm["state"] or fp0["first_hit_parent"] != fpm["first_hit_parent"])
                    Ot = O_[: bi + 1] + [x * 7.77 for x in O_[bi + 1:]]
                    Ht = H_[: bi + 1] + [x * 9.99 for x in H_[bi + 1:]]
                    Lt = L_[: bi + 1] + [x * 0.11 for x in L_[bi + 1:]]
                    Ct = C_[: bi + 1] + [x * 3.33 for x in C_[bi + 1:]]
                    ft = pc.parent_baseline_features(Ot, Ht, Lt, Ct, bi, 1, n_ch)
                    cbt = pc.candidate_blocks_with_fallback(kids, Ct[bi - 1], ft["atr60_240m"], 1)
                    d_t = 0.0
                    for nm in pc.BASE_FEATURES:
                        a_, b_ = f0[nm], ft[nm]
                        if not (math.isnan(a_) and math.isnan(b_)):
                            d_t = max(d_t, abs(a_ - b_))
                    d_t = max(d_t, max(abs(a_ - b_) for a_, b_ in zip(cb0["ordered"] + cb0["multiset"], cbt["ordered"] + cbt["multiset"])))
                    checks["prefix_truncation_tamper_max_abs_err"] = max(checks["prefix_truncation_tamper_max_abs_err"], d_t)
        uid_off += sym_max_b + 1
        sps["eligible_child_count_hist"] = {str(k): v for k, v in sorted(sps["eligible_child_count_hist"].items())}
        pcm["per_symbol"][sym] = sps

    df = pd.DataFrame(acc)
    if int(df["close_ts"].max()) >= D_CUTOFF_SHANGHAI_EXCLUSIVE or max_close_seen >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise CutoffViolationError("close_ts >= cutoff in panel")
    # whole-cluster block_8 fold straddling
    bf = df.groupby("block_8_240m_uid")["fold"].nunique()
    strad = set(bf[bf > 1].index.tolist())
    df["block_8_straddles_fold"] = df["block_8_240m_uid"].isin(strad)
    pool_path = SANDBOX_DIR / "d_only_local/pkg05_240m_pool.parquet"
    df.to_parquet(pool_path, index=False, compression="snappy")
    blind = df.drop(columns=list(DIAG_FUTURE_COLS_DROP_IN_BLIND)).copy()
    outer = blind["close_ts"].to_numpy(np.int64) >= pc.P_TRAIN_END_SHANGHAI_EXCLUSIVE
    for col in Y_COLS_INT:
        v = blind[col].to_numpy(np.int64).copy()
        v[outer] = -999
        blind[col] = v
    blind_path = SANDBOX_DIR / "d_only_local/pkg05_240m_blind_train_y.parquet"
    blind.to_parquet(blind_path, index=False, compression="snappy")

    # Evidence: parent_child_map.json & intrabar_order.json (zero Y)
    tot_el = sum(v["eligible_parents"] for v in pcm["per_symbol"].values())
    pcm.update({
        "schema_version": "PKG05_PARENT_CHILD_MAP_V1",
        "definition": "240m parent = 240 consecutive 1m rows from trading-session start (E01/01c/U20 session-bar algorithm); 60m child = 60-row bucket of the same session; children of parent k = 60m buckets 4k..4k+3 of the same session and SAME contract file; < 4 children only at session tails (never fabricated)",
        "eligible_parents_total": tot_el,
        "eligible_rows_total_both_sides": int(len(df)),
        "eligible_complete_4_children_total": sum(v["eligible_complete_4_children"] for v in pcm["per_symbol"].values()),
        "checks": checks,
        "max_close_ts_shanghai": int(df["close_ts"].max()),
        "max_close_ts_lt_cutoff": bool(int(df["close_ts"].max()) < pc.D_CUTOFF_SHANGHAI_EXCLUSIVE),
        "block_8_240m_unique": int(df["block_8_240m_uid"].nunique()),
        "block_8_240m_straddling_fold": int(len(strad)),
        "per_year_eligible_parents": {str(k): int(v) for k, v in df[df["side"] == 1].groupby("year").size().items()},
        "per_year_complete_4_children": {str(k): int(v) for k, v in df[(df["side"] == 1) & df["complete_4_children"]].groupby("year").size().items()},
    })
    (SANDBOX_DIR / "evidence/parent_child_map.json").write_text(json.dumps(pcm, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    cp = max(io_stats["complete_parents"], 1)
    io_out = {
        "schema_version": "PKG05_INTRABAR_ORDER_V1",
        "scope": "eligible complete-4-child 240m parents, all years (pure OHLC, zero Y)",
        "complete_parents": io_stats["complete_parents"],
        "ordered_block_differs_from_sorted_multiset": io_stats["order_differs_from_sorted"],
        "ordered_differs_rate": io_stats["order_differs_from_sorted"] / float(cp),
        "parents_with_tied_child_triples": io_stats["tied_triples"],
        "parent_high_child_index_hist": {str(k): v for k, v in sorted(io_stats["high_child_idx"].items())},
        "parent_low_child_index_hist": {str(k): v for k, v in sorted(io_stats["low_child_idx"].items())},
        "high_before_low": io_stats["high_before_low"], "low_before_high": io_stats["low_before_high"],
        "high_low_same_child": io_stats["high_low_same_child"],
        "first_passage_resolved_by_h32_all_rows": dict(sorted(resolved_by_counter.items())),
    }
    (SANDBOX_DIR / "evidence/intrabar_order.json").write_text(json.dumps(io_out, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    status_ok = (checks["parent_child_ohlc_max_abs_err"] == 0.0 and checks["parent_child_ts_mismatch"] == 0
                 and checks["child_close_after_parent_close"] == 0 and checks["children_gt_4"] == 0
                 and checks["cross_contract_children"] == 0 and checks["mirror_symmetry_max_abs_err"] <= 1e-12
                 and checks["mirror_fp_state_mismatch"] == 0 and checks["prefix_truncation_tamper_max_abs_err"] == 0.0
                 and checks["clock_edges_parent_close_mismatch"] == 0 and checks["clock_edges_60m_ts_mismatch"] == 0
                 and checks["atr60_pure_vs_numpy_max_rel_err"] < 1e-9)
    res = {
        "status": "PANEL_BUILT_OK" if status_ok else "PANEL_CHECK_FAIL",
        "checks": checks,
        "eligible_parents_total": tot_el,
        "rows_total": int(len(df)),
        "max_close_ts_shanghai": int(df["close_ts"].max()),
        "pool_parquet": {"path": pc.SANDBOX_REL + "/d_only_local/pkg05_240m_pool.parquet", "sha256": _sha(pool_path), "rows": int(len(df)), "gitignored": True},
        "blind_parquet": {"path": pc.SANDBOX_REL + "/d_only_local/pkg05_240m_blind_train_y.parquet", "sha256": _sha(blind_path), "rows": int(len(blind)),
                          "outer_y_masked_rows": int(outer.sum()), "dropped_future_diag_cols": list(DIAG_FUTURE_COLS_DROP_IN_BLIND), "gitignored": True},
        "parent_child_map_sha256": _sha(SANDBOX_DIR / "evidence/parent_child_map.json"),
        "intrabar_order_sha256": _sha(SANDBOX_DIR / "evidence/intrabar_order.json"),
        "wall_seconds": round(time.perf_counter() - t0, 3),
        "cpu_seconds": round((ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime), 3),
        "peak_rss_bytes": _rss(),
    }
    res["audit_summary"] = AUDIT_CONTROLLER.summary()
    AUDIT_CONTROLLER.dump_trace_jsonl(Path(req["trace_out"]), append=True)
    sys.stdout.write(json.dumps(res, sort_keys=True, default=float))


if __name__ == "__main__":
    main()
