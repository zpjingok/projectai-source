"""Pure Python 3.9.6 standard-library core contracts, statistical operators,
Wilson 95% gates, Holm step-down, D10 cost contracts, and ledger anchors for
LC5-EVO-D1.2 / D-88 CP-4 / Container 4C (`X20`: Dual-Track Read-Only Handoff Bridge · G3).

ZERO third-party imports so offline replay under `/usr/bin/python3 -B -W error::ResourceWarning`
is 100% self-contained in any clean empty `/tmp` directory.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SANDBOX_REL: str = "work/evo_x20_handoff_bridge_v1"
PROTOCOL_ID: str = "LC5-EVO-D1.2-CP4-4C-X20-HANDOFF-BRIDGE-V1"
WORK_ORDER_STR: str = "LC5-EVO-D1.2 / D-88 CP-4 / Container 4C / X20 (Dual-Track Read-Only Handoff Bridge · G3)"
GIT_HEAD_CP3: str = "a136a19501688d7c1077cdb1c3eba55c84519e1f"
BASELINE_CONTRACT_ANCHOR_HEAD: str = "ac93aefb6fe14dd1941b3144b2221b010fc1f209"
ASSIGNMENT_STARTED_AT_UTC: str = "2026-12-18T15:21:14Z"

# Hard temporal & symbol locks
D_CUTOFF_SHANGHAI_EXCLUSIVE: int = 1704067200  # 2024-01-01 00:00:00+08:00
D_CUTOFF_UTC_EXCLUSIVE: int = 1704038400  # 2024-01-01 00:00:00Z
SHANGHAI_UTC_OFFSET_SEC: int = 28800
P_TRAIN_END_SHANGHAI_EXCLUSIVE: int = 1577836800  # 2020-01-01 00:00:00+08:00

D10_SYMBOLS: Tuple[str, ...] = (
    "CZCE.OI",
    "CZCE.SA",
    "DCE.jm",
    "DCE.lh",
    "DCE.p",
    "INE.sc",
    "SHFE.ni",
    "SHFE.ru",
    "SHFE.sn",
    "SHFE.sp",
)
D10_SYMBOL_TO_IDX: Dict[str, int] = {s: i for i, s in enumerate(D10_SYMBOLS)}

TRAIN_YEARS: Tuple[int, ...] = (2016, 2017, 2018, 2019)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
ALL_D_YEARS: Tuple[int, ...] = TRAIN_YEARS + OUTER_VAL_YEARS

# Statistical & calibration constants (D1.2 §3.3(3), §3.4, §8.1)
SEED_ROOT: int = 20261216
G3_DELTA_ATR60: float = 0.05
G3_2DELTA_ATR60: float = 0.10
G3_HORIZON_BARS: int = 32
G3_PURGE_BUFFER_BARS: int = 4
G3_RANDOM_STREAMS_M: int = 1000
P0_BISECTION_ROUNDS: int = 64
P0_CONFIRM_ROUNDS: int = 128
P1_N_ROUNDS: int = 2000
P2_BOOTSTRAP_B: int = 20000
WILSON_Z_95: float = 1.95996398454
ALPHA_FAMILY: float = 0.05
MIN_EPISODES_PER_OUTER_YEAR_G4: int = 30
MIN_EPISODES_TOTAL_OUTER_G4: int = 200
MIN_EPISODES_PER_OUTER_YEAR_G3: int = 100

# Ledger prefix anchors (immutable byte-exact locks up to pre-4C line 335)
LEDGER_PRE_CP3_LINES: int = 319
LEDGER_PRE_CP3_BYTES: int = 212541
LEDGER_PRE_CP3_SHA256: str = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"

LEDGER_PRE_4A_LINES: int = 331
LEDGER_PRE_4A_BYTES: int = 227694
LEDGER_PRE_4A_SHA256: str = "8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f"

LEDGER_PRE_4C_LINES: int = 335
LEDGER_PRE_4C_BYTES: int = 232902
LEDGER_PRE_4C_SHA256: str = "b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31"

# Upstream sealed paths (read-only)
EV01C_REL: str = "work/evo_ev01_01c_d10_v1"
EV02_REL: str = "work/evo_ev02_core_v2_isolation_v1"
EV03_REL: str = "work/evo_ev03_fill_bridge_v1"
U20_REL: str = "work/evo_u20_mother_baseline_v1"
PKG03_REL: str = "work/evo_pkg03_ev10_11_12_v1"
PKG04_REL: str = "work/evo_pkg04_ev16_shock_v1"
PKG05_REL: str = "work/evo_pkg05_ev14_ev13_v1"
PKG07_REL: str = "work/evo_pkg07_ev30_capabilities_v1"
E01_REL: str = "work/e01_data_bridge_v1"
E02_REL: str = "work/e02_atr60_denom_v1"
E03_REL: str = "work/e03_world_first_passage_v1"

# Certified EV03 D10 cost table (exact Decimal, 1.2x fee safety buffer, ADV-02B-RT-02 max(intraday, overnight))
FEE_BUFFER_MULT: Decimal = Decimal("1.2")
D10_COST_SPECS: Dict[str, Dict[str, str]] = {
    "CZCE.OI": {"mult": "10", "tick": "1.0", "fee_intraday": "4.0", "fee_overnight": "4.0", "fee_src": "OFF"},
    "CZCE.SA": {"mult": "20", "tick": "1.0", "fee_intraday": "3.872", "fee_overnight": "3.872", "fee_src": "3RD"},
    "DCE.jm": {"mult": "60", "tick": "0.5", "fee_intraday": "16.718", "fee_overnight": "16.718", "fee_src": "3RD"},
    "DCE.lh": {"mult": "16", "tick": "5.0", "fee_intraday": "49.536", "fee_overnight": "33.024", "fee_src": "3RD"},
    "DCE.p": {"mult": "10", "tick": "2.0", "fee_intraday": "5.0", "fee_overnight": "5.0", "fee_src": "3RD"},
    "INE.sc": {"mult": "1000", "tick": "0.1", "fee_intraday": "20.0", "fee_overnight": "40.0", "fee_src": "OFF"},
    "SHFE.ni": {"mult": "1", "tick": "10.0", "fee_intraday": "6.0", "fee_overnight": "6.0", "fee_src": "OFF"},
    "SHFE.ru": {"mult": "10", "tick": "5.0", "fee_intraday": "3.0", "fee_overnight": "6.0", "fee_src": "OFF"},
    "SHFE.sn": {"mult": "1", "tick": "10.0", "fee_intraday": "6.0", "fee_overnight": "6.0", "fee_src": "OFF"},
    "SHFE.sp": {"mult": "10", "tick": "2.0", "fee_intraday": "1.999", "fee_overnight": "3.998", "fee_src": "OFF"},
}


def cost_2t_price_units(symbol: str) -> float:
    """Round-trip 2-tick slippage + conservative 1.2x buffered round-trip fee in price units."""
    spec = D10_COST_SPECS[symbol]
    mult = Decimal(spec["mult"])
    tick = Decimal(spec["tick"])
    fee_max = max(Decimal(spec["fee_intraday"]), Decimal(spec["fee_overnight"])) * FEE_BUFFER_MULT
    # Round-trip 2t slippage = 2 * tick in price units (matching EV03 costs.py slippage_cny(1, 2) / mult)
    cost_px = Decimal("2") * tick + (fee_max / mult)
    return float(cost_px)


def quantize_price_to_tick(price: float, tick: Decimal) -> Decimal:
    p = Decimal(str(price))
    steps = (p / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return steps * tick


def quantize_stop_dist_to_tick(raw_dist: float, tick: Decimal, min_ticks: int = 2) -> Decimal:
    d = Decimal(str(raw_dist))
    steps = (d / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if steps < Decimal(min_ticks):
        steps = Decimal(min_ticks)
    return steps * tick


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Dict[str, Any]:
    """Exact two-sided Wilson 95% interval using z = 1.95996398454 (no rounding before gate)."""
    if n <= 0:
        return {"k": int(k), "n": int(n), "rate": None, "low": None, "high": None, "mc_se": None}
    p = float(k) / float(n)
    z2 = z * z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    mc_se = math.sqrt(p * (1.0 - p) / float(n))
    return {
        "k": int(k),
        "n": int(n),
        "rate": p,
        "low": max(0.0, center - half),
        "high": min(1.0, center + half),
        "mc_se": mc_se,
    }


def evaluate_fp_gate_2000(k: int, n: int = P1_N_ROUNDS) -> Dict[str, Any]:
    """D1.2 §3.4 exact FP gate for N=2,000: <=126 PASS, 127..173 HOLD, >=174 FAIL."""
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "FAIL" if (ci["low"] is not None and ci["low"] > 0.075) else (
            "PASS" if (ci["high"] is not None and ci["high"] <= 0.075) else "HOLD"
        )
    else:
        if k <= 126:
            verdict = "PASS"
        elif k <= 173:
            verdict = "HOLD"
        else:
            verdict = "FAIL"
    ci["verdict"] = verdict
    ci["gate_kind"] = "FALSE_POSITIVE_MAX_126_PASS_127_173_HOLD_GE174_FAIL"
    return ci


def evaluate_power_gate_2000(k: int, n: int = P1_N_ROUNDS) -> Dict[str, Any]:
    """D1.2 §3.4 exact Power gate for N=2,000: >=1,636 PASS, 1,565..1,635 HOLD, <=1,564 FAIL."""
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "PASS" if (ci["low"] is not None and ci["low"] >= 0.80) else (
            "FAIL" if (ci["high"] is not None and ci["high"] < 0.80) else "HOLD"
        )
    else:
        if k >= 1636:
            verdict = "PASS"
        elif k >= 1565:
            verdict = "HOLD"
        else:
            verdict = "FAIL"
    ci["verdict"] = verdict
    ci["gate_kind"] = "POWER_MIN_1636_PASS_1565_1635_HOLD_LE1564_FAIL"
    return ci


def holm_stepdown(p_map: Dict[str, float], alpha: float = ALPHA_FAMILY) -> Dict[str, Any]:
    """Exact Holm-Bonferroni step-down procedure preserving FWER <= alpha."""
    m = len(p_map)
    if m == 0:
        return {"alpha": alpha, "m": 0, "n_rejected": 0, "slots": {}}
    ordered = sorted(p_map.items(), key=lambda kv: (float(kv[1]), str(kv[0])))
    slots: Dict[str, Any] = {}
    still_rejecting = True
    n_rejected = 0
    bonf_thr = alpha / float(m)
    for rank_idx, (name, p_val) in enumerate(ordered):
        p = float(p_val)
        holm_thr = alpha / float(m - rank_idx)
        if still_rejecting and p <= holm_thr:
            rej = True
            n_rejected += 1
        else:
            rej = False
            still_rejecting = False
        slots[name] = {
            "p": p,
            "rank": rank_idx + 1,
            "holm_threshold": holm_thr,
            "bonf_threshold": bonf_thr,
            "holm_reject": rej,
        }
    return {
        "alpha": alpha,
        "m": m,
        "bonf_first_slot_threshold": bonf_thr,
        "n_rejected": n_rejected,
        "slots": slots,
    }


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf_approx(p: float) -> float:
    """Acklam's rational approximation to standard normal inverse CDF (pure stdlib, max err < 1.15e-9)."""
    if not (0.0 < p < 1.0):
        raise ValueError("p must be strictly in (0, 1)")
    a = (
        -3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
        1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
        6.680131188771972e01, -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
        -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
    )
