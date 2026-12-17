"""Pure Python >= 3.9 standard-library core contracts, pre-FS domain guards,
causal prefix indicator & fallback logic, closed-parent 240m as-of resolver,
isolated index-only maturity upper-bound calculator (ZERO future prices),
mutually exclusive first-reject conservation verifier, parametric S-domain MDE
calculator, and static causal cost envelope calculator for LC5-EVO-D1.2 / 01b / EV01.

ZERO third-party imports so cloud Gemini can replay every check, synthetic fixture,
edge reconciliation, MDE curve, cost envelope, and tamper test offline.
"""

from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

D_CUTOFF_SHANGHAI_SEC: int = 1704067200  # 2024-01-01 00:00:00 project Shanghai wall-clock
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS: int = D_CUTOFF_UTC_SEC * 1_000_000_000  # 1704038400000000000
P_TRAIN_END_SHANGHAI_SEC: int = 1577836800  # 2020-01-01 00:00:00 project Shanghai wall-clock

DOMESTIC_ALLOWED_10: Tuple[str, ...] = (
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
DOMESTIC_ALLOWED_10_SET = frozenset(DOMESTIC_ALLOWED_10)
AUTHORIZED_01B_SYMBOL: str = "CZCE.OI"
OTHER_9_D10_SYMBOLS = frozenset(s for s in DOMESTIC_ALLOWED_10 if s != AUTHORIZED_01B_SYMBOL)
TRANSFER_SYMBOLS_5 = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
GOLD_SILVER_2 = frozenset({"SHFE.au", "SHFE.ag"})

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    "..",
    "strategy-research-v2",
    "curated/mt4",
    "/mt4/",
    "local_cache",
    "d_only_cache",
    "w2a_sealed",
    "w2b_v2",
    "strict_outcomes",
    "evo_ev00_sandbox_v1",
    "evo_ev00_sandbox_v2",
    "dual_route_sandbox_v1",
    "e02_atr60_denom_v1",
    "e03_world_first_passage_v1",
    "live_monitor",
    "quant_lib",
    "test_core_v1",
    "data_adapter",
    "evolution_ledger",
    "run_registry",
    "/2024/",
    "/2025/",
    "/2026/",
    "__2024",
    "__2025",
    "__2026",
    "oot_",
    "vault_",
)

FORBIDDEN_Y_AND_OUTCOME_FIELDS = frozenset(
    {
        "y_primary",
        "outcome_end_ts",
        "e1_exit_ts",
        "net_advance_h8",
        "net_advance_h16",
        "net_advance_h32",
        "net_advance_h48",
        "net_advance_atr_h8",
        "net_advance_atr_h16",
        "net_advance_atr_h32",
        "net_advance_atr_h48",
        "forensic_class_strict",
        "forensic_class_strict_le23",
        "fp_strict_world_close",
        "fp_strict_r2_1t",
        "fp_strict_r2_2t",
        "d8",
        "d32",
        "r_h32",
        "terminal_r",
        "touch_order",
        "first_s",
        "first_d",
        "peak_giveback",
        "real_reversal_rate",
        "four_state_rates",
        "position_pnl",
        "lots_split_count",
    }
)

FORBIDDEN_IMPORT_PREFIXES: Tuple[str, ...] = (
    "e08_backtest",
    "quant_lib",
    "data_adapter",
    "test_core_v1",
    "live_monitor",
    "research_ui",
)

SEGMENT_FIRST_REJECT_ORDER: Tuple[str, ...] = (
    "REJ_01_POST_CUTOFF_OR_BAD_CLOCK",
    "REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW",
    "REJ_03_POST_MAIN_ROLLED_OUT_WINDOW",
    "REJ_04_NONFINITE_OR_NONPOS_OHLC",
    "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60",
    "REJ_06_NONPOSITIVE_ATR60",
)

ACTIVE_FIRST_REJECT_ORDER: Tuple[str, ...] = (
    "REJ_04_NONFINITE_OR_NONPOS_OHLC",
    "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60",
    "REJ_06_NONPOSITIVE_ATR60",
)


class EV01Reject(ValueError):
    """Structured contract rejection raised immediately on any boundary or invariant breach."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def canonicalize_symbol(raw: str) -> str:
    s = str(raw or "").strip()
    for pref in ("tianqin:", "KQ.i@", "KQ.m@"):
        if s.startswith(pref):
            s = s[len(pref) :]
    if "__" in s:
        s = s.split("__", 1)[0]
    if "." not in s and "_" in s:
        ex, pr = s.split("_", 1)
        s = f"{ex}.{pr}"
    if "." in s:
        ex, pr = s.split(".", 1)
        pr_clean = pr.rstrip("0123456789")
        if pr_clean:
            ex_u = ex.upper()
            pr_norm = pr_clean.upper() if ex_u in ("CZCE", "CFFEX") else pr_clean.lower()
            return f"{ex_u}.{pr_norm}"
    up = s.upper()
    if up == "RB":
        return "SHFE.rb"
    if up == "OI":
        return "CZCE.OI"
    return s


def guard_01b_symbol(raw_symbol: str) -> str:
    """Enforce D10 whitelist AND 01b single-symbol scope (CZCE.OI ONLY) before any I/O."""
    canon = canonicalize_symbol(raw_symbol)
    if canon in TRANSFER_SYMBOLS_5:
        raise EV01Reject("FORBIDDEN_TRANSFER_T5_SYMBOL", f"{raw_symbol} -> {canon}")
    if canon in GOLD_SILVER_2:
        raise EV01Reject("FORBIDDEN_GOLD_SILVER_SYMBOL", f"{raw_symbol} -> {canon}")
    if canon not in DOMESTIC_ALLOWED_10_SET:
        raise EV01Reject("SYMBOL_NOT_IN_D_WHITELIST_10", f"{raw_symbol} -> {canon}")
    if canon != AUTHORIZED_01B_SYMBOL:
        raise EV01Reject("OUT_OF_01B_SINGLE_SYMBOL_SCOPE", f"{canon} reserved for 01c; 01b allows CZCE.OI only")
    return canon


def guard_01b_market_path(rel_path: str, symbol: str = AUTHORIZED_01B_SYMBOL) -> str:
    """Pre-FS path guard: blocks all locked domains, symlinks, post-2023 dirs, and non-CZCE.OI paths."""
    guard_01b_symbol(symbol)
    norm = str(rel_path or "").strip().replace("\\", "/")
    low = norm.lower()
    if not norm or norm.startswith("/"):
        raise EV01Reject("ABSOLUTE_OR_EMPTY_PATH_FORBIDDEN", norm)
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in low:
            raise EV01Reject("LOCKED_DOMAIN_PATH", f"token={tok} in {norm}")
    allowed_prefixes = (
        "market-data/tq-pro-archive/manifests/cont_quotes/CZCE_OI.json",
        "market-data/tq-pro-archive/raw_tq/futures_contracts/CZCE_OI/",
        "market-data/tq-pro-archive/session_bars/futures_index/CZCE_OI/",
        "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
    )
    if not any(norm == ap or norm.startswith(ap) for ap in allowed_prefixes):
        raise EV01Reject("PATH_NOT_IN_01B_CZCE_OI_WHITELIST", norm)
    return norm


def guard_cutoff_shanghai(ts_shanghai: int, field_name: str = "close_ts") -> int:
    val = int(ts_shanghai)
    if val >= D_CUTOFF_SHANGHAI_SEC:
        raise EV01Reject("POST_2023_CUTOFF_BREACH", f"{field_name}={val} >= {D_CUTOFF_SHANGHAI_SEC}")
    return val


def guard_zero_y_columns(columns: Iterable[str]) -> List[str]:
    cols = [str(c) for c in columns]
    for c in cols:
        if c.strip().lower() in FORBIDDEN_Y_AND_OUTCOME_FIELDS:
            raise EV01Reject("FORBIDDEN_Y_OR_OUTCOME_FIELD", c)
    return cols


def assert_zero_forbidden_modules(loaded_modules: Dict[str, Any]) -> Dict[str, Any]:
    hits: List[str] = []
    for mname in sorted(loaded_modules.keys()):
        low = str(mname).lower()
        for pref in FORBIDDEN_IMPORT_PREFIXES:
            if low == pref or low.startswith(pref + "."):
                hits.append(mname)
    if hits:
        raise EV01Reject("FORBIDDEN_MODULE_IMPORTED", ",".join(hits))
    return {"checked_module_count": len(loaded_modules), "forbidden_hits": hits, "passed": True}


def audit_python_sources_ast(py_paths: Sequence[Path]) -> Dict[str, Any]:
    audited: List[str] = []
    forbidden_imports: List[Dict[str, str]] = []
    for p in sorted(py_paths):
        tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        audited.append(p.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for pref in FORBIDDEN_IMPORT_PREFIXES:
                        if alias.name == pref or alias.name.startswith(pref + "."):
                            forbidden_imports.append({"file": p.name, "import": alias.name})
            elif isinstance(node, ast.ImportFrom) and node.module:
                for pref in FORBIDDEN_IMPORT_PREFIXES:
                    if node.module == pref or node.module.startswith(pref + "."):
                        forbidden_imports.append({"file": p.name, "import": node.module})
    if forbidden_imports:
        raise EV01Reject("AST_FORBIDDEN_IMPORT", json.dumps(forbidden_imports))
    return {"audited_files": audited, "forbidden_imports": forbidden_imports, "passed": True}


def ts_to_shanghai_year(ts_shanghai: int) -> int:
    return dt.datetime.fromtimestamp(int(ts_shanghai), tz=dt.timezone.utc).year


def ts_to_fold_name(ts_shanghai: int) -> str:
    yr = ts_to_shanghai_year(ts_shanghai)
    if 2016 <= yr <= 2019:
        return "train_2016_2019"
    if 2020 <= yr <= 2023:
        return f"val_{yr}"
    raise EV01Reject("OUT_OF_D_FOLD_YEAR", str(yr))


def guard_no_cross_contract_splice(contract_ids: Sequence[str]) -> str:
    uniq = set(str(c) for c in contract_ids)
    if len(uniq) > 1:
        raise EV01Reject("CROSS_CONTRACT_SPLICE", f"multiple contracts in single series: {sorted(uniq)}")
    return next(iter(uniq), "")


def compute_causal_indicators_pure(
    open_p: Sequence[float],
    high_p: Sequence[float],
    low_p: Sequence[float],
    close_p: Sequence[float],
    contract_ids: Optional[Sequence[str]] = None,
) -> Dict[str, List[Optional[float]]]:
    """Pure Python causal TR, ATR14, ATR60, dATR60, ATR240, dATR240, MA300, dMA300, MA600, dMA600.
    Strictly returns None (NEVER 0.0!) when own-contract history is insufficient or non-finite.
    """
    if contract_ids is not None:
        guard_no_cross_contract_splice(contract_ids)
    n = len(close_p)
    if not (len(open_p) == n and len(high_p) == n and len(low_p) == n):
        raise EV01Reject("ARRAY_LENGTH_MISMATCH", f"n={n}")

    ohlc_ok: List[bool] = []
    for i in range(n):
        o, h, l, c = float(open_p[i]), float(high_p[i]), float(low_p[i]), float(close_p[i])
        ok = (
            math.isfinite(o)
            and math.isfinite(h)
            and math.isfinite(l)
            and math.isfinite(c)
            and o > 0.0
            and h > 0.0
            and l > 0.0
            and c > 0.0
            and h >= l
        )
        ohlc_ok.append(ok)

    tr: List[Optional[float]] = [None] * n
    for i in range(1, n):
        if ohlc_ok[i] and ohlc_ok[i - 1]:
            h, l, pc = float(high_p[i]), float(low_p[i]), float(close_p[i - 1])
            tr[i] = max(h - l, abs(h - pc), abs(l - pc))

    def rolling_atr(period: int) -> List[Optional[float]]:
        out: List[Optional[float]] = [None] * n
        if n <= period:
            return out
        bad = 0
        s = 0.0
        for j in range(1, n):
            v = tr[j]
            if v is None or not math.isfinite(v):
                bad += 1
            else:
                s += v
            if j > period:
                old = tr[j - period]
                if old is None or not math.isfinite(old):
                    bad -= 1
                else:
                    s -= old
            if j >= period and bad == 0:
                val = s / float(period)
                if math.isfinite(val) and val > 0.0:
                    out[j] = val
        return out

    def rolling_sma(period: int) -> List[Optional[float]]:
        out: List[Optional[float]] = [None] * n
        if n < period:
            return out
        bad = 0
        s = 0.0
        for j in range(n):
            c = float(close_p[j])
            if not ohlc_ok[j]:
                bad += 1
            else:
                s += c
            if j >= period:
                old_ok = ohlc_ok[j - period]
                if not old_ok:
                    bad -= 1
                else:
                    s -= float(close_p[j - period])
            if j >= period - 1 and bad == 0:
                out[j] = s / float(period)
        return out

    def diff_1(arr: Sequence[Optional[float]]) -> List[Optional[float]]:
        out: List[Optional[float]] = [None] * n
        for j in range(1, n):
            a, b = arr[j], arr[j - 1]
            if a is not None and b is not None:
                out[j] = a - b
        return out

    atr14 = rolling_atr(14)
    atr60 = rolling_atr(60)
    atr240 = rolling_atr(240)
    ma300 = rolling_sma(300)
    ma600 = rolling_sma(600)
    return {
        "ohlc_ok": [1.0 if x else None for x in ohlc_ok],
        "TR": tr,
        "ATR14": atr14,
        "ATR60": atr60,
        "dATR60": diff_1(atr60),
        "ATR240": atr240,
        "dATR240": diff_1(atr240),
        "MA300": ma300,
        "dMA300": diff_1(ma300),
        "MA600": ma600,
        "dMA600": diff_1(ma600),
    }


def build_v1_vol_features_with_fallback(
    atr14: Optional[float],
    atr60: Optional[float],
    atr240: Optional[float],
    *,
    forbid_fake_zero: bool = True,
) -> Dict[str, Any]:
    """D1.2 §3.1 L151 V1 volatility ratios & explicit fallback masks without dropping U endpoints or faking 0.0."""
    def _valid_pos(x: Optional[float]) -> bool:
        return x is not None and math.isfinite(float(x)) and float(x) > 0.0

    if not _valid_pos(atr60):
        return {
            "eligible_in_u_pool": False,
            "mask_atr60": False,
            "mask_atr240": False,
            "log_atr14_over_atr60": None,
            "log_atr60_over_atr240": None,
            "fallback_mode": "REJECTED_MISSING_ATR60",
        }
    a60 = float(atr60)  # type: ignore[arg-type]
    has_14 = _valid_pos(atr14)
    has_240 = _valid_pos(atr240)
    q_short = math.log(float(atr14) / a60) if has_14 else None  # type: ignore[arg-type]
    q_long = math.log(a60 / float(atr240)) if has_240 else None  # type: ignore[arg-type]
    if has_14 and has_240:
        fb = "V1_FULL_DUAL_SCALE"
    elif has_14 and not has_240:
        fb = "V0_SHORT_WINDOW_FALLBACK"
    else:
        fb = "FREQ_PRIOR_FALLBACK"

    res = {
        "eligible_in_u_pool": True,
        "mask_atr60": True,
        "mask_atr14": has_14,
        "mask_atr240": has_240,
        "log_atr14_over_atr60": q_short,
        "log_atr60_over_atr240": q_long,
        "fallback_mode": fb,
    }
    if forbid_fake_zero:
        audit_no_fake_zero_on_missing(res)
    return res


def audit_no_fake_zero_on_missing(v1_record: Dict[str, Any]) -> None:
    if not v1_record.get("mask_atr240", False) and v1_record.get("log_atr60_over_atr240") is not None:
        raise EV01Reject("FAKE_ZERO_ON_MISSING_ATR240", str(v1_record))
    if not v1_record.get("mask_atr14", True) and v1_record.get("log_atr14_over_atr60") is not None:
        raise EV01Reject("FAKE_ZERO_ON_MISSING_ATR14", str(v1_record))
    if v1_record.get("mask_atr60", False) and not v1_record.get("eligible_in_u_pool", False):
        raise EV01Reject("SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL", str(v1_record))


def resolve_asof_parent_240m(
    child_close_ts: int,
    child_contract_id: str,
    parent_open_ts: Sequence[int],
    parent_close_ts: Sequence[int],
    parent_contract_ids: Optional[Sequence[str]] = None,
    *,
    allow_unclosed_lookahead: bool = False,
) -> Dict[str, Any]:
    """Causal same-contract closed 240m parent resolver: strictly requires parent_close_ts <= child_close_ts."""
    t = guard_cutoff_shanghai(child_close_ts, "child_close_ts")
    if parent_contract_ids is not None:
        for pc in parent_contract_ids:
            if str(pc) != str(child_contract_id):
                raise EV01Reject("CROSS_CONTRACT_PARENT_FORBIDDEN", f"{pc} != {child_contract_id}")

    n_p = len(parent_close_ts)
    if len(parent_open_ts) != n_p:
        raise EV01Reject("PARENT_ARRAY_MISMATCH", f"{len(parent_open_ts)} != {n_p}")

    if allow_unclosed_lookahead:
        raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", "allow_unclosed_lookahead=True forbidden")

    # Binary search rightmost parent_close_ts <= t
    lo, hi = 0, n_p - 1
    best = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if int(parent_close_ts[mid]) <= t:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1

    # Check if next parent bar (best + 1) is currently open & unclosed at time t
    in_flight_idx: Optional[int] = None
    in_flight_close_ts: Optional[int] = None
    cand_next = best + 1
    if 0 <= cand_next < n_p:
        if int(parent_open_ts[cand_next]) < t < int(parent_close_ts[cand_next]):
            in_flight_idx = cand_next
            in_flight_close_ts = int(parent_close_ts[cand_next])

    if best < 0:
        return {
            "has_closed_parent_240m": False,
            "parent_idx": None,
            "parent_open_ts": None,
            "parent_close_ts": None,
            "clock_delay_sec": None,
            "unclosed_current_240m_intercepted": in_flight_idx is not None,
            "intercepted_unclosed_parent_idx": in_flight_idx,
            "intercepted_unclosed_parent_close_ts": in_flight_close_ts,
            "fallback_reason": "NO_CLOSED_SAME_CONTRACT_240M_YET",
        }

    p_c = int(parent_close_ts[best])
    if p_c > t:
        raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", f"parent_close_ts={p_c} > t={t}")
    return {
        "has_closed_parent_240m": True,
        "parent_idx": best,
        "parent_open_ts": int(parent_open_ts[best]),
        "parent_close_ts": p_c,
        "clock_delay_sec": int(t - p_c),
        "unclosed_current_240m_intercepted": in_flight_idx is not None,
        "intercepted_unclosed_parent_idx": in_flight_idx,
        "intercepted_unclosed_parent_close_ts": in_flight_close_ts,
        "fallback_reason": "OK_CLOSED_PARENT",
    }


def compute_isolated_maturity_upper_bounds(
    bar_idx_strict: int,
    max_dom_eval_idx: int,
    segment_close_ts_only: Sequence[int],
    *,
    future_prices_forbidden_guard: Any = None,
    purge_buffer_bars: int = 4,
) -> Dict[str, Any]:
    """Compute H8 / H32 / H32+4 maturity upper bounds ONLY from isolated integer bar indices & timestamps.
    Strictly rejects if any price array is passed.
    """
    if future_prices_forbidden_guard is not None:
        raise EV01Reject("FUTURE_PRICE_PASSED_TO_MATURITY_INDEX", "OHLC prices forbidden in isolated maturity upper bound")
    n_seg = len(segment_close_ts_only)
    i = int(bar_idx_strict)
    if i < 0 or i >= n_seg:
        raise EV01Reject("BAR_IDX_OUT_OF_RANGE", f"i={i}, n_seg={n_seg}")
    t_close = guard_cutoff_shanghai(int(segment_close_ts_only[i]), "bar_close_ts")
    fold_yr = ts_to_shanghai_year(t_close)

    rem_same_contract = (n_seg - 1) - i
    rem_dom_window = max(0, int(max_dom_eval_idx) - i)

    h8_same = bool(i + 8 < n_seg and int(segment_close_ts_only[i + 8]) < D_CUTOFF_SHANGHAI_SEC)
    h32_same = bool(i + 32 < n_seg and int(segment_close_ts_only[i + 32]) < D_CUTOFF_SHANGHAI_SEC)
    h8_dom = bool(i <= int(max_dom_eval_idx) and (int(max_dom_eval_idx) - i) >= 8)
    h32_dom = bool(i <= int(max_dom_eval_idx) and (int(max_dom_eval_idx) - i) >= 32)

    need_purged = 32 + int(purge_buffer_bars)
    h32_purged = False
    if i + need_purged < n_seg:
        end_ts_purged = int(segment_close_ts_only[i + need_purged])
        if end_ts_purged < D_CUTOFF_SHANGHAI_SEC:
            if fold_yr <= 2019:
                h32_purged = end_ts_purged < P_TRAIN_END_SHANGHAI_SEC
            else:
                h32_purged = ts_to_shanghai_year(end_ts_purged) == fold_yr

    return {
        "rem_bars_same_contract_lt2024": int(rem_same_contract),
        "rem_bars_within_dom_window": int(rem_dom_window),
        "h8_same_contract_lt2024_upper_bound": h8_same,
        "h32_same_contract_lt2024_upper_bound": h32_same,
        "h8_within_dom_window_upper_bound": h8_dom,
        "h32_within_dom_window_upper_bound": h32_dom,
        "h32_fold_purged_plus4_upper_bound": h32_purged,
    }


def classify_segment_bar_first_reject(
    *,
    open_ts: int,
    close_ts: int,
    prev_close_ts: Optional[int],
    dom_start_ts: int,
    dom_end_excl: int,
    bar_idx_strict: int,
    ohlc_valid: bool,
    atr60_val: Optional[float],
) -> str:
    """Deterministic mutually exclusive first-reject classifier following PROTOCOL.json fixed priority."""
    if int(close_ts) >= D_CUTOFF_SHANGHAI_SEC or int(close_ts) <= int(open_ts):
        return "REJ_01_POST_CUTOFF_OR_BAD_CLOCK"
    if prev_close_ts is not None and int(open_ts) < int(prev_close_ts):
        return "REJ_01_POST_CUTOFF_OR_BAD_CLOCK"
    if int(open_ts) < int(dom_start_ts):
        return "REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW"
    if int(open_ts) >= int(dom_end_excl):
        return "REJ_03_POST_MAIN_ROLLED_OUT_WINDOW"
    if not ohlc_valid:
        return "REJ_04_NONFINITE_OR_NONPOS_OHLC"
    if int(bar_idx_strict) < 60:
        return "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60"
    if atr60_val is None or (not math.isfinite(float(atr60_val))) or float(atr60_val) <= 0.0:
        return "REJ_06_NONPOSITIVE_ATR60"
    return "ELIGIBLE_U60_BASE"


def verify_conservation_bucket(bucket: Dict[str, Any], label: str) -> None:
    """Verify exact integer conservation on both segment-bar and active-timeline/bidirectional-endpoint levels."""
    seg_src = int(bucket["segment_source_bars"])
    elig = int(bucket["eligible_bars"])
    seg_rejs = bucket["segment_first_rejects"]
    for k in SEGMENT_FIRST_REJECT_ORDER:
        if k not in seg_rejs:
            raise EV01Reject("MISSING_REJECT_KEY", f"{label}:{k}")
        if int(seg_rejs[k]) < 0:
            raise EV01Reject("NEGATIVE_REJECT_COUNT", f"{label}:{k}={seg_rejs[k]}")
    if elig < 0 or seg_src < 0:
        raise EV01Reject("NEGATIVE_SOURCE_OR_ELIGIBLE", label)

    seg_sum = elig + sum(int(seg_rejs[k]) for k in SEGMENT_FIRST_REJECT_ORDER)
    if seg_src != seg_sum:
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{label}: segment_source_bars={seg_src} != {seg_sum}")

    act_src = int(bucket["active_main_source_bars"])
    act_rejs = bucket["active_first_rejects"]
    for k in ACTIVE_FIRST_REJECT_ORDER:
        if k not in act_rejs or int(act_rejs[k]) != int(seg_rejs[k]):
            raise EV01Reject("ACTIVE_REJECT_MISMATCH", f"{label}:{k}")
    act_sum = elig + sum(int(act_rejs[k]) for k in ACTIVE_FIRST_REJECT_ORDER)
    if act_src != act_sum:
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{label}: active_main_source_bars={act_src} != {act_sum}")

    # Also verify segment_source_bars == active_main_source_bars + REJ_01 + REJ_02 + REJ_03
    non_act = int(seg_rejs["REJ_01_POST_CUTOFF_OR_BAD_CLOCK"]) + int(seg_rejs["REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW"]) + int(seg_rejs["REJ_03_POST_MAIN_ROLLED_OUT_WINDOW"])
    if seg_src != act_src + non_act:
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{label}: seg_src != act_src + non_act")

    # Bidirectional endpoints (2x) conservation
    ep_src = int(bucket["active_bidirectional_candidate_endpoints"])
    ep_elig = int(bucket["eligible_bidirectional_endpoints"])
    ep_rejs = int(bucket["rejected_bidirectional_endpoints"])
    if ep_src != 2 * act_src or ep_elig != 2 * elig or ep_src != ep_elig + ep_rejs:
        raise EV01Reject("ENDPOINT_2X_CONSERVATION_BROKEN", f"{label}: {ep_src} != {ep_elig} + {ep_rejs}")


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def inv_norm_cdf(p: float) -> float:
    """High-precision (< 1e-15) inverse standard normal CDF via Acklam initialization + Halley/Newton."""
    if not (0.0 < p < 1.0):
        raise EV01Reject("INVALID_PROBABILITY", str(p))
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00)
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    # 3 Newton polish iterations to machine precision
    inv_sqrt2pi = 1.0 / math.sqrt(2.0 * math.pi)
    for _ in range(3):
        err = norm_cdf(x) - p
        pdf = inv_sqrt2pi * math.exp(-0.5 * x * x)
        x -= err / pdf
    return x


def compute_parametric_mde_grid(
    *,
    n_eligible_bars_total: int,
    n_blocks_32_total: int,
    n_blocks_32_by_fold: Dict[str, int],
    n_eligible_bars_by_fold: Dict[str, int],
    alpha_family: float = 0.05,
    power_target: float = 0.80,
    m_slots_grid: Sequence[int] = (1, 6, 12),
    pi_grid: Sequence[float] = (0.10, 0.25, 0.40),
    icc_grid: Sequence[float] = (0.00, 0.20, 0.40),
    sigma_atr60_grid: Sequence[float] = (0.80, 1.00, 1.25),
) -> Dict[str, Any]:
    """D1.2 §4 EV01 L225 parametric MDE calculator using ONLY blind counts + assumed S scenarios (ZERO real Y)."""
    if n_eligible_bars_total <= 0 or n_blocks_32_total <= 0:
        raise EV01Reject("NONPOSITIVE_BLIND_CAPACITY", f"bars={n_eligible_bars_total}, blocks={n_blocks_32_total}")

    z_power = inv_norm_cdf(power_target)
    b_avg = float(n_eligible_bars_total) / float(n_blocks_32_total)

    val_folds = [k for k in sorted(n_blocks_32_by_fold) if k.startswith("val_")]
    n_blocks_val_4yr = sum(int(n_blocks_32_by_fold[k]) for k in val_folds)
    n_bars_val_4yr = sum(int(n_eligible_bars_by_fold[k]) for k in val_folds)
    min_val_fold_blocks = min((int(n_blocks_32_by_fold[k]) for k in val_folds), default=0)
    min_val_fold_bars = min((int(n_eligible_bars_by_fold[k]) for k in val_folds), default=0)

    continuous_g3_curves: List[Dict[str, Any]] = []
    binary_and_auc_curves: List[Dict[str, Any]] = []

    for m in m_slots_grid:
        z_alpha = inv_norm_cdf(1.0 - float(alpha_family) / float(m))
        z_sum = z_alpha + z_power

        # 1) Block-conservative (1 independent unit per 32-bar block on 4-year outer validation folds)
        for sig in sigma_atr60_grid:
            se_blk_val = float(sig) / math.sqrt(max(n_blocks_val_4yr, 1))
            mde_reject_zero_blk = z_sum * se_blk_val
            # To also achieve point estimate >= delta_G3 (0.050) AND 95% Bonferroni lower bound > 0 with 80% power:
            # true effect must be max(z_sum * SE, 0.050 + z_power * SE)
            mde_reach_gate_blk = max(mde_reject_zero_blk, 0.050 + z_power * se_blk_val)

            for icc in icc_grid:
                b_val = float(n_bars_val_4yr) / max(float(n_blocks_val_4yr), 1.0)
                deff = 1.0 + max(0.0, b_val - 1.0) * float(icc)
                n_eff_val = float(n_bars_val_4yr) / deff
                se_icc = float(sig) / math.sqrt(max(n_eff_val, 1.0))
                mde_reject_zero_icc = z_sum * se_icc
                mde_reach_gate_icc = max(mde_reject_zero_icc, 0.050 + z_power * se_icc)
                continuous_g3_curves.append(
                    {
                        "m_family_slots": int(m),
                        "sigma_atr60_assumed": round(float(sig), 4),
                        "icc_assumed": round(float(icc), 4),
                        "z_one_sided_bonferroni": round(z_alpha, 8),
                        "z_power_80": round(z_power, 8),
                        "val_4yr_blocks_32": int(n_blocks_val_4yr),
                        "val_4yr_n_eff_clustered": round(n_eff_val, 4),
                        "block_conservative_se_atr60": round(se_blk_val, 8),
                        "block_conservative_mde_reject_zero_atr60": round(mde_reject_zero_blk, 8),
                        "block_conservative_mde_reach_g3_0p05_gate_atr60": round(mde_reach_gate_blk, 8),
                        "clustered_se_atr60": round(se_icc, 8),
                        "clustered_mde_reject_zero_atr60": round(mde_reject_zero_icc, 8),
                        "clustered_mde_reach_g3_0p05_gate_atr60": round(mde_reach_gate_icc, 8),
                    }
                )

        # 2) Binary proportion & G1 Delta-AUC scenarios (block-conservative vs ICC-clustered on 4-yr val)
        for pi in pi_grid:
            p = float(pi)
            n_pos_blk = max(1.0, float(n_blocks_val_4yr) * p)
            n_neg_blk = max(1.0, float(n_blocks_val_4yr) * (1.0 - p))
            se_auc_blk = math.sqrt((1.0 / (12.0 * n_pos_blk)) + (1.0 / (12.0 * n_neg_blk)))
            mde_auc_reject_blk = z_sum * se_auc_blk
            mde_auc_reach_g1_blk = max(mde_auc_reject_blk, 0.010 + z_power * se_auc_blk)
            min_fold_expected_rare_blocks = round(min_val_fold_blocks * min(p, 1.0 - p), 4)
            min_fold_expected_rare_bars = round(min_val_fold_bars * min(p, 1.0 - p), 4)

            for icc in icc_grid:
                b_val = float(n_bars_val_4yr) / max(float(n_blocks_val_4yr), 1.0)
                deff = 1.0 + max(0.0, b_val - 1.0) * float(icc)
                n_eff_val = float(n_bars_val_4yr) / deff
                se_prop_icc = math.sqrt(p * (1.0 - p) / max(n_eff_val, 1.0))
                se_auc_icc = math.sqrt((1.0 / (12.0 * max(1.0, n_eff_val * p))) + (1.0 / (12.0 * max(1.0, n_eff_val * (1.0 - p)))))
                binary_and_auc_curves.append(
                    {
                        "m_family_slots": int(m),
                        "assumed_base_rate_pi": round(p, 4),
                        "icc_assumed": round(float(icc), 4),
                        "val_4yr_n_eff_clustered": round(n_eff_val, 4),
                        "block_conservative_mde_delta_auc_reject_zero": round(mde_auc_reject_blk, 8),
                        "block_conservative_mde_delta_auc_reach_g1_0p01": round(mde_auc_reach_g1_blk, 8),
                        "clustered_mde_proportion_diff_reject_zero": round(z_sum * se_prop_icc, 8),
                        "clustered_mde_delta_auc_reject_zero": round(z_sum * se_auc_icc, 8),
                        "clustered_mde_delta_auc_reach_g1_0p01": round(max(z_sum * se_auc_icc, 0.010 + z_power * se_auc_icc), 8),
                        "single_symbol_min_val_fold_expected_rare_blocks": min_fold_expected_rare_blocks,
                        "single_symbol_min_val_fold_expected_rare_bars": min_fold_expected_rare_bars,
                    }
                )

    return {
        "schema_version": "EV01_01B_DETECTABLE_EFFECT_V1",
        "epistemic_tag": "ASSUMED_SCENARIO_ONLY_NO_REAL_Y_READ",
        "real_y_used": False,
        "formal_power_claimed": False,
        "symbol_scope": AUTHORIZED_01B_SYMBOL,
        "timeframe": "60m",
        "blind_capacity_inputs": {
            "n_eligible_bars_total": int(n_eligible_bars_total),
            "n_blocks_32_total": int(n_blocks_32_total),
            "avg_eligible_bars_per_block": round(b_avg, 4),
            "n_blocks_32_by_fold": {k: int(v) for k, v in sorted(n_blocks_32_by_fold.items())},
            "n_eligible_bars_by_fold": {k: int(v) for k, v in sorted(n_eligible_bars_by_fold.items())},
            "val_4yr_blocks_32_total": int(n_blocks_val_4yr),
            "val_4yr_eligible_bars_total": int(n_bars_val_4yr),
            "min_annual_val_fold_blocks_32": int(min_val_fold_blocks),
            "min_annual_val_fold_eligible_bars": int(min_val_fold_bars),
        },
        "d12_sec3_4_gate_feasibility_diagnosis": {
            "single_symbol_meets_500_events_per_fold": bool(min_val_fold_bars >= 500),
            "single_symbol_meets_100_independent_blocks_per_fold": bool(min_val_fold_blocks >= 100),
            "single_symbol_meets_u_1000_total_blocks": bool(n_blocks_32_total >= 1000),
            "diagnosis": (
                "Single symbol CZCE.OI alone satisfies >=500 eligible 60m bars per fold, "
                "but has <100 non-overlapping 32-bar blocks per annual fold (~41-52/yr, ~380+ total < 1,000 U gate). "
                "Expanding to D10 (10 symbols in 01c, ~8.7x bars from E01 capacity.json = 107,685 bars / ~3,360 blocks) "
                "is necessary and projected sufficient to clear both >=100 blocks/yr and >=1,000 total U blocks."
            ),
        },
        "continuous_g3_mde_curves": continuous_g3_curves,
        "binary_and_g1_auc_mde_curves": binary_and_auc_curves,
    }


def deterministic_quantiles(sorted_vals: Sequence[float]) -> Dict[str, float]:
    n = len(sorted_vals)
    if n == 0:
        raise EV01Reject("EMPTY_QUANTILE_SAMPLE", "n=0")

    def q_at(p: float) -> float:
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = min(n - 1, lo + 1)
        w = pos - lo
        return float(sorted_vals[lo]) * (1.0 - w) + float(sorted_vals[hi]) * w

    return {
        "count": n,
        "min": round(float(sorted_vals[0]), 8),
        "p05": round(q_at(0.05), 8),
        "p25": round(q_at(0.25), 8),
        "p50": round(q_at(0.50), 8),
        "p75": round(q_at(0.75), 8),
        "p95": round(q_at(0.95), 8),
        "p99": round(q_at(0.99), 8),
        "max": round(float(sorted_vals[-1]), 8),
        "mean": round(sum(float(v) for v in sorted_vals) / float(n), 8),
    }


def compute_cost_envelope_from_atr60(
    *,
    symbol: str,
    tick: float,
    fee_intraday_ticks: float,
    fee_overnight_ticks: float,
    fee_buffer_mult: float,
    atr60_by_year: Dict[str, Sequence[float]],
) -> Dict[str, Any]:
    """Static roundtrip friction (0t/1t/2t) normalized by causal ATR60(t). ZERO future prices read."""
    guard_01b_symbol(symbol)
    tk = float(tick)
    fi = float(fee_intraday_ticks)
    fo = float(fee_overnight_ticks)
    fb = float(fee_buffer_mult)
    if tk <= 0.0 or fi < 0.0 or fo < 0.0 or fb < 1.0:
        raise EV01Reject("INVALID_STATIC_COST_SPEC", f"tick={tk}, fi={fi}, fo={fo}, fb={fb}")

    fee_t = max(fi, fo)
    c0_buf = (fee_t * fb + 0.0) * tk
    c1_buf = (fee_t * fb + 1.0) * tk
    c2_buf = (fee_t * fb + 2.0) * tk
    if not (0.0 < c0_buf < c1_buf < c2_buf):
        raise EV01Reject("COST_NON_MONOTONIC", f"{c0_buf}, {c1_buf}, {c2_buf}")

    c0_raw = fee_t * tk
    c1_raw = (fee_t + 1.0) * tk
    c2_raw = (fee_t + 2.0) * tk

    all_a60: List[float] = []
    by_year_out: Dict[str, Any] = {}
    for yr in sorted(atr60_by_year.keys()):
        vals = [float(x) for x in atr60_by_year[yr]]
        for x in vals:
            if not (math.isfinite(x) and x > 0.0):
                raise EV01Reject("NONPOS_ATR60_IN_COST_ENVELOPE", f"{yr}:{x}")
        all_a60.extend(vals)
        s_a60 = sorted(vals)
        r0 = sorted(c0_buf / x for x in vals)
        r1 = sorted(c1_buf / x for x in vals)
        r2 = sorted(c2_buf / x for x in vals)
        n_y = len(vals)
        by_year_out[yr] = {
            "n_eligible_bars": n_y,
            "atr60_price_quantiles": deterministic_quantiles(s_a60),
            "cost_0t_over_atr60": deterministic_quantiles(r0),
            "cost_1t_over_atr60": deterministic_quantiles(r1),
            "cost_2t_over_atr60": deterministic_quantiles(r2),
            "share_1t_ge_0p25_atr60": round(sum(1 for v in r1 if v >= 0.25) / n_y, 6),
            "share_1t_ge_0p50_atr60": round(sum(1 for v in r1 if v >= 0.50) / n_y, 6),
            "share_2t_ge_0p50_atr60": round(sum(1 for v in r2 if v >= 0.50) / n_y, 6),
            "share_2t_ge_1p00_atr60": round(sum(1 for v in r2 if v >= 1.00) / n_y, 6),
        }

    s_all = sorted(all_a60)
    r0_all = sorted(c0_buf / x for x in all_a60)
    r1_all = sorted(c1_buf / x for x in all_a60)
    r2_all = sorted(c2_buf / x for x in all_a60)
    n_tot = len(all_a60)
    return {
        "schema_version": "EV01_01B_COST_ENVELOPE_V1",
        "symbol": symbol,
        "timeframe": "60m",
        "future_prices_used": False,
        "static_cost_constants": {
            "tick": tk,
            "fee_intraday_ticks": fi,
            "fee_overnight_ticks": fo,
            "fee_buffer_mult": fb,
            "buffered_roundtrip_price": {"0t": round(c0_buf, 6), "1t": round(c1_buf, 6), "2t": round(c2_buf, 6)},
            "unbuffered_roundtrip_price": {"0t": round(c0_raw, 6), "1t": round(c1_raw, 6), "2t": round(c2_raw, 6)},
            "strict_monotonic_0t_lt_1t_lt_2t": True,
        },
        "overall_2016_2023": {
            "n_eligible_bars": n_tot,
            "atr60_price_quantiles": deterministic_quantiles(s_all),
            "cost_0t_over_atr60": deterministic_quantiles(r0_all),
            "cost_1t_over_atr60": deterministic_quantiles(r1_all),
            "cost_2t_over_atr60": deterministic_quantiles(r2_all),
            "share_1t_ge_0p25_atr60": round(sum(1 for v in r1_all if v >= 0.25) / n_tot, 6),
            "share_1t_ge_0p50_atr60": round(sum(1 for v in r1_all if v >= 0.50) / n_tot, 6),
            "share_1t_ge_1p00_atr60": round(sum(1 for v in r1_all if v >= 1.00) / n_tot, 6),
            "share_2t_ge_0p25_atr60": round(sum(1 for v in r2_all if v >= 0.25) / n_tot, 6),
            "share_2t_ge_0p50_atr60": round(sum(1 for v in r2_all if v >= 0.50) / n_tot, 6),
            "share_2t_ge_1p00_atr60": round(sum(1 for v in r2_all if v >= 1.00) / n_tot, 6),
        },
        "by_year": by_year_out,
    }


def build_synthetic_three_edge_twins() -> Dict[str, Any]:
    """Deterministic pure-stdlib synthetic twins for the 3 mandatory 01b edge reconciliations,
    enabling cloud Gemini to execute 100% REPLAYED verification without commercial raw OHLC.
    """
    # Twin 1: Contract roll boundary (OLD_C1 -> NEW_C2)
    old_o = [100.0 + 0.1 * i for i in range(80)]
    old_h = [x + 1.5 for x in old_o]
    old_l = [x - 0.5 for x in old_o]
    old_c = [x + 0.5 for x in old_o]
    old_cts = [1460000000 + 3600 * (i + 1) for i in range(80)]
    old_inds = compute_causal_indicators_pure(old_o, old_h, old_l, old_c, ["CZCE.OI_SYN_OLD"] * 80)
    # Last dominant bar on OLD_C1 is idx 74 (5 post-main own bars idx 75..79 remain < cutoff, < 32!)
    old_mat = compute_isolated_maturity_upper_bounds(74, 74, old_cts)

    # NEW_C2 has 65 pre-dominant own bars (idx 0..64) and becomes dominant at idx 65 (total 110 bars)
    new_o = [200.0 + 0.2 * i for i in range(110)]
    new_h = [x + 3.0 for x in new_o]
    new_l = [x - 1.0 for x in new_o]
    new_c = [x + 1.0 for x in new_o]
    new_cts = [1460100000 + 3600 * (i + 1) for i in range(110)]
    new_inds = compute_causal_indicators_pure(new_o, new_h, new_l, new_c, ["CZCE.OI_SYN_NEW"] * 110)
    new_mat = compute_isolated_maturity_upper_bounds(65, 109, new_cts)

    # Verify cross-contract splice is hard-rejected
    splice_rej = None
    try:
        compute_causal_indicators_pure([100.0, 200.0], [101.0, 201.0], [99.0, 199.0], [100.5, 200.5], ["OLD", "NEW"])
    except EV01Reject as e:
        splice_rej = e.code

    # Twin 2: Mid-bar 240m unclosed parent interception & fallback to previous closed 240m
    p240_open = [1500000000, 1500014400]
    p240_close = [1500014400, 1500028800]
    # Child 60m closes at 1500018000 (1 hour into second 240m bar, which closes at 1500028800!)
    asof_mid = resolve_asof_parent_240m(1500018000, "CZCE.OI_SYN_NEW", p240_open, p240_close, ["CZCE.OI_SYN_NEW", "CZCE.OI_SYN_NEW"])
    asof_early = resolve_asof_parent_240m(1500003600, "CZCE.OI_SYN_NEW", p240_open, p240_close, ["CZCE.OI_SYN_NEW", "CZCE.OI_SYN_NEW"])
    lookahead_rej = None
    try:
        resolve_asof_parent_240m(1500018000, "CZCE.OI_SYN_NEW", p240_open, p240_close, allow_unclosed_lookahead=True)
    except EV01Reject as e:
        lookahead_rej = e.code

    # Twin 3: ATR60 valid (idx=65 >= 60) while ATR240 missing (idx=65 < 240) -> stays in U pool, fallback V0, no fake 0.0!
    v1_fb = build_v1_vol_features_with_fallback(new_inds["ATR14"][65], new_inds["ATR60"][65], new_inds["ATR240"][65])
    fake_zero_rej = None
    try:
        audit_no_fake_zero_on_missing({**v1_fb, "log_atr60_over_atr240": 0.0})
    except EV01Reject as e:
        fake_zero_rej = e.code

    return {
        "twin_01_contract_roll_switch": {
            "outgoing_last_dom_idx": 74,
            "outgoing_atr60": round(float(old_inds["ATR60"][74]), 8),  # type: ignore[arg-type]
            "outgoing_h32_within_dom_upper_bound": old_mat["h32_within_dom_window_upper_bound"],
            "outgoing_h32_same_contract_upper_bound": old_mat["h32_same_contract_lt2024_upper_bound"],
            "incoming_first_dom_idx": 65,
            "incoming_atr60_own_bars_only": round(float(new_inds["ATR60"][65]), 8),  # type: ignore[arg-type]
            "incoming_h32_same_contract_upper_bound": new_mat["h32_same_contract_lt2024_upper_bound"],
            "cross_contract_splice_reject_code": splice_rej,
            "passed": bool(
                old_mat["h32_within_dom_window_upper_bound"] is False
                and old_mat["h32_same_contract_lt2024_upper_bound"] is False
                and new_inds["ATR60"][65] is not None
                and abs(float(new_inds["ATR60"][65]) - 4.0) <= 1e-12
                and new_mat["h32_same_contract_lt2024_upper_bound"] is True
                and splice_rej == "CROSS_CONTRACT_SPLICE"
            ),
        },
        "twin_02_unclosed_240m_parent_asof_fallback": {
            "mid_bar_asof": asof_mid,
            "pre_first_parent_asof": asof_early,
            "unclosed_lookahead_reject_code": lookahead_rej,
            "passed": bool(
                asof_mid["has_closed_parent_240m"] is True
                and asof_mid["parent_idx"] == 0
                and asof_mid["parent_close_ts"] == 1500014400
                and asof_mid["clock_delay_sec"] == 3600
                and asof_mid["unclosed_current_240m_intercepted"] is True
                and asof_mid["intercepted_unclosed_parent_idx"] == 1
                and asof_early["has_closed_parent_240m"] is False
                and asof_early["fallback_reason"] == "NO_CLOSED_SAME_CONTRACT_240M_YET"
                and lookahead_rej == "UNCLOSED_PARENT_LOOKAHEAD"
            ),
        },
        "twin_03_missing_atr240_subdomain_fallback": {
            "idx": 65,
            "atr60_valid": new_inds["ATR60"][65] is not None,
            "atr240_is_none": new_inds["ATR240"][65] is None,
            "v1_features": v1_fb,
            "fake_zero_mutation_reject_code": fake_zero_rej,
            "passed": bool(
                v1_fb["eligible_in_u_pool"] is True
                and v1_fb["mask_atr60"] is True
                and v1_fb["mask_atr240"] is False
                and v1_fb["log_atr60_over_atr240"] is None
                and v1_fb["fallback_mode"] == "V0_SHORT_WINDOW_FALLBACK"
                and fake_zero_rej == "FAKE_ZERO_ON_MISSING_ATR240"
            ),
        },
    }
