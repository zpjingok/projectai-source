"""Pure Python >= 3.9 standard-library core contracts, pre-FS D10 domain guards,
dual whitelist+blacklist clock_edges schema enforcement (ADV-01B-RT-02),
causal prefix indicator & fallback logic, closed-parent 240m as-of resolver with
explicit parent_available_ts late-publication interception (ADV-01B-RT-02),
isolated index-only maturity upper-bound calculator (ZERO future prices),
mutually exclusive first-reject conservation verifier, 3-scheme blind block &
pure S-domain parametric MDE + step-up (0.25d..3.0d) curve calculator (ADV-01B-RT-01),
and static causal D10 cost envelope calculator for LC5-EVO-D1.2 / 01c / EV01.

ZERO third-party imports so Subagent-RedTeam and cloud Gemini can replay every check,
synthetic fixture, 9-new-symbol edge reconciliation, MDE curve, §3.4 BLIND_STOP/HOLD gate,
cost envelope, and 16-case tamper suite offline under `/usr/bin/python3 -B`.
"""

from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

D_CUTOFF_SHANGHAI_SEC: int = 1704067200  # 2024-01-01 00:00:00 project Shanghai wall-clock
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS: int = D_CUTOFF_UTC_SEC * 1_000_000_000  # 1704038400000000000
P_TRAIN_END_SHANGHAI_SEC: int = 1577836800  # 2020-01-01 00:00:00 project Shanghai wall-clock
D_START_2016_SHANGHAI_SEC: int = 1451606400  # 2016-01-01 00:00:00 project Shanghai wall-clock
SYNC_30D_ORIGIN_SHANGHAI_SEC: int = 1451606400
SYNC_30D_WINDOW_SEC: int = 30 * 86400  # 2592000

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
REUSED_01B_SYMBOL: str = "CZCE.OI"
NEW_9_D10_SYMBOLS: Tuple[str, ...] = tuple(s for s in DOMESTIC_ALLOWED_10 if s != REUSED_01B_SYMBOL)
NEW_9_D10_SYMBOLS_SET = frozenset(NEW_9_D10_SYMBOLS)

TRANSFER_SYMBOLS_5 = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
GOLD_SILVER_2 = frozenset({"SHFE.au", "SHFE.ag"})

NIGHT_CLOSE_MINUTES_D10: Dict[str, Optional[int]] = {
    "CZCE.OI": 1380,
    "CZCE.SA": 1380,
    "DCE.jm": 1380,
    "DCE.lh": None,
    "DCE.p": 1380,
    "INE.sc": 150,
    "SHFE.ni": 60,
    "SHFE.ru": 1380,
    "SHFE.sn": 60,
    "SHFE.sp": 1380,
}

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    "..",
    "strategy-research-v2",
    "curated/mt4",
    "/mt4/",
    "local_cache",
    "d_only_cache",
    "evo_ev01_01b_pilot_v1/d_only_local",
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
    "h20_",
    "/h20/",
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
        "h32_real_reversal_rate",
        "four_state_rates",
        "four_state_proportions",
        "pos_neg_base_rate",
        "position_pnl",
        "pnl",
        "lots_split_count",
        "split_lot_count",
        "outer_fold_label",
        "val_real_label",
        "future_open",
        "future_high",
        "future_low",
        "future_close",
    }
)

ALLOWED_CLOCK_EDGES_COLUMNS: Tuple[str, ...] = (
    "symbol",
    "segment_idx",
    "d10_segment_seq",
    "contract_id",
    "segment_key",
    "bar_idx_strict",
    "open_ts",
    "close_ts",
    "year",
    "fold",
    "is_active_main",
    "first_reject_or_status",
    "eligible_u60",
    "parent_block_32",
    "d10_block_32_uid",
    "block_32_straddles_fold",
    "sync_30d_block_id",
    "symbol_30d_block_key",
    "has_atr60_strict",
    "has_datr60_strict",
    "has_atr240_strict",
    "has_datr240_strict",
    "has_ma300_strict",
    "has_dma300_strict",
    "has_ma600_strict",
    "has_dma600_strict",
    "v1_fallback_mode",
    "log_atr14_over_atr60",
    "log_atr60_over_atr240",
    "has_closed_parent_240m",
    "parent_240m_close_ts",
    "parent_240m_available_ts",
    "parent_240m_clock_delay_sec",
    "unclosed_240m_intercepted",
    "intercepted_unclosed_240m_close_ts",
    "late_published_240m_intercepted",
    "rem_bars_same_contract_lt2024",
    "rem_bars_within_dom_window",
    "h8_same_contract_lt2024_ub",
    "h32_same_contract_lt2024_ub",
    "h8_within_dom_window_ub",
    "h32_within_dom_window_ub",
    "h32_fold_purged_plus4_ub",
    "prefix_w61_sha16",
)
ALLOWED_CLOCK_EDGES_COLUMNS_SET = frozenset(ALLOWED_CLOCK_EDGES_COLUMNS)

CLOCK_EDGES_COLUMN_DICTIONARY: Dict[str, Dict[str, Any]] = {
    "symbol": {"dtype": "str", "nullable": False, "role": "D10 canonical symbol"},
    "segment_idx": {"dtype": "int64", "nullable": False, "role": "Per-symbol chronological main segment index"},
    "d10_segment_seq": {"dtype": "int64", "nullable": False, "role": "Global D10 segment index (0..330)"},
    "contract_id": {"dtype": "str", "nullable": False, "role": "Real single-contract identifier"},
    "segment_key": {"dtype": "str", "nullable": False, "role": "contract_id|dom_start_date|dom_end_date"},
    "bar_idx_strict": {"dtype": "int64", "nullable": False, "role": "0-based bar index within single-contract segment"},
    "open_ts": {"dtype": "int64", "nullable": False, "role": "Bar open project Shanghai wall-clock seconds"},
    "close_ts": {"dtype": "int64", "nullable": False, "role": "Bar close project Shanghai wall-clock seconds (<1704067200)"},
    "year": {"dtype": "int64", "nullable": False, "role": "Accounting year in 2016..2023"},
    "fold": {"dtype": "str", "nullable": False, "role": "train_2016_2019 or val_2020..val_2023"},
    "is_active_main": {"dtype": "bool", "nullable": False, "role": "True iff open_ts within cont_quotes dominant window"},
    "first_reject_or_status": {"dtype": "str", "nullable": False, "role": "Mutually exclusive REJ_01..06 or ELIGIBLE_U60_BASE"},
    "eligible_u60": {"dtype": "bool", "nullable": False, "role": "True iff ELIGIBLE_U60_BASE"},
    "parent_block_32": {"dtype": "int64", "nullable": False, "role": "Per-symbol 32-bar non-overlapping block ID (-1 if ineligible)"},
    "d10_block_32_uid": {"dtype": "int64", "nullable": False, "role": "Global D10 unique 32-bar block ID (-1 if ineligible)"},
    "block_32_straddles_fold": {"dtype": "bool", "nullable": False, "role": "True iff parent_block_32 spans >1 fold (ADV-01B-RT-01)"},
    "sync_30d_block_id": {"dtype": "int64", "nullable": False, "role": "Cross-symbol synchronous 30d calendar block ID (-1 if ineligible)"},
    "symbol_30d_block_key": {"dtype": "str", "nullable": False, "role": "Symbol x 30d calendar block key (empty if ineligible)"},
    "has_atr60_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract ATR60 valid mask"},
    "has_datr60_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract 1-bar diff dATR60 valid mask"},
    "has_atr240_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract ATR240 valid mask"},
    "has_datr240_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract 1-bar diff dATR240 valid mask"},
    "has_ma300_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract MA300 valid mask"},
    "has_dma300_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract 1-bar diff dMA300 valid mask"},
    "has_ma600_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract MA600 valid mask"},
    "has_dma600_strict": {"dtype": "bool", "nullable": False, "role": "Causal own-contract 1-bar diff dMA600 valid mask"},
    "v1_fallback_mode": {"dtype": "str", "nullable": False, "role": "V1_FULL_DUAL_SCALE / V0_SHORT_WINDOW_FALLBACK / FREQ_PRIOR_FALLBACK / REJECTED_MISSING_ATR60"},
    "log_atr14_over_atr60": {"dtype": "float64", "nullable": True, "role": "Dimensionless causal log(ATR14/ATR60) or None"},
    "log_atr60_over_atr240": {"dtype": "float64", "nullable": True, "role": "Dimensionless causal log(ATR60/ATR240) or None (never fake 0.0)"},
    "has_closed_parent_240m": {"dtype": "bool", "nullable": False, "role": "True iff a closed & published same-contract 240m bar exists <= close_ts"},
    "parent_240m_close_ts": {"dtype": "int64", "nullable": True, "role": "As-of closed same-contract 240m close_ts (<= close_ts)"},
    "parent_240m_available_ts": {"dtype": "int64", "nullable": True, "role": "As-of closed same-contract 240m available_ts (<= close_ts, ADV-01B-RT-02)"},
    "parent_240m_clock_delay_sec": {"dtype": "int64", "nullable": True, "role": "close_ts - parent_240m_close_ts (>= 0)"},
    "unclosed_240m_intercepted": {"dtype": "bool", "nullable": False, "role": "True iff an in-flight unclosed 240m bar was intercepted at close_ts"},
    "intercepted_unclosed_240m_close_ts": {"dtype": "int64", "nullable": True, "role": "Future close_ts of intercepted unclosed 240m bar (> close_ts)"},
    "late_published_240m_intercepted": {"dtype": "bool", "nullable": False, "role": "True iff a closed-but-late-published 240m bar was intercepted (ADV-01B-RT-02)"},
    "rem_bars_same_contract_lt2024": {"dtype": "int64", "nullable": False, "role": "Index-only remaining own-contract 60m bars < 1704067200"},
    "rem_bars_within_dom_window": {"dtype": "int64", "nullable": False, "role": "Index-only remaining dominant-window 60m bars"},
    "h8_same_contract_lt2024_ub": {"dtype": "bool", "nullable": False, "role": "Index-only H8 maturity upper bound on same contract < 2024"},
    "h32_same_contract_lt2024_ub": {"dtype": "bool", "nullable": False, "role": "Index-only H32 maturity upper bound on same contract < 2024"},
    "h8_within_dom_window_ub": {"dtype": "bool", "nullable": False, "role": "Index-only H8 maturity upper bound within dominant window"},
    "h32_within_dom_window_ub": {"dtype": "bool", "nullable": False, "role": "Index-only H32 maturity upper bound within dominant window"},
    "h32_fold_purged_plus4_ub": {"dtype": "bool", "nullable": False, "role": "Index-only H32 + 4-bar purge buffer fold-interior maturity upper bound"},
    "prefix_w61_sha16": {"dtype": "str", "nullable": False, "role": "16-hex SHA-256 of causal <=61-bar OHLC float64 prefix"},
}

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

STEP_UP_DELTA_MULTIPLIERS: Tuple[float, ...] = (0.25, 0.50, 0.75, 1.00, 1.25, 1.50, 1.75, 2.00, 2.50, 3.00)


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


def guard_d10_symbol(raw_symbol: str) -> str:
    """Enforce approved RC2.1 §1.3 D10 10-symbol whitelist before any I/O."""
    canon = canonicalize_symbol(raw_symbol)
    if canon in TRANSFER_SYMBOLS_5:
        raise EV01Reject("FORBIDDEN_TRANSFER_T5_SYMBOL", f"{raw_symbol} -> {canon}")
    if canon in GOLD_SILVER_2:
        raise EV01Reject("FORBIDDEN_GOLD_SILVER_SYMBOL", f"{raw_symbol} -> {canon}")
    if canon not in DOMESTIC_ALLOWED_10_SET:
        raise EV01Reject("SYMBOL_NOT_IN_D_WHITELIST_10", f"{raw_symbol} -> {canon}")
    return canon


def guard_01c_market_path(rel_path: str, symbol: str) -> str:
    """Pre-FS path guard: blocks all locked domains, symlinks, post-2023 dirs, and non-D10 paths."""
    canon = guard_d10_symbol(symbol)
    sym_u = canon.replace(".", "_")
    norm = str(rel_path or "").strip().replace("\\", "/")
    low = norm.lower()
    if not norm or norm.startswith("/"):
        raise EV01Reject("ABSOLUTE_OR_EMPTY_PATH_FORBIDDEN", norm)
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in low:
            raise EV01Reject("LOCKED_DOMAIN_PATH", f"token={tok} in {norm}")
    allowed_prefixes = (
        f"market-data/tq-pro-archive/manifests/cont_quotes/{sym_u}.json",
        f"market-data/tq-pro-archive/raw_tq/futures_contracts/{sym_u}/",
        f"market-data/tq-pro-archive/session_bars/futures_index/{sym_u}/",
        "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json",
    )
    if not any(norm == ap or norm.startswith(ap) for ap in allowed_prefixes):
        raise EV01Reject("PATH_NOT_IN_01C_D10_WHITELIST", f"symbol={canon} path={norm}")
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


def guard_clock_edges_columns(columns: Iterable[str], *, require_exact_schema: bool = True) -> List[str]:
    """ADV-01B-RT-02 dual-lock: check FORBIDDEN_Y_AND_OUTCOME_FIELDS blacklist FIRST, then ALLOWED_CLOCK_EDGES_COLUMNS whitelist."""
    cols = guard_zero_y_columns(columns)
    for c in cols:
        if c not in ALLOWED_CLOCK_EDGES_COLUMNS_SET:
            raise EV01Reject("UNWHITELISTED_CLOCK_EDGES_COLUMN", c)
    if require_exact_schema and tuple(cols) != ALLOWED_CLOCK_EDGES_COLUMNS:
        raise EV01Reject(
            "MISSING_OR_MISORDERED_CLOCK_EDGES_COLUMNS",
            f"got {len(cols)} cols != expected {len(ALLOWED_CLOCK_EDGES_COLUMNS)}",
        )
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


def ts_to_accounting_year_and_fold(ts_shanghai: int, *, is_active_main: bool = True) -> Tuple[int, str]:
    """Map bar close_ts (< 1704067200) to (accounting_year, fold_name).
    Active main bars must fall strictly within 2016..2023. Pre-2016 own-contract pre-main warmup bars
    (is_active_main == False) on early-2016 segments are accounted under 2016 / train_2016_2019.
    """
    val = guard_cutoff_shanghai(ts_shanghai, "close_ts")
    yr = ts_to_shanghai_year(val)
    if yr < 2016:
        if is_active_main:
            raise EV01Reject("OUT_OF_D_FOLD_YEAR", f"active bar in year {yr}")
        return 2016, "train_2016_2019"
    if 2016 <= yr <= 2019:
        return yr, "train_2016_2019"
    if 2020 <= yr <= 2023:
        return yr, f"val_{yr}"
    raise EV01Reject("OUT_OF_D_FOLD_YEAR", str(yr))


def ts_to_fold_name(ts_shanghai: int) -> str:
    yr = ts_to_shanghai_year(guard_cutoff_shanghai(ts_shanghai, "close_ts"))
    if 2016 <= yr <= 2019:
        return "train_2016_2019"
    if 2020 <= yr <= 2023:
        return f"val_{yr}"
    raise EV01Reject("OUT_OF_D_FOLD_YEAR", str(yr))


def compute_sync_30d_block_id(ts_shanghai: int) -> int:
    val = guard_cutoff_shanghai(ts_shanghai, "close_ts")
    if val < SYNC_30D_ORIGIN_SHANGHAI_SEC:
        raise EV01Reject("PRE_2016_ELIGIBLE_SYNC_BLOCK_FORBIDDEN", str(val))
    return int((val - SYNC_30D_ORIGIN_SHANGHAI_SEC) // SYNC_30D_WINDOW_SEC)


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
            "mask_atr14": False,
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
    parent_available_ts: Optional[Sequence[int]] = None,
    allow_unclosed_lookahead: bool = False,
) -> Dict[str, Any]:
    """Causal same-contract closed & published 240m parent resolver (incorporating ADV-01B-RT-02):
    strictly requires BOTH parent_close_ts <= child_close_ts AND parent_available_ts <= child_close_ts.
    """
    t = guard_cutoff_shanghai(child_close_ts, "child_close_ts")
    if parent_contract_ids is not None:
        for pc in parent_contract_ids:
            if str(pc) != str(child_contract_id):
                raise EV01Reject("CROSS_CONTRACT_PARENT_FORBIDDEN", f"{pc} != {child_contract_id}")

    n_p = len(parent_close_ts)
    if len(parent_open_ts) != n_p:
        raise EV01Reject("PARENT_ARRAY_MISMATCH", f"{len(parent_open_ts)} != {n_p}")
    if parent_available_ts is not None and len(parent_available_ts) != n_p:
        raise EV01Reject("PARENT_AVAILABLE_ARRAY_MISMATCH", f"{len(parent_available_ts)} != {n_p}")

    if allow_unclosed_lookahead:
        raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", "allow_unclosed_lookahead=True forbidden")

    late_idx: Optional[int] = None
    late_avail_ts: Optional[int] = None

    if parent_available_ts is None:
        # Fast O(log n_p) binary search when available_at === close_ts
        lo, hi = 0, n_p - 1
        best = -1
        while lo <= hi:
            mid = (lo + hi) // 2
            if int(parent_close_ts[mid]) <= t:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        closed_best = best
    else:
        best = -1
        closed_best = -1
        for j in range(n_p):
            pc_j = int(parent_close_ts[j])
            pa_j = int(parent_available_ts[j])
            if pa_j < pc_j:
                raise EV01Reject("PARENT_AVAILABLE_BEFORE_CLOSE", f"idx={j}: avail={pa_j} < close={pc_j}")
            if pc_j <= t:
                closed_best = j
                if pa_j <= t:
                    best = j
                else:
                    late_idx = j
                    late_avail_ts = pa_j

    in_flight_idx: Optional[int] = None
    in_flight_close_ts: Optional[int] = None
    cand_next = closed_best + 1
    if 0 <= cand_next < n_p:
        if int(parent_open_ts[cand_next]) < t < int(parent_close_ts[cand_next]):
            in_flight_idx = cand_next
            in_flight_close_ts = int(parent_close_ts[cand_next])

    if best < 0:
        fb_reason = (
            "NO_PUBLISHED_SAME_CONTRACT_240M_YET_LATE_ARRIVAL"
            if late_idx is not None
            else "NO_CLOSED_SAME_CONTRACT_240M_YET"
        )
        return {
            "has_closed_parent_240m": False,
            "parent_idx": None,
            "parent_open_ts": None,
            "parent_close_ts": None,
            "parent_available_ts": None,
            "clock_delay_sec": None,
            "availability_lag_sec": None,
            "unclosed_current_240m_intercepted": in_flight_idx is not None,
            "intercepted_unclosed_parent_idx": in_flight_idx,
            "intercepted_unclosed_parent_close_ts": in_flight_close_ts,
            "late_published_parent_intercepted": late_idx is not None,
            "intercepted_late_parent_idx": late_idx,
            "intercepted_late_parent_available_ts": late_avail_ts,
            "fallback_reason": fb_reason,
        }

    p_c = int(parent_close_ts[best])
    p_a = int(parent_available_ts[best]) if parent_available_ts is not None else p_c
    if p_c > t or p_a > t:
        raise EV01Reject("UNCLOSED_PARENT_LOOKAHEAD", f"parent_close_ts={p_c}, avail={p_a} > t={t}")
    return {
        "has_closed_parent_240m": True,
        "parent_idx": best,
        "parent_open_ts": int(parent_open_ts[best]),
        "parent_close_ts": p_c,
        "parent_available_ts": p_a,
        "clock_delay_sec": int(t - p_c),
        "availability_lag_sec": int(t - p_a),
        "unclosed_current_240m_intercepted": in_flight_idx is not None,
        "intercepted_unclosed_parent_idx": in_flight_idx,
        "intercepted_unclosed_parent_close_ts": in_flight_close_ts,
        "late_published_parent_intercepted": late_idx is not None,
        "intercepted_late_parent_idx": late_idx,
        "intercepted_late_parent_available_ts": late_avail_ts,
        "fallback_reason": (
            "FALLBACK_PRIOR_CLOSED_PARENT_DUE_TO_LATE_PUBLISH" if late_idx is not None else "OK_CLOSED_PARENT"
        ),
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

    non_act = (
        int(seg_rejs["REJ_01_POST_CUTOFF_OR_BAD_CLOCK"])
        + int(seg_rejs["REJ_02_PRE_MAIN_OWN_WARMUP_WINDOW"])
        + int(seg_rejs["REJ_03_POST_MAIN_ROLLED_OUT_WINDOW"])
    )
    if seg_src != act_src + non_act:
        raise EV01Reject("CONSERVATION_IDENTITY_BROKEN", f"{label}: seg_src != act_src + non_act")

    ep_src = int(bucket["active_bidirectional_candidate_endpoints"])
    ep_elig = int(bucket["eligible_bidirectional_endpoints"])
    ep_rejs = int(bucket["rejected_bidirectional_endpoints"])
    if ep_src != 2 * act_src or ep_elig != 2 * elig or ep_src != ep_elig + ep_rejs:
        raise EV01Reject("ENDPOINT_2X_CONSERVATION_BROKEN", f"{label}: {ep_src} != {ep_elig} + {ep_rejs}")


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def inv_norm_cdf(p: float) -> float:
    """High-precision (< 1e-15) inverse standard normal CDF via Acklam initialization + Newton polish."""
    if not (0.0 < p < 1.0):
        raise EV01Reject("INVALID_PROBABILITY", str(p))
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    inv_sqrt2pi = 1.0 / math.sqrt(2.0 * math.pi)
    for _ in range(3):
        err = norm_cdf(x) - p
        pdf = inv_sqrt2pi * math.exp(-0.5 * x * x)
        x -= err / pdf
    return x


def evaluate_step_up_tiers(
    *,
    se: float,
    z_alpha: float,
    delta_gate: float,
    power_target: float = 0.80,
    multipliers: Sequence[float] = STEP_UP_DELTA_MULTIPLIERS,
    require_substantive_point_gate: bool = True,
) -> Dict[str, Any]:
    """D1.2 §4 EV01 L225 step-up effect grid (0.25d .. 3.0d):
    evaluates exact detection rate at each tier and reports first passing tier, interval, and highest failing tier.
    """
    if se <= 0.0 or delta_gate <= 0.0:
        raise EV01Reject("NONPOSITIVE_SE_OR_DELTA", f"se={se}, delta={delta_gate}")
    crit_x = max(float(delta_gate), float(z_alpha) * float(se)) if require_substantive_point_gate else (float(z_alpha) * float(se))
    first_pass_mult: Optional[float] = None
    highest_fail_mult: Optional[float] = None
    tier_powers: Dict[str, float] = {}
    for mult in multipliers:
        eff = float(mult) * float(delta_gate)
        pwr = 1.0 - norm_cdf((crit_x - eff) / float(se))
        key = f"{mult:.2f}d"
        tier_powers[key] = round(pwr, 6)
        if pwr >= power_target:
            if first_pass_mult is None:
                first_pass_mult = float(mult)
        else:
            highest_fail_mult = float(mult)

    max_m = float(multipliers[-1])
    if first_pass_mult is None:
        interval_str = f"NONE_IN_[0.25d,{max_m:.2f}d]"
    elif highest_fail_mult is None:
        interval_str = f"[{first_pass_mult:.2f}d,{max_m:.2f}d]"
    else:
        interval_str = f"({highest_fail_mult:.2f}d,{first_pass_mult:.2f}d]_TO_{max_m:.2f}d"

    return {
        "first_passing_tier": f"{first_pass_mult:.2f}d" if first_pass_mult is not None else "NONE_UP_TO_3.00d",
        "first_passing_effect": round(first_pass_mult * float(delta_gate), 8) if first_pass_mult is not None else None,
        "highest_failing_tier": f"{highest_fail_mult:.2f}d" if highest_fail_mult is not None else "NONE_BELOW_0.25d",
        "highest_failing_effect": round(highest_fail_mult * float(delta_gate), 8) if highest_fail_mult is not None else None,
        "passing_tier_interval": interval_str,
        "bonferroni_one_sided_95_halfwidth": round(float(z_alpha) * float(se), 8),
        "power_by_tier": tier_powers,
    }


def compute_parametric_mde_d10(
    *,
    n_eligible_bars_by_fold: Dict[str, int],
    blocks_32_anchor_by_fold: Dict[str, int],
    blocks_32_strict_interior_by_fold: Dict[str, int],
    blocks_sym_30d_by_fold: Dict[str, int],
    blocks_sync_30d_by_fold: Dict[str, int],
    per_symbol_summary: Dict[str, Dict[str, int]],
    d10_layer1_hold_subdomains: Sequence[str],
    n_e01_layer2_hold_slots: int,
    alpha_family: float = 0.05,
    power_target: float = 0.80,
    m_slots_grid: Sequence[int] = (1, 4, 6, 12, 24),
    pi_grid: Sequence[float] = (0.05, 0.10, 0.25, 0.40),
    icc_grid: Sequence[float] = (0.00, 0.10, 0.20, 0.40),
    sigma_atr60_grid: Sequence[float] = (0.80, 1.00, 1.25),
) -> Dict[str, Any]:
    """D1.2 §4 EV01 (01c) pure S-domain parametric MDE & step-up (0.25d..3.0d) curve calculator across
    D10 32-bar blocks, symbol x 30d calendar blocks, and cross-symbol synchronous 30d blocks, plus
    exhaustive §3.4 deterministic capacity gate & BLIND_STOP / scientific HOLD evaluation.
    """
    folds_all = sorted(n_eligible_bars_by_fold.keys())
    val_folds = [k for k in folds_all if k.startswith("val_")]
    n_bars_total = sum(int(n_eligible_bars_by_fold[k]) for k in folds_all)
    n_bars_val_4yr = sum(int(n_eligible_bars_by_fold[k]) for k in val_folds)
    if n_bars_total <= 0 or n_bars_val_4yr <= 0:
        raise EV01Reject("NONPOSITIVE_BLIND_CAPACITY", f"total={n_bars_total}, val_4yr={n_bars_val_4yr}")

    scheme_fold_maps: Dict[str, Dict[str, int]] = {
        "D10_PER_SYMBOL_32BAR_BLOCKS": {k: int(blocks_32_anchor_by_fold[k]) for k in folds_all},
        "D10_SYMBOL_X_30D_CALENDAR_BLOCKS": {k: int(blocks_sym_30d_by_fold[k]) for k in folds_all},
        "D10_CROSS_SYMBOL_SYNC_30D_CALENDAR_BLOCKS": {k: int(blocks_sync_30d_by_fold[k]) for k in folds_all},
    }

    z_power = inv_norm_cdf(power_target)
    continuous_g3_curves: List[Dict[str, Any]] = []
    binary_and_auc_curves: List[Dict[str, Any]] = []

    # Index by (m, sig, icc) and (m, pi, icc) to also emit conservative 3-scheme max-MDE envelope
    cont_by_scenario: Dict[Tuple[int, float, float], List[Dict[str, Any]]] = {}
    bin_by_scenario: Dict[Tuple[int, float, float], List[Dict[str, Any]]] = {}

    for scheme_name, fold_blks in scheme_fold_maps.items():
        n_blk_val = sum(int(fold_blks[k]) for k in val_folds)
        min_fold_blk = min(int(fold_blks[k]) for k in folds_all)
        min_val_blk = min(int(fold_blks[k]) for k in val_folds)
        b_val = float(n_bars_val_4yr) / max(float(n_blk_val), 1.0)

        for m in m_slots_grid:
            z_alpha = inv_norm_cdf(1.0 - float(alpha_family) / float(m))
            z_sum = z_alpha + z_power

            for sig in sigma_atr60_grid:
                se_blk = float(sig) / math.sqrt(max(n_blk_val, 1))
                mde_rej_blk = z_sum * se_blk
                mde_gate_blk = max(mde_rej_blk, 0.050 + z_power * se_blk)
                for icc in icc_grid:
                    deff = 1.0 + max(0.0, b_val - 1.0) * float(icc)
                    n_eff = float(n_bars_val_4yr) / deff
                    se_icc = float(sig) / math.sqrt(max(n_eff, 1.0))
                    mde_rej_icc = z_sum * se_icc
                    mde_gate_icc = max(mde_rej_icc, 0.050 + z_power * se_icc)

                    step_rej = evaluate_step_up_tiers(
                        se=se_icc, z_alpha=z_alpha, delta_gate=0.050, power_target=power_target, require_substantive_point_gate=False
                    )
                    step_gate = evaluate_step_up_tiers(
                        se=se_icc, z_alpha=z_alpha, delta_gate=0.050, power_target=power_target, require_substantive_point_gate=True
                    )
                    rec_c = {
                        "block_scheme": scheme_name,
                        "m_family_slots": int(m),
                        "sigma_atr60_assumed": round(float(sig), 4),
                        "icc_assumed": round(float(icc), 4),
                        "z_one_sided_bonferroni": round(z_alpha, 8),
                        "z_power_80": round(z_power, 8),
                        "val_4yr_blocks": int(n_blk_val),
                        "min_fold_blocks": int(min_fold_blk),
                        "min_val_fold_blocks": int(min_val_blk),
                        "avg_bars_per_block_val_4yr": round(b_val, 4),
                        "val_4yr_n_eff_clustered": round(n_eff, 4),
                        "block_conservative_se_atr60": round(se_blk, 8),
                        "block_conservative_mde_reject_zero_atr60": round(mde_rej_blk, 8),
                        "block_conservative_mde_reach_g3_0p05_gate_atr60": round(mde_gate_blk, 8),
                        "clustered_se_atr60": round(se_icc, 8),
                        "clustered_mde_reject_zero_atr60": round(mde_rej_icc, 8),
                        "clustered_mde_reach_g3_0p05_gate_atr60": round(mde_gate_icc, 8),
                        "step_up_reject_zero_0p25d_to_3p00d": step_rej,
                        "step_up_full_g3_gate_0p25d_to_3p00d": step_gate,
                    }
                    continuous_g3_curves.append(rec_c)
                    cont_by_scenario.setdefault((int(m), round(float(sig), 4), round(float(icc), 4)), []).append(rec_c)

            for pi in pi_grid:
                p = float(pi)
                n_pos_blk = max(1.0, float(n_blk_val) * p)
                n_neg_blk = max(1.0, float(n_blk_val) * (1.0 - p))
                se_auc_blk = math.sqrt((1.0 / (12.0 * n_pos_blk)) + (1.0 / (12.0 * n_neg_blk)))
                mde_auc_rej_blk = z_sum * se_auc_blk
                mde_auc_gate_blk = max(mde_auc_rej_blk, 0.010 + z_power * se_auc_blk)
                min_val_bars = min(int(n_eligible_bars_by_fold[k]) for k in val_folds)

                for icc in icc_grid:
                    deff = 1.0 + max(0.0, b_val - 1.0) * float(icc)
                    n_eff = float(n_bars_val_4yr) / deff
                    se_prop_icc = math.sqrt(p * (1.0 - p) / max(n_eff, 1.0))
                    se_auc_icc = math.sqrt(
                        (1.0 / (12.0 * max(1.0, n_eff * p))) + (1.0 / (12.0 * max(1.0, n_eff * (1.0 - p))))
                    )
                    mde_auc_rej_icc = z_sum * se_auc_icc
                    mde_auc_gate_icc = max(mde_auc_rej_icc, 0.010 + z_power * se_auc_icc)

                    step_auc_rej = evaluate_step_up_tiers(
                        se=se_auc_icc, z_alpha=z_alpha, delta_gate=0.010, power_target=power_target, require_substantive_point_gate=False
                    )
                    step_auc_gate = evaluate_step_up_tiers(
                        se=se_auc_icc, z_alpha=z_alpha, delta_gate=0.010, power_target=power_target, require_substantive_point_gate=True
                    )
                    rec_b = {
                        "block_scheme": scheme_name,
                        "m_family_slots": int(m),
                        "assumed_base_rate_pi": round(p, 4),
                        "icc_assumed": round(float(icc), 4),
                        "val_4yr_blocks": int(n_blk_val),
                        "val_4yr_n_eff_clustered": round(n_eff, 4),
                        "block_conservative_mde_delta_auc_reject_zero": round(mde_auc_rej_blk, 8),
                        "block_conservative_mde_delta_auc_reach_g1_0p01": round(mde_auc_gate_blk, 8),
                        "clustered_se_delta_auc": round(se_auc_icc, 8),
                        "clustered_mde_proportion_diff_reject_zero": round(z_sum * se_prop_icc, 8),
                        "clustered_mde_delta_auc_reject_zero": round(mde_auc_rej_icc, 8),
                        "clustered_mde_delta_auc_reach_g1_0p01": round(mde_auc_gate_icc, 8),
                        "min_val_fold_expected_rare_blocks": round(min_val_blk * min(p, 1.0 - p), 4),
                        "min_val_fold_expected_rare_bars": round(min_val_bars * min(p, 1.0 - p), 4),
                        "step_up_reject_zero_0p25d_to_3p00d": step_auc_rej,
                        "step_up_full_g1_gate_0p25d_to_3p00d": step_auc_gate,
                    }
                    binary_and_auc_curves.append(rec_b)
                    bin_by_scenario.setdefault((int(m), round(p, 4), round(float(icc), 4)), []).append(rec_b)

    conservative_3scheme_continuous: List[Dict[str, Any]] = []
    for (m, sig, icc), recs in sorted(cont_by_scenario.items()):
        worst = max(recs, key=lambda r: float(r["clustered_mde_reach_g3_0p05_gate_atr60"]))
        conservative_3scheme_continuous.append(
            {
                "m_family_slots": m,
                "sigma_atr60_assumed": sig,
                "icc_assumed": icc,
                "binding_conservative_scheme": worst["block_scheme"],
                "conservative_clustered_mde_reject_zero_atr60": worst["clustered_mde_reject_zero_atr60"],
                "conservative_clustered_mde_reach_g3_0p05_gate_atr60": worst["clustered_mde_reach_g3_0p05_gate_atr60"],
                "conservative_block_mde_reach_g3_0p05_gate_atr60": max(
                    float(r["block_conservative_mde_reach_g3_0p05_gate_atr60"]) for r in recs
                ),
                "step_up_full_g3_gate": worst["step_up_full_g3_gate_0p25d_to_3p00d"],
            }
        )

    conservative_3scheme_binary: List[Dict[str, Any]] = []
    for (m, pi, icc), recs in sorted(bin_by_scenario.items()):
        worst = max(recs, key=lambda r: float(r["clustered_mde_delta_auc_reach_g1_0p01"]))
        conservative_3scheme_binary.append(
            {
                "m_family_slots": m,
                "assumed_base_rate_pi": pi,
                "icc_assumed": icc,
                "binding_conservative_scheme": worst["block_scheme"],
                "conservative_clustered_mde_delta_auc_reject_zero": worst["clustered_mde_delta_auc_reject_zero"],
                "conservative_clustered_mde_delta_auc_reach_g1_0p01": worst["clustered_mde_delta_auc_reach_g1_0p01"],
                "conservative_block_mde_delta_auc_reach_g1_0p01": max(
                    float(r["block_conservative_mde_delta_auc_reach_g1_0p01"]) for r in recs
                ),
                "step_up_full_g1_gate": worst["step_up_full_g1_gate_0p25d_to_3p00d"],
            }
        )

    # Evaluate D1.2 §3.4 deterministic capacity gates and explicit BLIND_STOP / HOLD rulings
    tot_32_anchor = sum(int(blocks_32_anchor_by_fold[k]) for k in folds_all)
    tot_32_interior = sum(int(blocks_32_strict_interior_by_fold[k]) for k in folds_all)
    min_fold_bars = min(int(n_eligible_bars_by_fold[k]) for k in folds_all)
    min_fold_32_anchor = min(int(blocks_32_anchor_by_fold[k]) for k in folds_all)
    min_fold_32_interior = min(int(blocks_32_strict_interior_by_fold[k]) for k in folds_all)
    min_fold_sym_30d = min(int(blocks_sym_30d_by_fold[k]) for k in folds_all)
    min_fold_sync_30d = min(int(blocks_sync_30d_by_fold[k]) for k in folds_all)
    max_val_fold_sync_30d = max(int(blocks_sync_30d_by_fold[k]) for k in val_folds)
    tot_sync_30d = sum(int(blocks_sync_30d_by_fold[k]) for k in folds_all)

    single_sym_max_total_blocks = max(int(v["blocks_32_total"]) for v in per_symbol_summary.values())
    single_sym_max_val_fold_blocks = max(int(v["max_val_fold_blocks_32"]) for v in per_symbol_summary.values())
    symbols_missing_some_fold = sorted(
        s for s, v in per_symbol_summary.items() if int(v["min_fold_eligible_bars"]) < 500
    )

    pooled_u_clears_gates = bool(
        min_fold_bars >= 500
        and min_fold_32_anchor >= 100
        and min_fold_32_interior >= 100
        and tot_32_anchor >= 1000
        and tot_32_interior >= 1000
    )

    gate_evaluations = {
        "pooled_d10_u60m_primary_branch": {
            "meets_500_events_per_fold": bool(min_fold_bars >= 500),
            "min_fold_eligible_bars": int(min_fold_bars),
            "meets_100_independent_32bar_blocks_per_fold_anchor": bool(min_fold_32_anchor >= 100),
            "min_fold_32bar_blocks_anchor": int(min_fold_32_anchor),
            "meets_100_independent_32bar_blocks_per_fold_strict_interior": bool(min_fold_32_interior >= 100),
            "min_fold_32bar_blocks_strict_interior": int(min_fold_32_interior),
            "meets_100_symbol_x_30d_blocks_per_fold": bool(min_fold_sym_30d >= 100),
            "min_fold_symbol_x_30d_blocks": int(min_fold_sym_30d),
            "meets_u_1000_total_32bar_blocks": bool(tot_32_anchor >= 1000 and tot_32_interior >= 1000),
            "total_32bar_blocks_anchor": int(tot_32_anchor),
            "total_32bar_blocks_strict_interior": int(tot_32_interior),
            "clears_u20_ev10_ev16_blind_capacity_gates": pooled_u_clears_gates,
            "ruling": "PASS_BLIND_CAPACITY_FOR_POOLED_D10_U20_EV10_16" if pooled_u_clears_gates else "BLIND_STOP_HOLD",
        },
        "subbranch_blind_stops_and_scientific_holds": [
            {
                "subbranch_id": "SUBBRANCH_01_SINGLE_YEAR_CROSS_SYMBOL_SYNC_30D_STANDALONE_GROUP_GATE",
                "deterministic_upper_bound": {
                    "min_annual_fold_sync_30d_blocks": int(min_fold_sync_30d),
                    "max_annual_val_fold_sync_30d_blocks": int(max_val_fold_sync_30d),
                    "total_8yr_sync_30d_blocks": int(tot_sync_30d),
                    "required_d12_sec3_4_groups_per_fold": 100,
                },
                "below_sec3_4_gate": bool(max_val_fold_sync_30d < 100),
                "action": "BLIND_STOP",
                "scientific_status": "HOLD",
                "reason": (
                    "A 365/366-day calendar year contains at most 12-13 non-overlapping 30d synchronous calendar blocks "
                    "(< 100 groups/fold gate, and ~49 across 4 validation years < 100). Any sub-branch demanding >=100 "
                    "pure cross-symbol synchronous 30d blocks inside a single annual fold is deterministically impossible "
                    "(BLIND_STOP / HOLD); cross-symbol sync 30d is usable only as one of the 3 pooled 4-year conservative "
                    "bootstrap resampling schemes alongside 32-bar blocks / natural waves and symbol x 30d blocks."
                ),
            },
            {
                "subbranch_id": "SUBBRANCH_02_UNPOOLED_SINGLE_SYMBOL_STANDALONE_U60M",
                "deterministic_upper_bound": {
                    "max_single_symbol_total_32bar_blocks": int(single_sym_max_total_blocks),
                    "required_u_total_blocks": 1000,
                    "max_single_symbol_annual_val_fold_32bar_blocks": int(single_sym_max_val_fold_blocks),
                    "required_groups_per_fold": 100,
                    "late_listed_symbols_below_500_bars_in_early_folds": symbols_missing_some_fold,
                },
                "below_sec3_4_gate": bool(single_sym_max_total_blocks < 1000 or single_sym_max_val_fold_blocks < 100),
                "action": "BLIND_STOP",
                "scientific_status": "HOLD",
                "reason": (
                    "No single D10 symbol individually reaches >=100 non-overlapping 32-bar blocks per annual fold "
                    "or >=1,000 total U blocks, and late-listed symbols (CZCE.SA, DCE.lh, INE.sc, SHFE.sp) lack >=500 "
                    "bars in early folds. Standalone per-symbol promotion is BLIND_STOP / HOLD; U20 and EV10-16 must evaluate "
                    "on pooled D10 with leave-top-1-symbol >=60% retention check."
                ),
            },
            {
                "subbranch_id": "SUBBRANCH_03_LAYER1_60M_LONG_MA600_SUBDOMAIN",
                "deterministic_upper_bound": {
                    "d10_60m_hold_subdomains_lt_60pct": list(d10_layer1_hold_subdomains),
                    "required_coverage_threshold_pct": 60.0,
                },
                "below_sec3_4_gate": len(d10_layer1_hold_subdomains) > 0,
                "action": "BLIND_STOP_STANDALONE_MA600_LAYER",
                "scientific_status": "HOLD",
                "reason": (
                    "Own-contract 60m MA600 / dMA600 coverage is < 60% across D10 (~50.9%) due to 600-bar own-contract "
                    "warmup exceeding typical 3-4 month main-contract roll duration. Flagged HOLD per D1.2 §4 EV01 & §10.5; "
                    "retained in U mother pool via explicit missingness mask with 0 deletions and 0 fake-zero imputations."
                ),
            },
            {
                "subbranch_id": "SUBBRANCH_04_LAYER2_E01_E02_18_LEGACY_CACHE_SLOTS",
                "deterministic_upper_bound": {
                    "n_preserved_hold_slots": int(n_e01_layer2_hold_slots),
                    "u_pool_backfill_forbidden": True,
                },
                "below_sec3_4_gate": True,
                "action": "PRESERVE_EXISTING_HOLD",
                "scientific_status": "HOLD",
                "reason": "All 18 E01/E02 Layer-2 w128 cache & W-column <60% HOLD slots are preserved verbatim without U-pool backfill.",
            },
            {
                "subbranch_id": "SUBBRANCH_05_EXTREME_RARE_EVENT_SCENARIO_PI_LE_0P05_BLOCK_LEVEL",
                "deterministic_upper_bound": {
                    "min_fold_expected_rare_32bar_blocks_at_pi_0p05": round(min_fold_32_anchor * 0.05, 4),
                    "min_fold_expected_rare_bars_at_pi_0p05": round(min_fold_bars * 0.05, 4),
                    "required_rare_class_per_fold": 100,
                },
                "below_sec3_4_gate": bool(min_fold_32_anchor * 0.05 < 100.0),
                "action": "CONDITIONAL_PRECHECK_GATE",
                "scientific_status": "HOLD_IF_TRAIN_BASE_RATE_PI_LE_0P05_AT_WAVE_LEVEL",
                "reason": (
                    "At assumed S scenario pi=0.05, bar-level expected rare count per fold clears >=100 (~680+), "
                    "but block-level expected rare 32-bar blocks per annual fold is ~21-24 < 100 (requiring pi >= ~0.24 "
                    "for >=100 rare blocks/yr, or >=100 rare events across >=100 total blocks). Downstream science cards "
                    "must verify real train-only (<=2019) base rate in their own P0/P1 precheck before unblinding."
                ),
            },
        ],
    }

    return {
        "schema_version": "EV01_01C_DETECTABLE_EFFECT_V1",
        "epistemic_tag": "ASSUMED_SCENARIO_ONLY_NO_REAL_Y_READ",
        "real_y_used": False,
        "formal_power_claimed": False,
        "symbol_scope": list(DOMESTIC_ALLOWED_10),
        "timeframe": "60m",
        "grid_parameters": {
            "alpha_family": alpha_family,
            "power_target": power_target,
            "m_family_slots_grid": [int(x) for x in m_slots_grid],
            "binary_event_rate_pi_grid": [round(float(x), 4) for x in pi_grid],
            "intra_block_icc_grid": [round(float(x), 4) for x in icc_grid],
            "continuous_sigma_atr60_grid": [round(float(x), 4) for x in sigma_atr60_grid],
            "step_up_delta_multipliers": [round(float(x), 2) for x in STEP_UP_DELTA_MULTIPLIERS],
        },
        "blind_capacity_inputs": {
            "n_eligible_bars_total": int(n_bars_total),
            "n_eligible_bars_val_4yr": int(n_bars_val_4yr),
            "n_eligible_bars_by_fold": {k: int(n_eligible_bars_by_fold[k]) for k in folds_all},
            "d10_32bar_blocks_anchor_total": int(tot_32_anchor),
            "d10_32bar_blocks_anchor_by_fold": {k: int(blocks_32_anchor_by_fold[k]) for k in folds_all},
            "d10_32bar_blocks_strict_interior_total": int(tot_32_interior),
            "d10_32bar_blocks_strict_interior_by_fold": {k: int(blocks_32_strict_interior_by_fold[k]) for k in folds_all},
            "d10_symbol_x_30d_blocks_total": sum(int(blocks_sym_30d_by_fold[k]) for k in folds_all),
            "d10_symbol_x_30d_blocks_by_fold": {k: int(blocks_sym_30d_by_fold[k]) for k in folds_all},
            "d10_cross_symbol_sync_30d_blocks_total": int(tot_sync_30d),
            "d10_cross_symbol_sync_30d_blocks_by_fold": {k: int(blocks_sync_30d_by_fold[k]) for k in folds_all},
        },
        "d12_sec3_4_capacity_gates_and_blind_stops": gate_evaluations,
        "conservative_3scheme_envelope_continuous_g3": conservative_3scheme_continuous,
        "conservative_3scheme_envelope_binary_g1": conservative_3scheme_binary,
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
    """Static roundtrip friction (0t/1t/2t) normalized by causal ATR60(t) for a single D10 symbol.
    Byte-for-byte formula-compatible with 01b CZCE.OI cost envelope. ZERO future prices read.
    """
    canon = guard_d10_symbol(symbol)
    tk = float(tick)
    fi = float(fee_intraday_ticks)
    fo = float(fee_overnight_ticks)
    fb = float(fee_buffer_mult)
    if tk <= 0.0 or fi <= 0.0 or fo <= 0.0 or fb < 1.0:
        raise EV01Reject("INVALID_STATIC_COST_SPEC", f"symbol={canon}, tick={tk}, fi={fi}, fo={fo}, fb={fb}")

    fee_t = max(fi, fo)
    c0_buf = (fee_t * fb + 0.0) * tk
    c1_buf = (fee_t * fb + 1.0) * tk
    c2_buf = (fee_t * fb + 2.0) * tk
    c0_raw = fee_t * tk
    c1_raw = (fee_t + 1.0) * tk
    c2_raw = (fee_t + 2.0) * tk
    if not (0.0 < c0_buf < c1_buf < c2_buf and 0.0 < c0_raw < c1_raw < c2_raw):
        raise EV01Reject("COST_NON_MONOTONIC", f"{canon}: {c0_buf}, {c1_buf}, {c2_buf}")

    all_a60: List[float] = []
    by_year_out: Dict[str, Any] = {}
    for yr in sorted(atr60_by_year.keys()):
        vals = [float(x) for x in atr60_by_year[yr]]
        if not vals:
            continue
        for x in vals:
            if not (math.isfinite(x) and x > 0.0):
                raise EV01Reject("NONPOS_ATR60_IN_COST_ENVELOPE", f"{canon}:{yr}:{x}")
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
        "symbol": canon,
        "timeframe": "60m",
        "future_prices_used": False,
        "static_cost_constants": {
            "tick": tk,
            "fee_intraday_ticks": fi,
            "fee_overnight_ticks": fo,
            "fee_max_conservative_ticks": fee_t,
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


def compute_d10_pooled_cost_envelope(
    *,
    specs_by_symbol: Dict[str, Dict[str, float]],
    atr60_by_symbol_year: Dict[str, Dict[str, Sequence[float]]],
    fee_buffer_mult: float = 1.03,
) -> Dict[str, Any]:
    """Compute all 10 D10 symbol cost envelopes + D10 pooled dimensionless cost/ATR60(t) envelope."""
    if tuple(sorted(specs_by_symbol.keys())) != DOMESTIC_ALLOWED_10:
        raise EV01Reject("INCOMPLETE_D10_COST_SPECS", str(sorted(specs_by_symbol.keys())))

    by_symbol_docs: Dict[str, Any] = {}
    pooled_r0_by_yr: Dict[str, List[float]] = {str(y): [] for y in range(2016, 2024)}
    pooled_r1_by_yr: Dict[str, List[float]] = {str(y): [] for y in range(2016, 2024)}
    pooled_r2_by_yr: Dict[str, List[float]] = {str(y): [] for y in range(2016, 2024)}
    pooled_ticks_by_yr: Dict[str, List[float]] = {str(y): [] for y in range(2016, 2024)}

    for sym in DOMESTIC_ALLOWED_10:
        sp = specs_by_symbol[sym]
        sym_doc = compute_cost_envelope_from_atr60(
            symbol=sym,
            tick=float(sp["tick"]),
            fee_intraday_ticks=float(sp["fee_intraday_ticks"]),
            fee_overnight_ticks=float(sp["fee_overnight_ticks"]),
            fee_buffer_mult=fee_buffer_mult,
            atr60_by_year=atr60_by_symbol_year[sym],
        )
        by_symbol_docs[sym] = sym_doc
        tk = float(sp["tick"])
        fee_t = max(float(sp["fee_intraday_ticks"]), float(sp["fee_overnight_ticks"]))
        c0 = (fee_t * float(fee_buffer_mult) + 0.0) * tk
        c1 = (fee_t * float(fee_buffer_mult) + 1.0) * tk
        c2 = (fee_t * float(fee_buffer_mult) + 2.0) * tk
        for yr, vals in atr60_by_symbol_year[sym].items():
            for x in vals:
                ax = float(x)
                pooled_r0_by_yr[yr].append(c0 / ax)
                pooled_r1_by_yr[yr].append(c1 / ax)
                pooled_r2_by_yr[yr].append(c2 / ax)
                pooled_ticks_by_yr[yr].append(ax / tk)

    pooled_by_year_out: Dict[str, Any] = {}
    all_r0: List[float] = []
    all_r1: List[float] = []
    all_r2: List[float] = []
    all_tks: List[float] = []

    for yr in sorted(pooled_r1_by_yr.keys()):
        r0 = sorted(pooled_r0_by_yr[yr])
        r1 = sorted(pooled_r1_by_yr[yr])
        r2 = sorted(pooled_r2_by_yr[yr])
        tks = sorted(pooled_ticks_by_yr[yr])
        n_y = len(r1)
        if n_y == 0:
            continue
        all_r0.extend(r0)
        all_r1.extend(r1)
        all_r2.extend(r2)
        all_tks.extend(tks)
        pooled_by_year_out[yr] = {
            "n_eligible_bars": n_y,
            "atr60_in_ticks_quantiles": deterministic_quantiles(tks),
            "cost_0t_over_atr60": deterministic_quantiles(r0),
            "cost_1t_over_atr60": deterministic_quantiles(r1),
            "cost_2t_over_atr60": deterministic_quantiles(r2),
            "share_1t_ge_0p25_atr60": round(sum(1 for v in r1 if v >= 0.25) / n_y, 6),
            "share_1t_ge_0p50_atr60": round(sum(1 for v in r1 if v >= 0.50) / n_y, 6),
            "share_2t_ge_0p50_atr60": round(sum(1 for v in r2 if v >= 0.50) / n_y, 6),
            "share_2t_ge_1p00_atr60": round(sum(1 for v in r2 if v >= 1.00) / n_y, 6),
        }

    all_r0.sort()
    all_r1.sort()
    all_r2.sort()
    all_tks.sort()
    n_all = len(all_r1)
    return {
        "schema_version": "EV01_01C_D10_COST_ENVELOPE_V1",
        "symbols": list(DOMESTIC_ALLOWED_10),
        "timeframe": "60m",
        "future_prices_used": False,
        "fee_buffer_mult": float(fee_buffer_mult),
        "all_10_symbols_strict_monotonic_0t_lt_1t_lt_2t": all(
            bool(by_symbol_docs[s]["static_cost_constants"]["strict_monotonic_0t_lt_1t_lt_2t"]) for s in DOMESTIC_ALLOWED_10
        ),
        "d10_pooled_2016_2023": {
            "n_eligible_bars": n_all,
            "atr60_in_ticks_quantiles": deterministic_quantiles(all_tks),
            "cost_0t_over_atr60": deterministic_quantiles(all_r0),
            "cost_1t_over_atr60": deterministic_quantiles(all_r1),
            "cost_2t_over_atr60": deterministic_quantiles(all_r2),
            "share_1t_ge_0p25_atr60": round(sum(1 for v in all_r1 if v >= 0.25) / n_all, 6),
            "share_1t_ge_0p50_atr60": round(sum(1 for v in all_r1 if v >= 0.50) / n_all, 6),
            "share_1t_ge_1p00_atr60": round(sum(1 for v in all_r1 if v >= 1.00) / n_all, 6),
            "share_2t_ge_0p25_atr60": round(sum(1 for v in all_r2 if v >= 0.25) / n_all, 6),
            "share_2t_ge_0p50_atr60": round(sum(1 for v in all_r2 if v >= 0.50) / n_all, 6),
            "share_2t_ge_1p00_atr60": round(sum(1 for v in all_r2 if v >= 1.00) / n_all, 6),
        },
        "d10_pooled_by_year": pooled_by_year_out,
        "by_symbol": by_symbol_docs,
    }


def build_synthetic_d10_edge_twins() -> Dict[str, Any]:
    """Deterministic pure-stdlib synthetic twins for the 01c D10 edge reconciliations:
    1) Late-night (01:00/02:30) cross-midnight contract roll switch with zero cross-contract splice;
    2) Late-listed no-night symbol (DCE.lh twin starting 2021, 09:00-15:00 only);
    3) Unclosed in-flight 240m parent AND closed-but-late-published (parent_available_ts > child_close_ts) interception (ADV-01B-RT-02);
    4) Missing ATR240 / MA300 / MA600 subdomain fallback retained in U mother pool with 0 fake-zero.
    """
    # Twin 1: Late-night 02:30 contract roll boundary (INE.sc_SYN_OLD -> INE.sc_SYN_NEW)
    # 2018-08-09 21:00 Shanghai = 1533848400; bars close at 22:00, 23:00, 00:00, 01:00, 02:00, 02:30
    old_o = [450.0 + 0.1 * i for i in range(80)]
    old_h = [x + 1.5 for x in old_o]
    old_l = [x - 0.5 for x in old_o]
    old_c = [x + 0.5 for x in old_o]
    old_cts = [1533500000 + 3600 * (i + 1) for i in range(80)]
    old_inds = compute_causal_indicators_pure(old_o, old_h, old_l, old_c, ["INE.sc_SYN_OLD"] * 80)
    old_mat = compute_isolated_maturity_upper_bounds(74, 74, old_cts)

    new_o = [480.0 + 0.2 * i for i in range(110)]
    new_h = [x + 3.0 for x in new_o]
    new_l = [x - 1.0 for x in new_o]
    new_c = [x + 1.0 for x in new_o]
    new_cts = [1533600000 + 3600 * (i + 1) for i in range(110)]
    new_inds = compute_causal_indicators_pure(new_o, new_h, new_l, new_c, ["INE.sc_SYN_NEW"] * 110)
    new_mat = compute_isolated_maturity_upper_bounds(65, 109, new_cts)

    splice_rej = None
    try:
        compute_causal_indicators_pure([450.0, 480.0], [451.0, 481.0], [449.0, 479.0], [450.5, 480.5], ["SC_OLD", "SC_NEW"])
    except EV01Reject as e:
        splice_rej = e.code

    # Twin 2: Late-listed no-night symbol (DCE.lh_SYN, listed 2021-01-08 09:00 = 1610096400, 4 daytime 60m bars/day)
    lh_base_day = 1610064000  # 2021-01-08 00:00:00 Shanghai
    lh_opens: List[int] = []
    lh_closes: List[int] = []
    for d_i in range(25):  # 25 trading days * 4 daytime 60m bars = 100 bars
        day_ts = lh_base_day + d_i * 86400
        for o_min, c_min in ((540, 600), (600, 690), (690, 870), (870, 900)):
            lh_opens.append(day_ts + o_min * 60)
            lh_closes.append(day_ts + c_min * 60)
    lh_o = [26000.0 + 5.0 * i for i in range(100)]
    lh_h = [x + 50.0 for x in lh_o]
    lh_l = [x - 30.0 for x in lh_o]
    lh_c = [x + 10.0 for x in lh_o]
    lh_inds = compute_causal_indicators_pure(lh_o, lh_h, lh_l, lh_c, ["DCE.lh2109_SYN"] * 100)
    lh_statuses = [
        classify_segment_bar_first_reject(
            open_ts=lh_opens[i],
            close_ts=lh_closes[i],
            prev_close_ts=lh_closes[i - 1] if i > 0 else None,
            dom_start_ts=lh_base_day,
            dom_end_excl=lh_base_day + 30 * 86400,
            bar_idx_strict=i,
            ohlc_valid=lh_inds["ohlc_ok"][i] is not None,
            atr60_val=lh_inds["ATR60"][i],
        )
        for i in range(100)
    ]

    # Twin 3: Unclosed in-flight 240m parent + closed-but-late-published parent_available_ts > child_close_ts (ADV-01B-RT-02)
    p240_open = [1500000000, 1500014400, 1500028800]
    p240_close = [1500014400, 1500028800, 1500043200]
    p240_avail_delayed = [1500014400, 1500029100, 1500043200]  # bar 1 closed at 28800, published 300s late at 29100!
    asof_mid = resolve_asof_parent_240m(
        1500018000, "SHFE.ni_SYN", p240_open, p240_close, ["SHFE.ni_SYN"] * 3
    )
    asof_late_pub = resolve_asof_parent_240m(
        1500028900, "SHFE.ni_SYN", p240_open, p240_close, ["SHFE.ni_SYN"] * 3, parent_available_ts=p240_avail_delayed
    )
    asof_after_pub = resolve_asof_parent_240m(
        1500029100, "SHFE.ni_SYN", p240_open, p240_close, ["SHFE.ni_SYN"] * 3, parent_available_ts=p240_avail_delayed
    )
    lookahead_rej = None
    try:
        resolve_asof_parent_240m(1500018000, "SHFE.ni_SYN", p240_open, p240_close, allow_unclosed_lookahead=True)
    except EV01Reject as e:
        lookahead_rej = e.code
    avail_before_close_rej = None
    try:
        resolve_asof_parent_240m(
            1500018000, "SHFE.ni_SYN", [1500000000], [1500014400], parent_available_ts=[1500014399]
        )
    except EV01Reject as e:
        avail_before_close_rej = e.code

    # Twin 4: ATR60 valid (idx=65 >= 60) while ATR240/MA300/MA600 missing -> retained in U pool, no fake 0.0
    v1_fb = build_v1_vol_features_with_fallback(new_inds["ATR14"][65], new_inds["ATR60"][65], new_inds["ATR240"][65])
    fake_zero_rej = None
    try:
        audit_no_fake_zero_on_missing({**v1_fb, "log_atr60_over_atr240": 0.0})
    except EV01Reject as e:
        fake_zero_rej = e.code
    drop_u_rej = None
    try:
        audit_no_fake_zero_on_missing({**v1_fb, "eligible_in_u_pool": False})
    except EV01Reject as e:
        drop_u_rej = e.code

    return {
        "twin_01_late_night_contract_roll_switch": {
            "outgoing_last_dom_idx": 74,
            "outgoing_h32_within_dom_upper_bound": old_mat["h32_within_dom_window_upper_bound"],
            "incoming_first_dom_idx": 65,
            "incoming_atr60_own_bars_only": round(float(new_inds["ATR60"][65]), 8),  # type: ignore[arg-type]
            "incoming_h32_same_contract_upper_bound": new_mat["h32_same_contract_lt2024_upper_bound"],
            "cross_contract_splice_reject_code": splice_rej,
            "passed": bool(
                old_mat["h32_within_dom_window_upper_bound"] is False
                and new_inds["ATR60"][65] is not None
                and abs(float(new_inds["ATR60"][65]) - 4.0) <= 1e-12
                and new_mat["h32_same_contract_lt2024_upper_bound"] is True
                and splice_rej == "CROSS_CONTRACT_SPLICE"
            ),
        },
        "twin_02_late_listed_no_night_dce_lh": {
            "n_total_bars": len(lh_statuses),
            "n_rej05_own_warmup": sum(1 for s in lh_statuses if s == "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60"),
            "n_eligible_u60": sum(1 for s in lh_statuses if s == "ELIGIBLE_U60_BASE"),
            "all_bars_daytime_0900_to_1500": all(
                540 <= ((ot % 86400) // 60) < 900 and 600 <= ((ct % 86400) // 60) <= 900
                for ot, ct in zip(lh_opens, lh_closes)
            ),
            "passed": bool(
                sum(1 for s in lh_statuses if s == "REJ_05_INSUFFICIENT_OWN_WARMUP_ATR60") == 60
                and sum(1 for s in lh_statuses if s == "ELIGIBLE_U60_BASE") == 40
            ),
        },
        "twin_03_unclosed_and_late_published_240m_parent_asof": {
            "mid_bar_asof": asof_mid,
            "late_published_asof": asof_late_pub,
            "after_publish_asof": asof_after_pub,
            "unclosed_lookahead_reject_code": lookahead_rej,
            "avail_before_close_reject_code": avail_before_close_rej,
            "passed": bool(
                asof_mid["has_closed_parent_240m"] is True
                and asof_mid["parent_idx"] == 0
                and asof_mid["unclosed_current_240m_intercepted"] is True
                and asof_late_pub["has_closed_parent_240m"] is True
                and asof_late_pub["parent_idx"] == 0
                and asof_late_pub["late_published_parent_intercepted"] is True
                and asof_late_pub["intercepted_late_parent_idx"] == 1
                and asof_after_pub["parent_idx"] == 1
                and asof_after_pub["late_published_parent_intercepted"] is False
                and lookahead_rej == "UNCLOSED_PARENT_LOOKAHEAD"
                and avail_before_close_rej == "PARENT_AVAILABLE_BEFORE_CLOSE"
            ),
        },
        "twin_04_missing_atr240_ma300_ma600_subdomain_fallback": {
            "idx": 65,
            "atr60_valid": new_inds["ATR60"][65] is not None,
            "atr240_is_none": new_inds["ATR240"][65] is None,
            "ma300_is_none": new_inds["MA300"][65] is None,
            "ma600_is_none": new_inds["MA600"][65] is None,
            "v1_features": v1_fb,
            "fake_zero_mutation_reject_code": fake_zero_rej,
            "drop_u_mutation_reject_code": drop_u_rej,
            "passed": bool(
                v1_fb["eligible_in_u_pool"] is True
                and v1_fb["mask_atr60"] is True
                and v1_fb["mask_atr240"] is False
                and v1_fb["log_atr60_over_atr240"] is None
                and new_inds["MA300"][65] is None
                and new_inds["MA600"][65] is None
                and v1_fb["fallback_mode"] == "V0_SHORT_WINDOW_FALLBACK"
                and fake_zero_rej == "FAKE_ZERO_ON_MISSING_ATR240"
                and drop_u_rej == "SUBDOMAIN_MISSING_DROPPED_FROM_U_POOL"
            ),
        },
    }
