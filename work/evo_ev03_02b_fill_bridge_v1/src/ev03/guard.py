"""Hardened boundary guards for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Absorbs ALL 6 upstream advisories:
- ADV-CP1-GEM-01 & ADV-02A-RT-02: Raw market Parquet reader enforces BOTH explicit OHLC+clock column
  whitelist AND forbidden outcome-column blacklist (INCLUDING bare no-underscore `label`, `target`,
  `outcome` at schema & request level) + PyArrow `< 1704067200` predicate pushdown.
- ADV-02A-RT-01: Runtime `sys.addaudithook` enforces an EXPLICIT default-deny whitelist inside
  `repo_root` (NO broad `repo_other_allowed` catch-all!). Any unlisted repo open is hard-blocked.
- ADV-02A-RT-05: AST source auditor blocks BOTH static (`import` / `from ... import`) AND dynamic
  (`__import__`, `importlib.import_module`, `builtins.__import__`, `eval`, `exec`) imports of
  forbidden legacy or network modules.
- Strict zero-network enforcement via CPython `sys.addaudithook` without importing `socket`/`urllib`/
  `http`/`requests`.
"""

from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SHANGHAI_UTC_OFFSET_SEC: int = 28800
SHANGHAI_TZ = dt.timezone(dt.timedelta(hours=8))
D_CUTOFF_SHANGHAI_EXCLUSIVE: int = 1704067200  # 2024-01-01 00:00:00+08:00 (right-open)
D_MAX_ALLOWED_CUTOFF_INCLUSIVE: int = D_CUTOFF_SHANGHAI_EXCLUSIVE - 1  # 1704067199
D_CUTOFF_UTC_EXCLUSIVE: int = D_CUTOFF_SHANGHAI_EXCLUSIVE - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS_EXCLUSIVE: int = D_CUTOFF_UTC_EXCLUSIVE * 1_000_000_000  # 1704038400000000000

D_ALLOWED_10: Tuple[str, ...] = (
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
D_ALLOWED_10_SET = frozenset(D_ALLOWED_10)

T5_FORBIDDEN = frozenset({
    "CFFEX.IM",
    "CZCE.SH",
    "GFEX.lc",
    "SHFE.ao",
    "SHFE.br",
})

# ADV-CP1-GEM-01 Lock 1: pure OHLC + clock raw Parquet column whitelist (zero volume/OI per AGENTS.md Rule 3)
ALLOWED_RAW_PARQUET_COLUMNS = frozenset({
    "datetime",
    "open_ts",
    "close_ts",
    "bar_minutes",
    "open",
    "high",
    "low",
    "close",
})

# ADV-CP1-GEM-01 & ADV-02A-RT-02 Lock 2: explicit forbidden outcome/label column blacklist
# Explicitly includes bare no-underscore `label`, `target`, `outcome` (ADV-02A-RT-02).
FORBIDDEN_OUTCOME_EXACT = frozenset({
    "label",
    "target",
    "outcome",
    "d8",
    "d32",
    "touch_order",
    "y_label",
    "y_primary",
    "ret_r",
    "pnl",
    "position_pnl",
    "outcome_end_ts",
    "e1_exit_ts",
    "first_s",
    "first_d",
    "peak_giveback",
    "terminal_r",
    "r_h32",
    "real_reversal_rate",
    "h32_real_reversal_rate",
    "outer_fold_label",
    "val_real_label",
    "future_open",
    "future_high",
    "future_low",
    "future_close",
    "forensic_class_strict",
    "forensic_class_strict_le23",
})

FORBIDDEN_OUTCOME_PREFIXES: Tuple[str, ...] = (
    "fp_",
    "pnl",
    "mfe",
    "mae",
    "y_",
    "net_advance_",
    "future_",
    "outcome_",
    "label_",
    "target_",
)

FORBIDDEN_IMPORT_MODULES = frozenset({
    "e08_backtest",
    "quant_lib",
    "data_adapter",
    "live_monitor",
    "research_ui",
    "test_core_v1",
    "socket",
    "urllib",
    "http",
    "requests",
})

# Dynamic import / execution call sinks audited by ADV-02A-RT-05
FORBIDDEN_DYNAMIC_CALL_NAMES = frozenset({
    "__import__",
    "import_module",
    "eval",
    "exec",
})

# Strictly locked E01 D-only pre-cropped benchmark paths (read ONLY via read_e01_benchmark_parquet_guarded)
APPROVED_E01_BENCHMARK_PATHS = frozenset({
    "work/e01_data_bridge_v1/d_only_cache/w2_endpoint_and_path_index_D_only.parquet",
    "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
})

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    "strategy-research-v2",
    "curated/mt4",
    "/mt4/",
    "research-ui/data_adapter",
    "data_adapter.py",
    "live_monitor",
    "quant_lib",
    "wo_inc01_",
    "local_cache",
    "w2a_sealed",
    "/h20/",
    "h20_",
    "/2024/",
    "/2025/",
    "/2026/",
    "__2024",
    "__2025",
    "__2026",
    "oot_",
    "vault_",
    "cffex_im",
    "cffex.im",
    "gfex_lc",
    "gfex.lc",
    "shfe_ao",
    "shfe.ao",
    "shfe_br",
    "shfe.br",
    "czce_sh",
    "czce.sh",
    "shfe_rb",
    "shfe.rb",
    "shfe_au",
    "shfe.au",
    "shfe_ag",
    "shfe.ag",
    "run_registry",
    "evolution_ledger",
)

NETWORK_AUDIT_EVENTS = frozenset({
    "socket.connect",
    "socket.bind",
    "socket.getaddrinfo",
    "socket.getnameinfo",
    "socket.sendto",
    "socket.sendmsg",
    "urllib.Request",
    "http.client.connect",
    "http.client.send",
})

LEGACY_CORE_V1_STATUS = "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED"
DCE_P_INCIDENT_FOOTNOTE: Dict[str, Any] = {
    "incident_id": "INC-E01-S2-01",
    "symbol": "DCE.p",
    "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
    "legacy_suite_status": LEGACY_CORE_V1_STATUS,
    "setupclass_source": "e08_backtest/core_v1/tests/test_core_v1.py::TestCoreV1Spec17.setUpClass (L53-L64)",
    "ev03_02b_new_post_2023_exposure": 0,
}


class EV03GuardError(PermissionError):
    """Hard boundary violation error with stable machine-readable `.code`."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = str(code)
        self.detail = str(detail)
        super().__init__(f"{self.code}: {self.detail}" if self.detail else self.code)


def canonical_hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def format_wall_clock_iso(wall_clock_ts: int) -> str:
    d_utc = dt.datetime.fromtimestamp(int(wall_clock_ts), tz=dt.timezone.utc)
    return d_utc.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def epoch_shanghai_wall_clock(iso_text: str) -> int:
    text = str(iso_text).strip()
    if not text:
        raise EV03GuardError("CUTOFF_NONE_FORBIDDEN", "Empty data_cutoff string is forbidden")
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = f"{text}T23:59:59+08:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise EV03GuardError("INVALID_CUTOFF_FORMAT", f"Unparseable data_cutoff '{iso_text}': {exc}") from exc
    if parsed.tzinfo is not None:
        parsed_sh = parsed.astimezone(SHANGHAI_TZ)
        naive = parsed_sh.replace(tzinfo=None)
    else:
        naive = parsed
    return int(naive.replace(tzinfo=dt.timezone.utc).timestamp())


def normalize_symbol_code(symbol: str) -> str:
    if not symbol or not isinstance(symbol, str):
        return ""
    clean = symbol.replace("tianqin:", "").replace("KQ.i@", "").replace("KQ.m@", "").strip()
    if clean in D_ALLOWED_10_SET or clean in T5_FORBIDDEN:
        return clean
    m = re.match(r"^([A-Za-z]+\.[A-Za-z]+)\d+$", clean)
    if m:
        return m.group(1)
    return clean


def guard_d10_symbol(symbol: str, context: str = "ev03") -> str:
    """Strictly enforce approved D10 10-symbol whitelist; explicitly reject T5 and non-D10 symbols."""
    if not symbol or not isinstance(symbol, str):
        raise EV03GuardError("EMPTY_SYMBOL_FORBIDDEN", f"[{context}] symbol must be non-empty")
    code = normalize_symbol_code(symbol)
    if code in T5_FORBIDDEN:
        raise EV03GuardError("FORBIDDEN_T5_SYMBOL", f"[{context}] T5 transfer symbol '{symbol}' ({code}) is forbidden")
    if code not in D_ALLOWED_10_SET:
        raise EV03GuardError(
            "SYMBOL_NOT_IN_D10_WHITELIST",
            f"[{context}] symbol '{symbol}' ({code}) is outside approved D10 whitelist",
        )
    return code


def guard_cutoff_shanghai(data_cutoff: Any, context: str = "ev03") -> Tuple[int, str]:
    """Enforce mandatory data_cutoff strictly `< 1704067200` (Shanghai 2024-01-01 00:00:00+08:00 right-open)."""
    if data_cutoff is None:
        raise EV03GuardError(
            "CUTOFF_NONE_FORBIDDEN",
            f"[{context}] data_cutoff=None is forbidden in ev03; must pin < {D_CUTOFF_SHANGHAI_EXCLUSIVE}",
        )
    if isinstance(data_cutoff, bool):
        raise EV03GuardError("INVALID_CUTOFF_TYPE", f"[{context}] bool is not a valid data_cutoff")
    if isinstance(data_cutoff, (int, float)):
        if data_cutoff != data_cutoff or abs(data_cutoff) == float("inf"):
            raise EV03GuardError("INVALID_CUTOFF_VALUE", f"[{context}] non-finite data_cutoff")
        ts = int(data_cutoff)
    elif isinstance(data_cutoff, str):
        if not data_cutoff.strip():
            raise EV03GuardError("CUTOFF_NONE_FORBIDDEN", f"[{context}] empty data_cutoff string is forbidden")
        ts = epoch_shanghai_wall_clock(data_cutoff)
    else:
        raise EV03GuardError("INVALID_CUTOFF_TYPE", f"[{context}] unsupported cutoff type {type(data_cutoff).__name__}")

    if ts <= 0:
        raise EV03GuardError("INVALID_CUTOFF_VALUE", f"[{context}] cutoff_ts={ts} <= 0")
    if ts >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise EV03GuardError(
            "CUTOFF_EXCEEDS_D_CEILING",
            f"[{context}] cutoff_ts={ts} ({format_wall_clock_iso(ts)}) >= {D_CUTOFF_SHANGHAI_EXCLUSIVE}",
        )
    return ts, format_wall_clock_iso(ts)


def _is_forbidden_outcome_column(col_name: str) -> bool:
    low = str(col_name).strip().lower()
    if low in FORBIDDEN_OUTCOME_EXACT:
        return True
    for pref in FORBIDDEN_OUTCOME_PREFIXES:
        if low.startswith(pref):
            return True
    return False


def guard_raw_parquet_columns(
    columns: Sequence[str],
    *,
    file_schema_columns: Optional[Sequence[str]] = None,
    context: str = "raw_parquet_reader",
) -> List[str]:
    """ADV-CP1-GEM-01 + ADV-02A-RT-02 dual-lock column guard:
    1. Reject any column matching the forbidden outcome/label blacklist (including bare `label`,
       `target`, `outcome`) on BOTH requested columns and optional Parquet file schema.
    2. Reject any requested column outside the explicit OHLC+clock whitelist.
    """
    if not columns:
        raise EV03GuardError("EMPTY_COLUMNS_FORBIDDEN", f"[{context}] columns list must be non-empty")
    if file_schema_columns is not None:
        for sc in file_schema_columns:
            if _is_forbidden_outcome_column(sc):
                raise EV03GuardError(
                    "FORBIDDEN_OUTCOME_COLUMN",
                    f"[{context}] file schema contains forbidden outcome/label column '{sc}'",
                )
    out: List[str] = []
    for c in columns:
        cname = str(c).strip()
        if _is_forbidden_outcome_column(cname):
            raise EV03GuardError(
                "FORBIDDEN_OUTCOME_COLUMN",
                f"[{context}] requested forbidden outcome/label column '{cname}'",
            )
        if cname not in ALLOWED_RAW_PARQUET_COLUMNS:
            raise EV03GuardError(
                "UNWHITELISTED_RAW_COLUMN",
                f"[{context}] column '{cname}' not in ALLOWED_RAW_PARQUET_COLUMNS",
            )
        out.append(cname)
    return out


class InputManifestGuard:
    """Default-deny path guard requiring every market/benchmark path to be explicitly registered."""

    def __init__(
        self,
        allowed_market_rel_paths: Iterable[str],
        *,
        allowed_e01_benchmark_rel_paths: Iterable[str] = (),
        allowed_static_rel_paths: Iterable[str] = (),
        repo_root: str = "",
    ) -> None:
        self.repo_root = os.path.realpath(repo_root) if repo_root else ""
        self.allowed_market_rel_paths: Set[str] = set()
        self.allowed_e01_benchmark_rel_paths: Set[str] = set()
        self.allowed_static_rel_paths: Set[str] = set()

        for rel in allowed_market_rel_paths:
            norm = self._normalize_rel(rel)
            self._check_path_safety(norm, check_manifest=False, allow_e01_benchmark=False)
            self.allowed_market_rel_paths.add(norm)

        for rel in allowed_e01_benchmark_rel_paths:
            norm = self._normalize_rel(rel)
            if norm not in APPROVED_E01_BENCHMARK_PATHS:
                raise EV03GuardError("UNAPPROVED_E01_BENCHMARK_PATH", norm)
            self.allowed_e01_benchmark_rel_paths.add(norm)

        for rel in allowed_static_rel_paths:
            norm = self._normalize_rel(rel)
            self._check_path_safety(norm, check_manifest=False, allow_e01_benchmark=False)
            self.allowed_static_rel_paths.add(norm)

    @classmethod
    def from_manifest_json(cls, manifest_path: str, repo_root: str) -> "InputManifestGuard":
        with open(manifest_path, "rb") as f:
            doc = json.loads(f.read().decode("utf-8"))
        market_paths: List[str] = []
        for key in (
            "d10_contract_primary_parquets",
            "d10_contract_sub5m_parquets",
            "d10_calendar_manifests",
        ):
            for item in doc.get(key, []):
                sp = item.get("source_path")
                if sp:
                    market_paths.append(str(sp))
        e01_paths: List[str] = []
        for item in doc.get("e01_readonly_benchmark_parquets", []):
            sp = item.get("source_path")
            if sp:
                e01_paths.append(str(sp))
        static_paths: List[str] = []
        sc = doc.get("static_cost_table_input") or {}
        if sc.get("source_path"):
            static_paths.append(str(sc["source_path"]))
        for item in doc.get("upstream_readonly_fingerprints", []):
            sp = item.get("source_path")
            if sp:
                static_paths.append(str(sp))
        return cls(
            market_paths,
            allowed_e01_benchmark_rel_paths=e01_paths,
            allowed_static_rel_paths=static_paths,
            repo_root=repo_root,
        )

    @staticmethod
    def _normalize_rel(rel_path: str) -> str:
        raw = str(rel_path).strip().replace("\\", "/")
        while raw.startswith("./"):
            raw = raw[2:]
        return raw

    def _check_path_safety(
        self,
        rel_path: str,
        *,
        check_manifest: bool = True,
        allow_e01_benchmark: bool = False,
    ) -> str:
        raw = str(rel_path).strip().replace("\\", "/")
        if not raw:
            raise EV03GuardError("EMPTY_PATH_FORBIDDEN", "Empty input path")
        if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
            raise EV03GuardError("ABSOLUTE_PATH_FORBIDDEN", f"Path must be repo-relative, got '{raw}'")
        parts = [p for p in raw.split("/") if p]
        if any(p == ".." for p in parts):
            raise EV03GuardError("PATH_TRAVERSAL_FORBIDDEN", f"Path traversal '..' forbidden: '{raw}'")
        norm = "/".join(parts)
        low = norm.lower()
        if not (allow_e01_benchmark and norm in APPROVED_E01_BENCHMARK_PATHS):
            for tok in FORBIDDEN_PATH_TOKENS:
                if tok in low:
                    raise EV03GuardError("FORBIDDEN_DOMAIN_PATH", f"Path '{norm}' matches forbidden token '{tok}'")
            if "d_only_cache" in low or "w2b_v2" in low or "strict_outcomes" in low:
                raise EV03GuardError("FORBIDDEN_DOMAIN_PATH", f"Path '{norm}' forbidden in raw market reader")
        if check_manifest:
            if allow_e01_benchmark:
                if norm not in self.allowed_e01_benchmark_rel_paths:
                    raise EV03GuardError("UNREGISTERED_BENCHMARK_PATH", f"Path '{norm}' not registered")
            else:
                if norm not in self.allowed_market_rel_paths and norm not in self.allowed_static_rel_paths:
                    raise EV03GuardError("UNREGISTERED_INPUT_PATH", f"Path '{norm}' not registered in InputManifestGuard")
        if self.repo_root and check_manifest:
            full = os.path.join(self.repo_root, norm)
            if os.path.islink(full):
                raise EV03GuardError("SYMLINK_FORBIDDEN", f"Symlink forbidden: '{norm}'")
            real_full = os.path.realpath(full)
            if not (real_full == self.repo_root or real_full.startswith(self.repo_root + os.sep)):
                raise EV03GuardError("SYMLINK_ESCAPE_FORBIDDEN", f"Resolved path escapes repo root: '{norm}'")
        return norm

    def assert_allowed_market(self, rel_path: str, *, symbol: Optional[str] = None) -> str:
        norm = self._check_path_safety(rel_path, check_manifest=True, allow_e01_benchmark=False)
        if norm not in self.allowed_market_rel_paths:
            raise EV03GuardError("UNREGISTERED_MARKET_PATH", f"Path '{norm}' not registered in market allowlist")
        if symbol is not None:
            code = guard_d10_symbol(symbol, context="InputManifestGuard")
            sym_us = code.replace(".", "_")
            if norm.startswith("market-data/") and sym_us not in norm:
                raise EV03GuardError(
                    "SYMBOL_PATH_MISMATCH",
                    f"Requested symbol '{code}' does not match path '{norm}'",
                )
        return norm

    def assert_allowed_e01_benchmark(self, rel_path: str) -> str:
        return self._check_path_safety(rel_path, check_manifest=True, allow_e01_benchmark=True)


def _infer_parquet_time_unit_footer_only(pq_file: Any, time_col: str) -> Tuple[str, int, int]:
    md = pq_file.metadata
    num_rows = int(md.num_rows)
    if num_rows == 0 or md.num_row_groups == 0:
        return "EMPTY", 1, 0
    names = list(pq_file.schema_arrow.names)
    if time_col not in names:
        raise EV03GuardError("MISSING_TIME_COLUMN", f"Time column '{time_col}' absent from Parquet schema")
    col_idx = names.index(time_col)
    stats = md.row_group(0).column(col_idx).statistics
    if stats is None or stats.min is None:
        raise EV03GuardError("MISSING_FOOTER_STATS", f"Footer statistics absent for '{time_col}'")
    min_val = int(stats.min)
    if abs(min_val) >= 10**15:
        return "TRUE_UTC_NANOSECONDS_INT64", 1_000_000_000, num_rows
    if abs(min_val) >= 10**12:
        return "TRUE_UTC_MICROSECONDS_INT64", 1_000_000, num_rows
    if abs(min_val) >= 10**10:
        return "TRUE_UTC_MILLISECONDS_INT64", 1_000, num_rows
    return "UTC_SECONDS_INT64", 1, num_rows


def read_raw_parquet_guarded(
    repo_root: str,
    rel_path: str,
    symbol: str,
    *,
    data_cutoff: Any,
    manifest_guard: Optional[InputManifestGuard],
    columns: Sequence[str],
    time_col: str = "datetime",
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, List[Any]], Dict[str, Any]]:
    """ADV-CP1-GEM-01 + ADV-02A-RT-02 dual-lock raw Parquet reader with PyArrow `< 1704067200` pushdown."""
    if manifest_guard is None:
        raise EV03GuardError("MANIFEST_GUARD_REQUIRED", "Default-deny InputManifestGuard is mandatory")
    code = guard_d10_symbol(symbol, context="read_raw_parquet_guarded")
    cutoff_sh, cutoff_iso = guard_cutoff_shanghai(data_cutoff, context="read_raw_parquet_guarded")
    norm_rel = manifest_guard.assert_allowed_market(rel_path, symbol=code)
    validated_cols = guard_raw_parquet_columns(columns, context="read_raw_parquet_guarded")
    if time_col not in validated_cols:
        raise EV03GuardError("TIME_COL_NOT_PROJECTED", f"time_col '{time_col}' must be in requested columns")

    full_path = os.path.join(os.path.realpath(repo_root), norm_rel)
    if os.path.islink(full_path):
        raise EV03GuardError("SYMLINK_FORBIDDEN", norm_rel)

    import pyarrow.parquet as pq  # lazy import keeps ev03 stdlib-clean in parent & offline replay

    with open(full_path, "rb") as py_fh:
        pf = pq.ParquetFile(py_fh)
        schema_cols = list(pf.schema_arrow.names)
        guard_raw_parquet_columns(validated_cols, file_schema_columns=schema_cols, context="read_raw_parquet_guarded")
        unit_name, div, footer_rows = _infer_parquet_time_unit_footer_only(pf, time_col)

        cutoff_utc = cutoff_sh - SHANGHAI_UTC_OFFSET_SEC
        hard_utc = D_CUTOFF_UTC_EXCLUSIVE
        if footer_rows == 0:
            empty_cols = {c: [] for c in validated_cols}
            rec = {
                "symbol": code,
                "source_path": norm_rel,
                "time_col": time_col,
                "inferred_ts_encoding": unit_name,
                "columns_projected": list(validated_cols),
                "outcome_columns_projected": [],
                "pushdown_predicate": "EMPTY_FILE",
                "footer_total_rows": 0,
                "rows_materialized": 0,
                "post_2023_rows_materialized": 0,
                "max_ts_shanghai": -1,
                "cutoff_enforced_shanghai": cutoff_sh,
                "cutoff_enforced_iso": cutoff_iso,
                "d_ceiling_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
            }
            if access_log is not None:
                access_log.append(rec)
            return empty_cols, rec

        flt = [
            (time_col, "<", int(hard_utc) * int(div)),
            (time_col, "<=", int(cutoff_utc) * int(div)),
        ]
        py_fh.seek(0)
        tbl = pq.read_table(py_fh, columns=list(validated_cols), filters=flt)

    data = tbl.to_pydict()
    ts_vals = data.get(time_col, [])
    n_rows = len(ts_vals)
    max_ts_sh = -1
    if n_rows > 0:
        raw_max = max(int(v) for v in ts_vals)
        if raw_max >= int(hard_utc) * int(div) or raw_max > int(cutoff_utc) * int(div):
            raise EV03GuardError(
                "PUSHDOWN_CUTOFF_BREACH",
                f"{norm_rel}: materialized max {time_col}={raw_max} violates cutoff {cutoff_sh}",
            )
        max_ts_sh = int(raw_max // int(div)) + SHANGHAI_UTC_OFFSET_SEC
        if max_ts_sh >= D_CUTOFF_SHANGHAI_EXCLUSIVE or max_ts_sh > cutoff_sh:
            raise EV03GuardError(
                "POST_2023_ROW_MATERIALIZED",
                f"{norm_rel}: max_ts_sh={max_ts_sh} violates cutoff {cutoff_sh}",
            )

    rec = {
        "symbol": code,
        "source_path": norm_rel,
        "time_col": time_col,
        "inferred_ts_encoding": unit_name,
        "columns_projected": list(validated_cols),
        "outcome_columns_projected": [],
        "pushdown_predicate": str(flt),
        "footer_total_rows": int(footer_rows),
        "rows_materialized": int(n_rows),
        "post_2023_rows_materialized": 0,
        "max_ts_shanghai": int(max_ts_sh),
        "cutoff_enforced_shanghai": int(cutoff_sh),
        "cutoff_enforced_iso": cutoff_iso,
        "d_ceiling_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
    }
    if code == "DCE.p":
        rec["historical_incident_footnote"] = DCE_P_INCIDENT_FOOTNOTE
    if access_log is not None:
        access_log.append(rec)
    return data, rec


def read_e01_benchmark_parquet_guarded(
    repo_root: str,
    rel_path: str,
    *,
    manifest_guard: InputManifestGuard,
    columns: Sequence[str],
    pool_filter: str = "A2_SB1_MainTF",
    access_log: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, List[Any]], Dict[str, Any]]:
    """Dedicated manifest-locked reader for the 2 sealed E01 D-only A2 benchmark Parquets ONLY."""
    norm_rel = manifest_guard.assert_allowed_e01_benchmark(rel_path)
    full_path = os.path.join(os.path.realpath(repo_root), norm_rel)

    import pyarrow.parquet as pq

    req_cols = list(columns)
    for req_must in ("symbol", "signal_close_ts", "pool"):
        if req_must not in req_cols:
            req_cols.append(req_must)

    flt = [
        ("pool", "==", str(pool_filter)),
        ("signal_close_ts", "<", int(D_CUTOFF_SHANGHAI_EXCLUSIVE)),
    ]
    with open(full_path, "rb") as py_fh:
        pf = pq.ParquetFile(py_fh)
        footer_rows = int(pf.metadata.num_rows)
        py_fh.seek(0)
        tbl = pq.read_table(py_fh, columns=req_cols, filters=flt)

    data = tbl.to_pydict()
    syms = set(str(s) for s in data.get("symbol", []))
    for s in syms:
        guard_d10_symbol(s, context="read_e01_benchmark_parquet_guarded")
    cts = [int(v) for v in data.get("signal_close_ts", [])]
    max_cts = max(cts) if cts else -1
    if max_cts >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        raise EV03GuardError("E01_BENCHMARK_POST_2023_LEAK", f"{norm_rel}: max_cts={max_cts}")

    rec = {
        "source_path": norm_rel,
        "role": "E01_SEALED_D_ONLY_BENCHMARK_RECONCILE",
        "pool_filter": str(pool_filter),
        "pushdown_predicate": str(flt),
        "footer_total_rows": footer_rows,
        "rows_materialized": len(cts),
        "post_2023_rows_materialized": 0,
        "max_signal_close_ts_shanghai": max_cts,
        "symbols_observed": sorted(syms),
        "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_EXCLUSIVE,
    }
    if access_log is not None:
        access_log.append(rec)
    return data, rec


# ---------------------------------------------------------------------------
# Runtime sys.addaudithook Parent + Child Auditor (ADV-02A-RT-01 Hardened!)
# ---------------------------------------------------------------------------

_AUDIT_HOOK_INSTALLED = False
_AUDIT_TLS = threading.local()


class _AuditController:
    """Strict explicit-allowlist CPython runtime auditor (ADV-02A-RT-01: ZERO `repo_other_allowed`)."""

    def __init__(self) -> None:
        self.enabled: bool = False
        self.trace_path: str = ""
        self.role: str = "parent"
        self.repo_root: str = ""
        self.sandbox_root: str = ""
        self.allowed_market_rel_paths: Set[str] = set()
        self.allowed_e01_benchmark_rel_paths: Set[str] = set()
        self.allowed_static_rel_paths: Set[str] = set()
        self.allowed_dir_list_prefixes: Set[str] = set()
        self.block_network: bool = True
        self.memory_events: List[Dict[str, Any]] = []
        self._home_dir: str = os.path.realpath(os.path.expanduser("~"))
        self._py_prefixes: Tuple[str, ...] = tuple(
            sorted(
                {
                    os.path.realpath(p)
                    for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix)
                    if p
                },
                key=len,
                reverse=True,
            )
        )

    def sanitize_target(self, target: str) -> str:
        t = str(target)
        if not t:
            return ""
        repl_pairs: List[Tuple[str, str]] = []
        if self.sandbox_root:
            repl_pairs.append((self.sandbox_root, "<SANDBOX>"))
        if self.repo_root:
            repl_pairs.append((self.repo_root, "<REPO>"))
        for pfx in self._py_prefixes:
            repl_pairs.append((pfx, "<PYTHON_PREFIX>"))
        if self._home_dir:
            repl_pairs.append((self._home_dir, "<HOME>"))
        repl_pairs.sort(key=lambda kv: len(kv[0]), reverse=True)
        out = t
        for raw_p, alias in repl_pairs:
            if raw_p and raw_p in out:
                out = out.replace(raw_p, alias)
        out = re.sub(r"/(?:Users|home)/[^/\s'\"]+", "<HOME>", out)
        return out

    def _emit(self, event: str, raw_target: str, allowed: bool, blocked: bool, reason: str) -> None:
        rec = {
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "role": self.role,
            "event": event,
            "target": self.sanitize_target(raw_target),
            "allowed": bool(allowed),
            "blocked": bool(blocked),
            "reason": reason,
            "ts_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        self.memory_events.append(rec)
        if self.trace_path:
            line = (json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
            fd = os.open(self.trace_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)

    def _classify_repo_path(self, raw_path: str, *, is_dir_list: bool = False) -> Tuple[bool, str]:
        if not raw_path or not isinstance(raw_path, str):
            return True, "non_path_or_fd"
        try:
            abs_p = os.path.abspath(raw_path)
            real_p = os.path.realpath(abs_p)
        except (OSError, ValueError):
            abs_p = raw_path
            real_p = raw_path
        if self.trace_path and real_p == os.path.realpath(self.trace_path):
            return True, "audit_trace_sink"
        for pfx in self._py_prefixes:
            if pfx and (real_p == pfx or real_p.startswith(pfx + os.sep) or abs_p.startswith(pfx + os.sep)):
                return True, "python_runtime_stdlib"
        if self.sandbox_root and (real_p == self.sandbox_root or real_p.startswith(self.sandbox_root + os.sep)):
            return True, "sandbox_internal"

        if self.repo_root and (
            abs_p == self.repo_root
            or abs_p.startswith(self.repo_root + os.sep)
            or real_p == self.repo_root
            or real_p.startswith(self.repo_root + os.sep)
        ):
            base = self.repo_root
            rel = os.path.relpath(abs_p, base).replace("\\", "/")
            if rel.startswith(".."):
                rel = os.path.relpath(real_p, base).replace("\\", "/")
            low = rel.lower()

            # Allow .venv python runtime libraries
            if low == ".venv" or low.startswith(".venv/"):
                return True, "repo_venv_runtime"

            # Explicit directory listing allowlist (default-deny for all other repo dirs!)
            if is_dir_list:
                for blk_dir in ("market-data", "strategy-research-v2", "live_monitor", "quant_lib", "research-ui", "runs"):
                    if low == blk_dir or low.startswith(blk_dir + "/"):
                        return False, f"FORBIDDEN_DIR_LIST:{blk_dir}"
                if rel in self.allowed_dir_list_prefixes or any(
                    rel.startswith(p.rstrip("/") + "/") for p in self.allowed_dir_list_prefixes
                ):
                    return True, "explicit_allowed_dir_list"
                return False, "UNLISTED_REPO_DIR_LIST_DENIED"

            # Explicit E01 D-only benchmark whitelist (checked before generic token scan)
            if rel in self.allowed_e01_benchmark_rel_paths and rel in APPROVED_E01_BENCHMARK_PATHS:
                return True, "manifest_allowed_e01_benchmark_d_only"

            # Explicit static allowlist (cost_table.json, upstream sealed manifests/core_v2 fingerprints)
            if rel in self.allowed_static_rel_paths:
                return True, "manifest_allowed_static_input"

            # Hard-blocked domain tokens
            for tok in FORBIDDEN_PATH_TOKENS:
                if tok in low:
                    return False, f"FORBIDDEN_TOKEN:{tok}"

            # Market-data strict manifest whitelist
            if low == "market-data" or low.startswith("market-data/"):
                if rel in self.allowed_market_rel_paths:
                    return True, "manifest_allowed_d10_pre2024"
                return False, "UNREGISTERED_MARKET_DATA_PATH"

            # ADV-02A-RT-01: DEFAULT-DENY everything else inside repo_root (NO repo_other_allowed!)
            return False, "UNLISTED_REPO_PATH_DENIED"

        # Outside repo: allow Python stdlib / OS / /tmp
        return True, "system_or_external_runtime"

    def handle_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if not self.enabled:
            return
        if getattr(_AUDIT_TLS, "in_hook", False):
            return
        _AUDIT_TLS.in_hook = True
        try:
            if event in NETWORK_AUDIT_EVENTS and self.block_network:
                target = str(args[1] if len(args) > 1 else (args[0] if args else ""))
                self._emit(event, target, allowed=False, blocked=True, reason="NETWORK_SOCKET_FORBIDDEN")
                raise EV03GuardError("NETWORK_SOCKET_FORBIDDEN", f"Blocked runtime network event {event}({target})")

            if event == "open":
                path_arg = args[0] if args else ""
                if isinstance(path_arg, int):
                    return
                raw_path = os.fspath(path_arg) if hasattr(os, "fspath") else str(path_arg)
                if isinstance(raw_path, bytes):
                    raw_path = raw_path.decode("utf-8", errors="replace")
                ok, reason = self._classify_repo_path(str(raw_path), is_dir_list=False)
                if (not ok) or reason in (
                    "manifest_allowed_d10_pre2024",
                    "manifest_allowed_e01_benchmark_d_only",
                    "manifest_allowed_static_input",
                    "sandbox_internal",
                ):
                    self._emit("open", str(raw_path), allowed=ok, blocked=not ok, reason=reason)
                if not ok:
                    raise EV03GuardError(
                        "AUDIT_BLOCKED_FORBIDDEN_PATH",
                        f"Blocked open('{self.sanitize_target(str(raw_path))}'): {reason}",
                    )
                return

            if event in ("os.listdir", "os.scandir"):
                path_arg = args[0] if args else "."
                if path_arg is None:
                    raw_path = "."
                elif isinstance(path_arg, int):
                    return
                else:
                    raw_path = os.fspath(path_arg) if hasattr(os, "fspath") else str(path_arg)
                    if isinstance(raw_path, bytes):
                        raw_path = raw_path.decode("utf-8", errors="replace")
                ok, reason = self._classify_repo_path(str(raw_path), is_dir_list=True)
                if (not ok) or reason not in ("system_or_external_runtime", "python_runtime_stdlib", "repo_venv_runtime"):
                    self._emit(event, str(raw_path), allowed=ok, blocked=not ok, reason=reason)
                if not ok:
                    raise EV03GuardError(
                        "AUDIT_BLOCKED_FORBIDDEN_LISTDIR",
                        f"Blocked {event}('{self.sanitize_target(str(raw_path))}'): {reason}",
                    )
                return

            if event == "subprocess.Popen":
                exe = str(args[0] if args else "")
                cmd_args = args[1] if len(args) > 1 else ()
                target_str = f"{exe} {list(cmd_args)[:4] if isinstance(cmd_args, (list, tuple)) else cmd_args}"
                self._emit("subprocess.Popen", target_str, allowed=True, blocked=False, reason="audited_subprocess_spawn")
                return
        finally:
            _AUDIT_TLS.in_hook = False


_ACTIVE_AUDITOR = _AuditController()


def _global_audit_hook(event: str, args: Tuple[Any, ...]) -> None:
    _ACTIVE_AUDITOR.handle_event(event, args)


def configure_runtime_auditor(
    *,
    trace_path: str = "",
    role: str = "parent",
    repo_root: str = "",
    sandbox_root: str = "",
    allowed_market_rel_paths: Iterable[str] = (),
    allowed_e01_benchmark_rel_paths: Iterable[str] = (),
    allowed_static_rel_paths: Iterable[str] = (),
    allowed_dir_list_prefixes: Iterable[str] = (),
    block_network: bool = True,
    enabled: bool = True,
    clear_memory: bool = False,
) -> _AuditController:
    global _AUDIT_HOOK_INSTALLED
    if not _AUDIT_HOOK_INSTALLED:
        sys.addaudithook(_global_audit_hook)
        _AUDIT_HOOK_INSTALLED = True
    _ACTIVE_AUDITOR.trace_path = os.path.abspath(trace_path) if trace_path else ""
    _ACTIVE_AUDITOR.role = str(role)
    _ACTIVE_AUDITOR.repo_root = os.path.realpath(repo_root) if repo_root else ""
    _ACTIVE_AUDITOR.sandbox_root = os.path.realpath(sandbox_root) if sandbox_root else ""
    _ACTIVE_AUDITOR.allowed_market_rel_paths = {str(p).strip().replace("\\", "/") for p in allowed_market_rel_paths}
    _ACTIVE_AUDITOR.allowed_e01_benchmark_rel_paths = {
        str(p).strip().replace("\\", "/") for p in allowed_e01_benchmark_rel_paths
    }
    _ACTIVE_AUDITOR.allowed_static_rel_paths = {str(p).strip().replace("\\", "/") for p in allowed_static_rel_paths}
    _ACTIVE_AUDITOR.allowed_dir_list_prefixes = {str(p).strip().replace("\\", "/") for p in allowed_dir_list_prefixes}
    _ACTIVE_AUDITOR.block_network = bool(block_network)
    if clear_memory:
        _ACTIVE_AUDITOR.memory_events.clear()
    _ACTIVE_AUDITOR.enabled = bool(enabled)
    return _ACTIVE_AUDITOR


def get_runtime_auditor() -> _AuditController:
    return _ACTIVE_AUDITOR


def install_audit_hook_from_env() -> _AuditController:
    raw_pol = os.environ.get("EV03_AUDIT_POLICY_JSON", "")
    if not raw_pol:
        return configure_runtime_auditor(enabled=True, block_network=True, role="child_default")
    pol = json.loads(raw_pol)
    return configure_runtime_auditor(
        trace_path=pol.get("trace_path", ""),
        role=pol.get("role", "child"),
        repo_root=pol.get("repo_root", ""),
        sandbox_root=pol.get("sandbox_root", ""),
        allowed_market_rel_paths=pol.get("allowed_market_rel_paths", []),
        allowed_e01_benchmark_rel_paths=pol.get("allowed_e01_benchmark_rel_paths", []),
        allowed_static_rel_paths=pol.get("allowed_static_rel_paths", []),
        allowed_dir_list_prefixes=pol.get("allowed_dir_list_prefixes", []),
        block_network=bool(pol.get("block_network", True)),
        enabled=True,
    )


def build_child_audit_env(
    *,
    role: str,
    src_dir: str,
    trace_path: Optional[str] = None,
    extra_env: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    if trace_path is None:
        resolved_trace = _ACTIVE_AUDITOR.trace_path
    elif trace_path == "":
        resolved_trace = ""
    else:
        resolved_trace = os.path.abspath(trace_path)
    pol = {
        "trace_path": resolved_trace,
        "role": role,
        "repo_root": _ACTIVE_AUDITOR.repo_root,
        "sandbox_root": _ACTIVE_AUDITOR.sandbox_root,
        "allowed_market_rel_paths": sorted(_ACTIVE_AUDITOR.allowed_market_rel_paths),
        "allowed_e01_benchmark_rel_paths": sorted(_ACTIVE_AUDITOR.allowed_e01_benchmark_rel_paths),
        "allowed_static_rel_paths": sorted(_ACTIVE_AUDITOR.allowed_static_rel_paths),
        "allowed_dir_list_prefixes": sorted(_ACTIVE_AUDITOR.allowed_dir_list_prefixes),
        "block_network": _ACTIVE_AUDITOR.block_network,
    }
    env = dict(os.environ)
    old_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{old_pp}" if old_pp else src_dir
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["EV03_AUDIT_POLICY_JSON"] = json.dumps(pol, sort_keys=True)
    if extra_env:
        env.update(extra_env)
    return env


def run_audited_child_code(
    python_exe: str,
    code_body: str,
    *,
    role: str,
    src_dir: str,
    trace_path: Optional[str] = None,
    cwd: Optional[str] = None,
) -> subprocess.CompletedProcess:
    bootstrap = (
        "from ev03.guard import install_audit_hook_from_env\n"
        "install_audit_hook_from_env()\n"
        + code_body
    )
    env = build_child_audit_env(role=role, src_dir=src_dir, trace_path=trace_path)
    return subprocess.run(
        [python_exe, "-B", "-c", bootstrap],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# Static + Dynamic AST & sys.modules Isolation Audits (ADV-02A-RT-05!)
# ---------------------------------------------------------------------------

def audit_python_sources_ast(file_paths: Sequence[str]) -> Dict[str, Any]:
    """AST-scan Python source files for ZERO static OR dynamic forbidden imports/exec sinks (ADV-02A-RT-05)."""
    static_violations: List[Dict[str, Any]] = []
    dynamic_violations: List[Dict[str, Any]] = []
    audited: List[str] = []

    for fp in sorted(file_paths):
        with open(fp, "rb") as f:
            src = f.read().decode("utf-8")
        tree = ast.parse(src, filename=fp)
        bname = os.path.basename(fp)
        audited.append(bname)

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    if root_mod in FORBIDDEN_IMPORT_MODULES or alias.name in FORBIDDEN_IMPORT_MODULES:
                        static_violations.append({"file": bname, "lineno": node.lineno, "import": alias.name})
                    if root_mod == "importlib":
                        dynamic_violations.append({"file": bname, "lineno": node.lineno, "sink": f"import {alias.name}"})
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                root_mod = mod.split(".")[0] if mod else ""
                if root_mod in FORBIDDEN_IMPORT_MODULES or mod in FORBIDDEN_IMPORT_MODULES:
                    static_violations.append({"file": bname, "lineno": node.lineno, "import": mod})
                if root_mod == "importlib":
                    dynamic_violations.append({"file": bname, "lineno": node.lineno, "sink": f"from {mod} import ..."})
                for alias in node.names:
                    if alias.name in FORBIDDEN_IMPORT_MODULES:
                        static_violations.append({"file": bname, "lineno": node.lineno, "import": f"{mod}.{alias.name}"})
            elif isinstance(node, ast.Call):
                fn = node.func
                call_name = ""
                if isinstance(fn, ast.Name):
                    call_name = fn.id
                elif isinstance(fn, ast.Attribute):
                    call_name = fn.attr
                if call_name in FORBIDDEN_DYNAMIC_CALL_NAMES:
                    dynamic_violations.append({"file": bname, "lineno": node.lineno, "sink": call_name})
                elif call_name == "getattr" and len(node.args) >= 2:
                    arg1 = node.args[1]
                    if isinstance(arg1, ast.Constant) and isinstance(arg1.value, str) and arg1.value in FORBIDDEN_DYNAMIC_CALL_NAMES:
                        dynamic_violations.append({"file": bname, "lineno": node.lineno, "sink": f"getattr(..., {arg1.value!r})"})

    if static_violations:
        raise EV03GuardError("FORBIDDEN_IMPORT_AST", json.dumps(static_violations))
    if dynamic_violations:
        raise EV03GuardError("FORBIDDEN_DYNAMIC_IMPORT_AST", json.dumps(dynamic_violations))
    return {
        "audited_files": audited,
        "audited_count": len(audited),
        "static_violations": [],
        "dynamic_violations": [],
        "adv_02a_rt_05_dynamic_import_guard_active": True,
        "passed": True,
    }


def audit_sys_modules(
    context: str = "runtime",
    *,
    forbidden_prefixes: Sequence[str] = tuple(sorted(FORBIDDEN_IMPORT_MODULES)),
) -> Dict[str, Any]:
    """Assert ZERO forbidden modules are loaded in `sys.modules`."""
    loaded = sorted(
        m
        for m in sys.modules
        if any(m == pref or m.startswith(pref + ".") for pref in forbidden_prefixes)
    )
    if loaded:
        raise EV03GuardError("FORBIDDEN_MODULE_LOADED", f"[{context}] loaded={loaded}")
    return {
        "context": context,
        "checked_prefixes": list(forbidden_prefixes),
        "loaded_forbidden_modules": [],
        "passed": True,
    }
