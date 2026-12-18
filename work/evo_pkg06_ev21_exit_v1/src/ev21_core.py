"""Pure Python 3.9.6 standard-library core contracts, statistical operators,
Wilson 95% gates, Holm step-down (m_action = 12), D10 cost contracts (1t primary + 2t stress),
EV10 4x8 pure-Python reference, and synthetic T09 / T16 / G-NEW-03 reference operators for
LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 (`EV21` Fixed-Entry Exit · G4 · m_action = 12).

ZERO third-party imports so offline replay under `/usr/bin/python3 -B -W error::ResourceWarning`
is 100% self-contained in any clean empty `/tmp` directory.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SANDBOX_REL: str = "work/evo_pkg06_ev21_exit_v1"
PROTOCOL_ID: str = "LC5-EVO-D1.2-CP4-4D-PKG06-EV21-EXIT-V1"
WORK_ORDER_STR: str = (
    "LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 / EV21 "
    "(Fixed-Entry Adaptive Exit vs Hold · G4 · m_action = 12)"
)
GIT_HEAD_CP3: str = "a136a19501688d7c1077cdb1c3eba55c84519e1f"
BASELINE_CONTRACT_ANCHOR_HEAD: str = "ac93aefb6fe14dd1941b3144b2221b010fc1f209"
ASSIGNMENT_STARTED_AT_UTC: str = "2026-12-18T15:46:41Z"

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
INNER_OOF_TRAIN_YEARS: Tuple[int, ...] = (2018, 2019)
OUTER_VAL_YEARS: Tuple[int, ...] = (2020, 2021, 2022, 2023)
ALL_D_YEARS: Tuple[int, ...] = TRAIN_YEARS + OUTER_VAL_YEARS

# Action-family & EV21 protocol constants (D1.2 §6 EV21, §7.1, §8.1)
SEED_ROOT: int = 20261216
FAMILY_M_ACTION: int = 12
ALPHA_FAMILY: float = 0.05
ALPHA_BONF_ACTION: float = ALPHA_FAMILY / float(FAMILY_M_ACTION)  # 0.004166666666666667

R_REF_CNY: Decimal = Decimal("5000")
R_REF_FLOAT: float = 5000.0
MARGIN_RATE_CONSERVATIVE: float = 0.15

EPISODE_HORIZON_H: int = 32
MAX_ACTIONABLE_BAR: int = 31  # t in {1..31}
PURGE_BUFFER_BARS: int = 4
G4_DELTA_R_REF: float = 0.02
G4_2DELTA_R_REF: float = 0.04
KAPPA_GRID_R_REF: Tuple[float, ...] = (0.0, 0.05, 0.10, 0.20, 0.30)
RIDGE_L2_GRID: Tuple[float, ...] = (1.0, 10.0, 100.0, 1000.0)
INNER_TOP5_RETENTION_MIN: float = 0.90
OUTER_TOP5_RETENTION_MIN: float = 0.85
A34_FIXED_TIME_BARS: int = 8

P0_BISECTION_ROUNDS: int = 64
P0_CONFIRM_ROUNDS: int = 128
P1_N_ROUNDS: int = 2000
P2_BOOTSTRAP_B: int = 20000
WILSON_Z_95: float = 1.95996398454
MIN_EPISODES_PER_OUTER_YEAR_G4: int = 30
MIN_EPISODES_TOTAL_OUTER_G4: int = 200

# Ceiling inheritance from 4C (X20) & D1.2 §6 L368 / §8.1 L563
INHERITED_4D_CEILING: str = "DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN"

# EV10 G0 feature engineering constants (reused read-only)
EV10_N_SEG: int = 4
EV10_SEG_LEN: int = 8
EV10_WINDOW: int = EV10_N_SEG * EV10_SEG_LEN  # 32

# Pre-frozen 12-slot Action Family (m_action = 12, NEVER shrink < 12)
ACTION_FAMILY_SLOTS_SPEC: Tuple[Dict[str, Any], ...] = (
    {"slot_id": "ACT_01_EV20", "card": "EV20", "gate": "G4", "pre_status": "STOPPED_BY_EV16_RISK_GATE", "active_in_4d": False, "default_p": 1.0, "reason": "Upstream EV16 failed G2 risk gate (p=0.445878)"},
    {"slot_id": "ACT_02_EV21", "card": "EV21", "gate": "G4", "pre_status": "PRIMARY_ACTIVE_SLOT", "active_in_4d": True, "default_p": 1.0, "reason": "Primary Container 4D fixed-entry adaptive exit vs hold slot"},
    {"slot_id": "ACT_03_EV32", "card": "EV32", "gate": "G4", "pre_status": "STOPPED_BY_EV16_RISK_GATE", "active_in_4d": False, "default_p": 1.0, "reason": "Upstream EV16 failed G2 risk gate"},
    {"slot_id": "ACT_04_EV22", "card": "EV22", "gate": "G4", "pre_status": "STOPPED_BY_EV16_RISK_GATE", "active_in_4d": False, "default_p": 1.0, "reason": "Upstream EV16 failed G2 risk gate & A33 parent unsigned"},
    {"slot_id": "ACT_05_EV31", "card": "EV31", "gate": "G4", "pre_status": "RESERVED_PHASE2", "active_in_4d": False, "default_p": 1.0, "reason": "Phase-2 package 09 (A33 reopen sizing)"},
    {"slot_id": "ACT_06_EV33", "card": "EV33", "gate": "G4", "pre_status": "RESERVED_PHASE2", "active_in_4d": False, "default_p": 1.0, "reason": "Phase-2 package 10 (protected add-on)"},
    {"slot_id": "ACT_07_EV35", "card": "EV35", "gate": "G4", "pre_status": "RESERVED_PHASE2", "active_in_4d": False, "default_p": 1.0, "reason": "Phase-2 package 11 (split sleeve core+tactical)"},
    {"slot_id": "ACT_08_EV36", "card": "EV36", "gate": "G4_G6", "pre_status": "RESERVED_PHASE2", "active_in_4d": False, "default_p": 1.0, "reason": "Phase-2 package 12 (cross-strategy collision priority)"},
    {"slot_id": "ACT_09_SEC10_6_1", "card": "SEC10_6_1", "gate": "G4", "pre_status": "BLOCKED_OR_DEFERRED_PREREQ", "active_in_4d": False, "default_p": 1.0, "reason": "D1.2 §8.3 L630: requires 15m cross-tf mapping & execution permit"},
    {"slot_id": "ACT_10_SEC10_6_2", "card": "SEC10_6_2", "gate": "G4", "pre_status": "BLOCKED_OR_DEFERRED_PREREQ", "active_in_4d": False, "default_p": 1.0, "reason": "D1.2 §8.3 L630: requires §10.5 conflict I prereq"},
    {"slot_id": "ACT_11_SEC10_6_3", "card": "SEC10_6_3", "gate": "G4", "pre_status": "BLOCKED_OR_DEFERRED_PREREQ", "active_in_4d": False, "default_p": 1.0, "reason": "D1.2 §8.3 L632 & §10.6 ③: deferred behind primary EV21 & unsigned W22/W23 local MA prereq"},
    {"slot_id": "ACT_12_SEC10_6_4", "card": "SEC10_6_4", "gate": "G4", "pre_status": "BLOCKED_OR_DEFERRED_PREREQ", "active_in_4d": False, "default_p": 1.0, "reason": "D1.2 §8.3 L632 & §10.6 ④: deferred behind §10.6 ③ & unsigned §10.5 background conflict I prereq"},
)

# 7 Mandatory EV21 IUT Comparators (D1.2 §8.1 L553)
EV21_SEVEN_COMPARATORS: Tuple[str, ...] = (
    "E1",
    "B_age_end",
    "B_no_ev10",
    "R_age_hash",
    "A32_be_prot",
    "A34_fixed8",
    "S_best_simple_inner",
)
DETERMINISTIC_SIMPLE_ARMS: Tuple[str, ...] = ("E1", "A32_be_prot", "A34_fixed8")

# Ledger prefix anchors (immutable byte-exact locks up to pre-4D line 337)
LEDGER_PRE_CP3_LINES: int = 319
LEDGER_PRE_CP3_BYTES: int = 212541
LEDGER_PRE_CP3_SHA256: str = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"

LEDGER_PRE_4A_LINES: int = 331
LEDGER_PRE_4A_BYTES: int = 227694
LEDGER_PRE_4A_SHA256: str = "8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f"

LEDGER_PRE_4C_LINES: int = 335
LEDGER_PRE_4C_BYTES: int = 232902
LEDGER_PRE_4C_SHA256: str = "b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31"

LEDGER_PRE_4D_LINES: int = 337
LEDGER_PRE_4D_BYTES: int = 236153
LEDGER_PRE_4D_SHA256: str = "dd2d51e1a6a8aeca85915af88144a5f7fcf60897291a5cb2ee14b8617812d7f3"

# Upstream sealed paths (read-only)
EV01C_REL: str = "work/evo_ev01_01c_d10_v1"
EV02_REL: str = "work/evo_ev02_core_v2_isolation_v1"
EV03_REL: str = "work/evo_ev03_fill_bridge_v1"
U20_REL: str = "work/evo_u20_mother_baseline_v1"
PKG03_REL: str = "work/evo_pkg03_ev10_11_12_v1"
PKG04_REL: str = "work/evo_pkg04_ev16_shock_v1"
PKG05_REL: str = "work/evo_pkg05_ev14_ev13_v1"
PKG07_REL: str = "work/evo_pkg07_ev30_capabilities_v1"
X20_REL: str = "work/evo_x20_handoff_bridge_v1"
E01_REL: str = "work/e01_data_bridge_v1"
E02_REL: str = "work/e02_atr60_denom_v1"
E03_REL: str = "work/e03_world_first_passage_v1"

X20_FROZEN_EPISODES_REL: str = X20_REL + "/d_only_local/x20_frozen_episodes.parquet"
X20_FROZEN_EPISODES_SHA256: str = "0c8cc0ca4b0e0f5f11117d623f4a6edb9d977ab0c2bddf97ec8f7e9306d5ddb4"
X20_FROZEN_EPISODES_ROWS: int = 1088

# Exact EV03 FILL_BRIDGE_G0 D10 cost table (exact Decimal, 1.2x fee buffer, 平今/平昨)
FEE_BUFFER_MULT: Decimal = Decimal("1.2")
PROVISIONAL_3RD_FEE_SYMBOLS = frozenset({"CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p"})

_CANONICAL_D10_RAW: Tuple[Dict[str, str], ...] = (
    {"code": "CZCE.OI", "mult": "10", "tick": "1.0", "fi": "4.0", "fo": "4.0", "fee_src": "OFF"},
    {"code": "CZCE.SA", "mult": "20", "tick": "1.0", "fi": "3.872", "fo": "3.872", "fee_src": "3RD"},
    {"code": "DCE.jm", "mult": "60", "tick": "0.5", "fi": "16.718", "fo": "16.718", "fee_src": "3RD"},
    {"code": "DCE.lh", "mult": "16", "tick": "5.0", "fi": "49.536", "fo": "33.024", "fee_src": "3RD"},
    {"code": "DCE.p", "mult": "10", "tick": "2.0", "fi": "5.0", "fo": "5.0", "fee_src": "3RD"},
    {"code": "INE.sc", "mult": "1000", "tick": "0.1", "fi": "20.0", "fo": "40.0", "fee_src": "OFF"},
    {"code": "SHFE.ni", "mult": "1", "tick": "10.0", "fi": "6.0", "fo": "6.0", "fee_src": "OFF"},
    {"code": "SHFE.ru", "mult": "10", "tick": "5.0", "fi": "3.0", "fo": "6.0", "fee_src": "OFF"},
    {"code": "SHFE.sn", "mult": "1", "tick": "10.0", "fi": "6.0", "fo": "6.0", "fee_src": "OFF"},
    {"code": "SHFE.sp", "mult": "10", "tick": "2.0", "fi": "0.938", "fo": "1.877", "fee_src": "OFF"},
)


@dataclass(frozen=True)
class D10CostSpec:
    code: str
    multiplier: Decimal
    tick: Decimal
    fee_intraday_rt: Decimal
    fee_overnight_rt: Decimal
    fee_open: Decimal
    fee_close_today: Decimal
    fee_close_overnight: Decimal
    fee_src: str

    def roundtrip_fee_cny(self, lots: int, is_close_today: bool) -> Decimal:
        close_f = self.fee_close_today if is_close_today else self.fee_close_overnight
        return (self.fee_open + close_f) * FEE_BUFFER_MULT * Decimal(lots)

    def slippage_cny(self, lots: int, slip_ticks: int) -> Decimal:
        return Decimal(slip_ticks) * self.tick * self.multiplier * Decimal(lots)

    def trade_net_pnl_cny(
        self,
        side: int,
        entry_px: Decimal,
        exit_px: Decimal,
        lots: int,
        is_close_today: bool,
        slip_ticks: int,
    ) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
        gross = Decimal(side) * (exit_px - entry_px) * self.multiplier * Decimal(lots)
        fee = self.roundtrip_fee_cny(lots, is_close_today)
        slip = self.slippage_cny(lots, slip_ticks)
        return gross, fee, slip, gross - fee - slip


def get_d10_cost_specs() -> Dict[str, D10CostSpec]:
    out: Dict[str, D10CostSpec] = {}
    for r in _CANONICAL_D10_RAW:
        fi = Decimal(r["fi"])
        fo = Decimal(r["fo"])
        if fi == fo:
            f_open = fi / Decimal("2")
            f_ct = fi - f_open
            f_co = fo - f_open
        elif fi < fo:
            f_open = fi
            f_ct = Decimal("0")
            f_co = fo - fi
        else:
            f_open = fo / Decimal("2")
            f_co = fo - f_open
            f_ct = fi - f_open
        out[r["code"]] = D10CostSpec(
            code=r["code"],
            multiplier=Decimal(r["mult"]),
            tick=Decimal(r["tick"]),
            fee_intraday_rt=fi,
            fee_overnight_rt=fo,
            fee_open=f_open,
            fee_close_today=f_ct,
            fee_close_overnight=f_co,
            fee_src=r["fee_src"],
        )
    return out


def quantize_price_to_tick(price_float: float, tick: Decimal) -> Decimal:
    d_raw = Decimal(str(round(float(price_float), 10)))
    ticks = (d_raw / tick).to_integral_value()
    return ticks * tick


def assign_settlement_day_ids(open_ts_seq: Sequence[int]) -> List[int]:
    """Byte-identical D-75 settlement-day counter from EV03 `costs.py`."""
    n = len(open_ts_seq)
    if n == 0:
        return []
    ids = [0] * n
    cur_id = 0
    for i in range(1, n):
        prev_ts = int(open_ts_seq[i - 1])
        curr_ts = int(open_ts_seq[i])
        if curr_ts - prev_ts >= 12 * 86400:
            cur_id += 1
        else:
            prev_day_start = (prev_ts // 86400) * 86400
            prev_min = (prev_ts - prev_day_start) / 60.0
            prev_in_day = 9.0 * 60.0 <= prev_min < (15.0 * 60.0 + 15.0)
            if prev_in_day and curr_ts >= prev_day_start + (15 * 60 + 15) * 60:
                cur_id += 1
        ids[i] = cur_id
    return ids


def detect_limit_lock_dir_stdlib(
    open_ts: Sequence[int],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    tick: float,
) -> List[int]:
    """Byte-identical limit-lock detector from EV03 `engine.py`."""
    n = len(closes)
    lock_dir = [0] * n
    if n == 0:
        return lock_dir
    sday = assign_settlement_day_ids(open_ts)
    tol = max(1e-12, 0.25 * float(tick))
    session_ref = float(closes[0])
    for i in range(1, n):
        new_day = sday[i] != sday[i - 1]
        if new_day:
            session_ref = float(closes[i - 1])
        hi, lo, ci, prev_c = float(highs[i]), float(lows[i]), float(closes[i]), float(closes[i - 1])
        if (hi - lo) > tol or ci <= 0.0 or session_ref <= 0.0 or prev_c <= 0.0:
            continue
        signed_sess = math.log(ci / session_ref)
        signed_gap = math.log(ci / prev_c)
        if abs(signed_sess) >= 0.035:
            lock_dir[i] = 1 if signed_sess > 0.0 else -1
        elif abs(signed_gap) >= 0.030:
            lock_dir[i] = 1 if signed_gap > 0.0 else -1
        elif (not new_day) and lock_dir[i - 1] != 0 and abs(ci - prev_c) <= tol:
            lock_dir[i] = lock_dir[i - 1]
    return lock_dir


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


def stable_u01_from_key(seed: int, key: str) -> float:
    """Deterministic uniform [0, 1) hash from (seed, episode_key) for random-age exit comparator."""
    digest = hashlib.sha256(("%d|%s" % (int(seed), str(key))).encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big")
    return float(val) / float(1 << 64)


def wilson_ci_95(k: int, n: int, z: float = WILSON_Z_95) -> Dict[str, Any]:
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
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "FAIL" if (ci["low"] is not None and ci["low"] > 0.075) else (
            "PASS" if (ci["high"] is not None and ci["high"] <= 0.075) else "HOLD"
        )
    else:
        verdict = "PASS" if k <= 126 else ("HOLD" if k <= 173 else "FAIL")
    ci["verdict"] = verdict
    ci["gate_kind"] = "FALSE_POSITIVE_MAX_126_PASS_127_173_HOLD_GE174_FAIL"
    return ci


def evaluate_power_gate_2000(k: int, n: int = P1_N_ROUNDS) -> Dict[str, Any]:
    ci = wilson_ci_95(k, n)
    if n != P1_N_ROUNDS:
        verdict = "PASS" if (ci["low"] is not None and ci["low"] >= 0.80) else (
            "FAIL" if (ci["high"] is not None and ci["high"] < 0.80) else "HOLD"
        )
    else:
        verdict = "PASS" if k >= 1636 else ("HOLD" if k >= 1565 else "FAIL")
    ci["verdict"] = verdict
    ci["gate_kind"] = "POWER_MIN_1636_PASS_1565_1635_HOLD_LE1564_FAIL"
    return ci


def holm_stepdown(p_map: Dict[str, float], alpha: float = ALPHA_FAMILY) -> Dict[str, Any]:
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


# Pure Python EV10 4x8 reference & mirror-symmetry helper
def segment_triples_pure(
    H: Sequence[float],
    L: Sequence[float],
    C: Sequence[float],
    t: int,
    side: int,
    A: float,
    n_seg: int = EV10_N_SEG,
    seg_len: int = EV10_SEG_LEN,
) -> Tuple[List[float], int]:
    W = n_seg * seg_len
    if t - W < 0 or not (math.isfinite(A) and A > 0.0):
        return [0.0] * (3 * n_seg), 1
    s = float(side)
    out: List[float] = []
    for k in range(n_seg):
        a = t - W + k * seg_len
        b = a + seg_len
        d = s * (float(C[b]) - float(C[a])) / A
        hi = max(float(H[j]) for j in range(a + 1, b + 1))
        lo = min(float(L[j]) for j in range(a + 1, b + 1))
        p = sum(abs(float(C[j]) - float(C[j - 1])) for j in range(a + 1, b + 1)) / A
        out.extend([d, (hi - lo) / A, p])
    return out, 0


def mirror_ohlc(
    O: Sequence[float], H: Sequence[float], L: Sequence[float], C: Sequence[float], c_ref: float
) -> Tuple[List[float], List[float], List[float], List[float]]:
    return (
        [2.0 * c_ref - float(x) for x in O],
        [2.0 * c_ref - float(x) for x in L],
        [2.0 * c_ref - float(x) for x in H],
        [2.0 * c_ref - float(x) for x in C],
    )


def select_top5_e1_ids(episode_ids: Sequence[str], e1_net_r: Sequence[float]) -> Tuple[List[int], float]:
    """D1.2 §6 L392: Lock E1 Top 5% episodes by descending E1 net R with stable event-key tie-break,
    WITHOUT dropping losers first."""
    n = len(episode_ids)
    if n == 0:
        return [], 0.0
    n_top = max(1, int(math.ceil(0.05 * float(n))))
    order = sorted(range(n), key=lambda i: (-float(e1_net_r[i]), str(episode_ids[i])))
    top_idx = order[:n_top]
    return top_idx, sum(float(e1_net_r[i]) for i in top_idx)


def replay_episode_first_alarm(
    actionable_ts: Sequence[int],
    pred_y_hold: Sequence[float],
    exit_r_at_t: Sequence[float],
    e1_r: float,
    kappa: float,
) -> Dict[str, Any]:
    """D1.2 §6 L391-392: Sequential first-alarm replay on a single episode.
    First actionable close where `pred_y_hold < -kappa` triggers exit (strict `<`, tie -> hold).
    Absorbed on first fill; NEVER sums paper gains across later bars!
    Episodes with 0 actionable bars (e.g., T09 immediate passive stop-out) retain exact E1 outcome.
    """
    for idx, t in enumerate(actionable_ts):
        if float(pred_y_hold[idx]) < -float(kappa):
            return {
                "triggered": True,
                "first_alarm_bar": int(t),
                "realized_r": float(exit_r_at_t[idx]),
                "delta_vs_e1": float(exit_r_at_t[idx]) - float(e1_r),
            }
    return {
        "triggered": False,
        "first_alarm_bar": None,
        "realized_r": float(e1_r),
        "delta_vs_e1": 0.0,
    }
