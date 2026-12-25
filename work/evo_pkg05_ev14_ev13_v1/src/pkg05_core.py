"""Package 05 / EV14 (+ conditional EV13) pure Python 3.9.6 standard-library core.

ZERO third-party imports: used by the audited `.venv` worker (parity reference) AND by the offline
`/usr/bin/python3` unit tests (`D1.2 §8.2 T02 / X01`).

EV14 = "does the 60m child order inside a just-closed 240m parent expose the parent's H8 divergence earlier?"
  * decision clock t  = close of a completed same-contract 240m parent bar (strict, no unclosed parent);
  * A                 = ATR60 on the SAME contract's own 240m bars (STRICT_SINGLE_CONTRACT_OWN_BARS);
  * target            = H8 (8 subsequent same-contract 240m parents) 4-state first passage +1.5A / -1.0A,
                        same-parent ties disambiguated by causal 60m children, then causal closed 5m sub-bars;
  * B_240             = parent pure-U baseline + lexicographically sorted multiset of 4 child EV10 triples;
  * C_240             = parent pure-U baseline + chronologically ordered 4 child EV10 triples;
  * < 4 real children -> BOTH arms fall back to the identical pure-parent baseline forecast (0 delta).
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

SANDBOX_REL = "work/evo_pkg05_ev14_ev13_v1"
U20_REL = "work/evo_u20_mother_baseline_v1"
PKG03_REL = "work/evo_pkg03_ev10_11_12_v1"
PKG04_REL = "work/evo_pkg04_ev16_shock_v1"
EV01C_REL = "work/evo_ev01_01c_d10_v1"
CLOCK_EDGES_REL = EV01C_REL + "/d_only_local/clock_edges.parquet"
U20_INPUT_MANIFEST_REL = U20_REL + "/INPUT_MANIFEST.json"
EV01C_INPUT_MANIFEST_REL = EV01C_REL + "/INPUT_MANIFEST.json"
PKG04_FAMILY_MANIFEST_REL = PKG04_REL + "/evidence/family_manifest.json"

D_CUTOFF_SHANGHAI_EXCLUSIVE = 1704067200  # 2024-01-01 00:00:00+08:00
P_TRAIN_END_SHANGHAI_EXCLUSIVE = 1577836800  # 2020-01-01 00:00:00+08:00
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
TRAIN_YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019)
INNER_START_YEAR = 2018
SEED_ROOT = 20261216
P1_N_ROUNDS = 2000
P2_BOOTSTRAP_B = 20000
FAMILY_M_U = 6
ALPHA_FAMILY = 0.05
ALPHA_BONF_U = ALPHA_FAMILY / FAMILY_M_U
G2_DELTA_AUC = 0.020
G2_DELTA_BS = 0.020
G2_MIN_CLS_FLOOR = -0.010
ACTIVE_OVR_CLASSES: Tuple[int, ...] = (0, 1)
RARE_DISCLOSED_CLASSES: Tuple[int, ...] = (2, 3)
SUBBRANCH_05_MIN_CLASS_N = 100
SAMPLE_GATE_MIN_EVENTS = 500
SAMPLE_GATE_MIN_BLOCKS = 100
SAMPLE_GATE_MIN_TOTAL_BLOCKS = 1000

# EV14 protocol constants (single-valued, zero search)
TF_PARENT_MIN = 240
TF_CHILD_MIN = 60
N_CHILD_FULL = 4
ATR_PERIOD = 60
H_PRIMARY = 8
H_DIAGNOSTIC: Tuple[int, ...] = (4, 32)
UP_WALL_A = 1.5
DN_WALL_A = 1.0
PURGE_BUFFER_BARS = 4
BLOCK_LEN = 8
TREND_AGE_CAP = 32
LEAD_LAG_LANDMARKS_60M: Tuple[int, ...] = (1, 2, 4, 8, 16)

FP_CLEAN_ADVANCE = 0
FP_EARLY_BREAKDOWN = 1
FP_UNRESOLVED_DRIFT = 2
FP_AMBIGUOUS_SAME_BAR = 3
FP_RIGHT_CENSORED = -1

# Ledger anchors (append-only)
LEDGER_PRE_CP3_LINES = 319
LEDGER_PRE_CP3_BYTES = 212541
LEDGER_PRE_CP3_SHA256 = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"
LEDGER_PRE_3C_BYTES = 224702
LEDGER_PRE_3C_SHA256 = "62013540617ef51bfcd0d7aad4391526a5e17eb3cd202467bdf62010f374f400"
LEDGER_PRE_4A_LINES = 331
LEDGER_PRE_4A_BYTES = 227694
LEDGER_PRE_4A_SHA256 = "8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f"
LEDGER_LINES_320_331_SHA256 = "f24eb377a986b492eb15862432c1197bac2365a955062a99db4bd1a068f5ca2c"
FIRST_TRIAL_ID = 423
TRIAL_IDS = {"EV14_PRE_REGISTERED": 423, "EV14_FINAL_RESULT": 424,
             "EV13_CONDITIONAL_GATE_EVALUATED": 425, "EV13_FINAL_RESULT": 426}

# CP-3 sealed voting slot p-values carried into the m_U = 6 family
CP3_SLOT_P: Dict[str, float] = {
    "EV10": 1.0,
    "EV11": 0.6890155492225388,
    "EV16": 0.44587770611469424,
    "SEC10_3": 1.0,
}

BASE_FEATURES: Tuple[str, ...] = (
    "b_log_atr60_atr240", "mask_missing_atr240", "q_log_atr14_atr60", "b_sq", "q_sq", "b_q",
    "log_atr24_atr60", "disp_1", "disp_4", "disp_16", "abs_disp_16",
    "signed_body", "signed_open_gap", "signed_wick_asym", "bar_range_atr", "signed_pos20",
    "path_eff_16", "mean_range_16_atr", "mask_zero_range20", "mask_zero_path16",
    "trend_age_signed", "n_child_frac", "mask_incomplete_children",
)
TRIPLE_KEYS: Tuple[str, ...] = ("disp", "range", "path")
ORDERED_COLS: Tuple[str, ...] = tuple("ord_c%d_%s" % (k, t) for k in range(N_CHILD_FULL) for t in TRIPLE_KEYS)
MULTISET_COLS: Tuple[str, ...] = tuple("ms_r%d_%s" % (k, t) for k in range(N_CHILD_FULL) for t in TRIPLE_KEYS)


class EV14Reject(Exception):
    """Hard rejection (unclosed parent lookahead, cross-contract splice, missing-child misuse)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__("%s: %s" % (code, detail))
        self.code = code


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=float)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------
# Parent / child mapping
# ---------------------------------------------------------------------------------------------
def aggregate_parent_from_children(children: Sequence[Dict[str, float]]) -> Dict[str, float]:
    if not children:
        raise EV14Reject("EMPTY_PARENT", "no child bars")
    return {
        "open": float(children[0]["open"]),
        "high": max(float(c["high"]) for c in children),
        "low": min(float(c["low"]) for c in children),
        "close": float(children[-1]["close"]),
    }


def map_children_to_parent(
    parent: Dict[str, Any], candidates: Sequence[Dict[str, Any]], decision_ts: int,
) -> List[Dict[str, Any]]:
    """Strict same-contract causal child mapping.

    Rejects: parent not closed at decision_ts (unclosed-parent lookahead), child of another contract
    (cross-contract splice), child closing after the parent close, child count > 4.
    Returns the chronologically ordered real children (possibly < 4: missing children are NEVER fabricated).
    """
    if int(parent["close_ts"]) > int(decision_ts):
        raise EV14Reject("UNCLOSED_PARENT_LOOKAHEAD", "parent close %d > decision %d" % (parent["close_ts"], decision_ts))
    kids: List[Dict[str, Any]] = []
    for c in candidates:
        if not (int(c["open_ts"]) >= int(parent["open_ts"]) and int(c["close_ts"]) <= int(parent["close_ts"])):
            continue
        if str(c["contract_id"]) != str(parent["contract_id"]):
            raise EV14Reject("CROSS_CONTRACT_SPLICE", "%s != %s" % (c["contract_id"], parent["contract_id"]))
        kids.append(c)
    kids.sort(key=lambda r: int(r["open_ts"]))
    if len(kids) > N_CHILD_FULL:
        raise EV14Reject("TOO_MANY_CHILDREN", str(len(kids)))
    for a, b in zip(kids[:-1], kids[1:]):
        if int(b["open_ts"]) < int(a["close_ts"]):
            raise EV14Reject("OVERLAPPING_CHILDREN", "%d < %d" % (b["open_ts"], a["close_ts"]))
    if kids and int(kids[-1]["close_ts"]) > int(parent["close_ts"]):
        raise EV14Reject("CHILD_AFTER_PARENT_CLOSE", "")
    return kids


def child_triples(children: Sequence[Dict[str, float]], prev_close: float, A: float, side: int) -> List[Tuple[float, float, float]]:
    """EV10 triple per 60m child segment (segment length 1 bar): (s*dC/A, (H-L)/A, |dC|/A), start = prior close."""
    if not (A > 0.0) or not math.isfinite(A):
        raise EV14Reject("BAD_A", str(A))
    s = float(side)
    out: List[Tuple[float, float, float]] = []
    pc = float(prev_close)
    for c in children:
        dc = float(c["close"]) - pc
        out.append((s * dc / A, (float(c["high"]) - float(c["low"])) / A, abs(dc) / A))
        pc = float(c["close"])
    return out


def ordered_block(triples: Sequence[Tuple[float, float, float]]) -> List[float]:
    if len(triples) != N_CHILD_FULL:
        raise EV14Reject("MISSING_CHILD_NO_ORDERED_BLOCK", str(len(triples)))
    return [float(v) for t in triples for v in t]


def multiset_block(triples: Sequence[Tuple[float, float, float]]) -> List[float]:
    if len(triples) != N_CHILD_FULL:
        raise EV14Reject("MISSING_CHILD_NO_MULTISET_BLOCK", str(len(triples)))
    return [float(v) for t in sorted(tuple(x) for x in triples) for v in t]


def candidate_blocks_with_fallback(children: Sequence[Dict[str, float]], prev_close: float, A: float, side: int) -> Dict[str, Any]:
    """Both arms share the IDENTICAL pure-parent fallback when < 4 real children exist."""
    if len(children) < N_CHILD_FULL:
        return {"complete": False, "ordered": None, "multiset": None, "fallback": "PURE_PARENT_BASELINE_BOTH_ARMS"}
    tr = child_triples(children, prev_close, A, side)
    return {"complete": True, "ordered": ordered_block(tr), "multiset": multiset_block(tr), "fallback": None}


# ---------------------------------------------------------------------------------------------
# 240m parent pure-U baseline (isomorphic to U20 V1/U1 on 240m own-contract bars)
# ---------------------------------------------------------------------------------------------
def _tr(H: Sequence[float], L: Sequence[float], C: Sequence[float], i: int) -> float:
    pc = float(C[i - 1])
    return max(float(H[i]) - float(L[i]), abs(float(H[i]) - pc), abs(float(L[i]) - pc))


def atr_at(H: Sequence[float], L: Sequence[float], C: Sequence[float], period: int, j: int) -> Optional[float]:
    """Exact U20 `_rolling_atr_np` semantics: defined iff j >= period, window TR[j-period+1..j]."""
    if j < period or j >= len(C):
        return None
    v = sum(_tr(H, L, C, i) for i in range(j - period + 1, j + 1)) / float(period)
    return v if (math.isfinite(v) and v > 0.0) else None


def parent_baseline_features(
    O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float], bi: int, side: int, n_child: int,
) -> Dict[str, float]:
    """Strictly causal (bars <= bi only) parent baseline features; pure D-75 (no clock / symbol)."""
    a60 = atr_at(H, L, C, 60, bi)
    if a60 is None:
        raise EV14Reject("MISSING_ATR60_240M", str(bi))
    a14 = atr_at(H, L, C, 14, bi)
    a24 = atr_at(H, L, C, 24, bi)
    a240 = atr_at(H, L, C, 240, bi)
    s = float(side)
    o, h, l, c = float(O[bi]), float(H[bi]), float(L[bi]), float(C[bi])
    f: Dict[str, float] = {}
    if a240 is not None:
        f["b_log_atr60_atr240"] = math.log(a60 / a240)
        f["mask_missing_atr240"] = 0.0
    else:
        f["b_log_atr60_atr240"] = float("nan")
        f["mask_missing_atr240"] = 1.0
    f["q_log_atr14_atr60"] = math.log(a14 / a60)
    bv = f["b_log_atr60_atr240"]
    qv = f["q_log_atr14_atr60"]
    f["b_sq"] = bv * bv if math.isfinite(bv) else float("nan")
    f["q_sq"] = qv * qv
    f["b_q"] = bv * qv if math.isfinite(bv) else float("nan")
    f["log_atr24_atr60"] = math.log(a24 / a60)
    f["disp_1"] = s * (c - float(C[bi - 1])) / a60
    f["disp_4"] = s * (c - float(C[bi - 4])) / a60
    f["disp_16"] = s * (c - float(C[bi - 16])) / a60
    f["abs_disp_16"] = abs(c - float(C[bi - 16])) / a60
    f["signed_body"] = s * (c - o) / a60
    f["signed_open_gap"] = s * (o - float(C[bi - 1])) / a60
    f["signed_wick_asym"] = s * ((min(o, c) - l) - (h - max(o, c))) / a60
    f["bar_range_atr"] = (h - l) / a60
    lo20 = min(float(x) for x in L[bi - 19: bi + 1])
    hi20 = max(float(x) for x in H[bi - 19: bi + 1])
    span = hi20 - lo20
    if span > 0.0:
        f["signed_pos20"] = s * (2.0 * (c - lo20) / span - 1.0)
        f["mask_zero_range20"] = 0.0
    else:
        f["signed_pos20"] = 0.0
        f["mask_zero_range20"] = 1.0
    path16 = sum(abs(float(C[i]) - float(C[i - 1])) for i in range(bi - 15, bi + 1))
    if path16 > 0.0:
        f["path_eff_16"] = s * (c - float(C[bi - 16])) / path16
        f["mask_zero_path16"] = 0.0
    else:
        f["path_eff_16"] = 0.0
        f["mask_zero_path16"] = 1.0
    f["mean_range_16_atr"] = (sum(float(H[i]) - float(L[i]) for i in range(bi - 15, bi + 1)) / 16.0) / a60
    age = 0
    k = bi
    while k >= 1 and age < TREND_AGE_CAP and s * (float(C[k]) - float(C[k - 1])) > 0.0:
        age += 1
        k -= 1
    f["trend_age_signed"] = age / float(TREND_AGE_CAP)
    f["n_child_frac"] = n_child / float(N_CHILD_FULL)
    f["mask_incomplete_children"] = 0.0 if n_child >= N_CHILD_FULL else 1.0
    f["atr60_240m"] = a60
    return f


def mirror_ohlc(O, H, L, C, c_ref: float):
    """Additive reflection around c_ref: (O',H',L',C') = (2c-O, 2c-L, 2c-H, 2c-C)."""
    return ([2.0 * c_ref - float(x) for x in O], [2.0 * c_ref - float(x) for x in L],
            [2.0 * c_ref - float(x) for x in H], [2.0 * c_ref - float(x) for x in C])


# ---------------------------------------------------------------------------------------------
# H-bar 4-state first passage with causal 60m-child then 5m-sub-bar disambiguation
# ---------------------------------------------------------------------------------------------
def _hits(side: int, o: float, h: float, l: float, up: float, dn: float) -> Tuple[bool, bool, bool, bool]:
    if side == 1:
        return h >= up, l <= dn, o >= up, o <= dn
    return l <= up, h >= dn, o <= up, o >= dn


def first_passage_4state(
    side: int, c_t: float, A: float, horizon: int, future_parents: Sequence[Dict[str, Any]], rem_same: int,
) -> Dict[str, Any]:
    """future_parents[j] = {"open","high","low","close","children":[{"open","high","low","close","subbars":[...]}, ...]}.

    Returns {"state", "first_hit_parent", "resolved_by"}; right-censored iff rem_same < horizon (no hit before end).
    """
    s = float(side)
    up = c_t + s * UP_WALL_A * A
    dn = c_t - s * DN_WALL_A * A
    complete = rem_same >= horizon
    n_av = min(horizon, len(future_parents))
    for j in range(n_av):
        p = future_parents[j]
        hu, hd, ou, od = _hits(side, float(p["open"]), float(p["high"]), float(p["low"]), up, dn)
        if hu and not hd:
            return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "240m_parent"}
        if hd and not hu:
            return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "240m_parent"}
        if hu and hd:
            if ou and not od:
                return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "240m_open"}
            if od and not ou:
                return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "240m_open"}
            for ch in p.get("children", []):
                cu, cd, cou, cod = _hits(side, float(ch["open"]), float(ch["high"]), float(ch["low"]), up, dn)
                if cu and not cd:
                    return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "60m_child"}
                if cd and not cu:
                    return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "60m_child"}
                if cu and cd:
                    if cou and not cod:
                        return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "60m_child_open"}
                    if cod and not cou:
                        return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "60m_child_open"}
                    for sb in ch.get("subbars", []):
                        su, sd, sou, sod = _hits(side, float(sb["open"]), float(sb["high"]), float(sb["low"]), up, dn)
                        if su and not sd:
                            return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "5m_subbar"}
                        if sd and not su:
                            return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "5m_subbar"}
                        if su and sd:
                            if sou and not sod:
                                return {"state": FP_CLEAN_ADVANCE, "first_hit_parent": j + 1, "resolved_by": "5m_subbar_open"}
                            if sod and not sou:
                                return {"state": FP_EARLY_BREAKDOWN, "first_hit_parent": j + 1, "resolved_by": "5m_subbar_open"}
                            break
                    return {"state": FP_AMBIGUOUS_SAME_BAR, "first_hit_parent": j + 1, "resolved_by": "same_bar_unresolved"}
            return {"state": FP_AMBIGUOUS_SAME_BAR, "first_hit_parent": j + 1, "resolved_by": "same_bar_no_child_tie"}
    if complete:
        return {"state": FP_UNRESOLVED_DRIFT, "first_hit_parent": 0, "resolved_by": "unhit_complete"}
    return {"state": FP_RIGHT_CENSORED, "first_hit_parent": 0, "resolved_by": "right_censored"}


# ---------------------------------------------------------------------------------------------
# Synthetic counterexamples (D1.2 §8.2 T02 / X01)
# ---------------------------------------------------------------------------------------------
def build_t02_fixture() -> Dict[str, Any]:
    raw = [(100, 103, 100, 100), (100, 100, 99, 100), (100, 101, 100, 101), (101, 102, 101, 102)]
    base = []
    for k, (o, h, l, c) in enumerate(raw):
        base.append({"open": float(o), "high": float(h), "low": float(l), "close": float(c),
                     "open_ts": 1000 + 3600 * k, "close_ts": 1000 + 3600 * (k + 1), "contract_id": "SYN.T02"})
    swapped = [dict(base[1]), dict(base[0]), dict(base[2]), dict(base[3])]
    for k in range(4):
        swapped[k]["open_ts"] = 1000 + 3600 * k
        swapped[k]["close_ts"] = 1000 + 3600 * (k + 1)
    parent = {"open_ts": 1000, "close_ts": 1000 + 4 * 3600, "contract_id": "SYN.T02"}
    return {"children_a": base, "children_b": swapped, "parent": parent, "prev_close": 100.0, "A": 1.0}


def wilson_ci_95(k: int, n: int, z: float = 1.95996398454) -> Tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = k / float(n)
    den = 1.0 + z * z / n
    ctr = (p + z * z / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return max(0.0, ctr - half), min(1.0, ctr + half)


def holm_table(pvals: Dict[str, float], alpha: float = ALPHA_FAMILY) -> Dict[str, Any]:
    items = sorted(pvals.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(items)
    out: Dict[str, Any] = {}
    still = True
    for i, (k, p) in enumerate(items):
        thr = alpha / float(m - i)
        rej = bool(still and p <= thr)
        if not rej:
            still = False
        out[k] = {"p": p, "rank": i + 1, "holm_threshold": thr, "holm_reject": rej, "bonf_threshold": alpha / float(m)}
    return {"m": m, "alpha": alpha, "slots": out}
