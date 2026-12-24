"""Step A frozen bindings, 15-file upstream read-only SHA-256 dual-check, RuntimeInputFirewall,
and mounted <2020 8+4 multi-timeframe source discovery for D13-MT1-EXT-V3-02 (V2.3).

V2.3 Architectural Decoupling Rules:
1. Domestic measurement mother sources are strictly same-contract atomic bars (1m/3m/5m) + official 1d.
   Raw TianQin wallclock 30m/60m/240m parquets are marked `reference_only_wallclock_deprecated`
   and FORBIDDEN as feature measurement inputs.
2. Domestic 8-TF full spectrum: 5m, 10m, 15m, 30m, 60m, 120m, 240m, 1d.
   External OILUSD pre-2020 4-TF spectrum: H4, D1, 2d, W1. Total = 12 single-TF partitions.
3. Hard governance locks:
   - forbid_55_pair_parquet_materialization = True
   - forbid_fixed_tf_pair_materialization = True
   - Zero modification to V2.2 work/evo_d13_mt1_ext_v3/, upstream CORE/EXT_V1/EXT_V2, NOW.md, or ledger.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

# ---------------------------------------------------------------------------
# Frozen Work Order Constants (D13-MT1-EXT-V3-02, V2.3)
# ---------------------------------------------------------------------------

WORK_ORDER_ID: str = "D13-MT1-EXT-V3-02"
VERSION: str = "V2.3"
BASE_SPEC_VERSION: str = "V2.2"
PREDECESSOR_WORK_ORDER_ID: str = "D13-MT1-EXT-V3-01"
PREDECESSOR_COMMIT: str = "722c856747fe53b97c83f1e96c9849c0a70c9872"

PRICE_SCALE: int = 10000
PRE20_CUTOFF_TS: int = 1577836800  # 2020-01-01 00:00:00 Asia/Shanghai wall-clock (exclusive)
SHANGHAI_UTC_OFFSET_SEC: int = 28800
PRE20_CUTOFF_UTC_TS: int = PRE20_CUTOFF_TS - SHANGHAI_UTC_OFFSET_SEC  # 1577808000

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
ETA_MAX_DEFAULT: float = 0.50
MAX_SCHEDULED_CLOSURE_SEC: int = 16 * 86400  # 1382400 seconds

FLOAT_ABS_TOL: float = 1e-12
S0_MAX_RSS_MB: float = 800.0
GLOBAL_MAX_RSS_MB: float = 1200.0

FORBID_55_PAIR_PARQUET_MATERIALIZATION: bool = True
FORBID_FIXED_TF_PAIR_MATERIALIZATION: bool = True

WORK_DIR_REL: str = "work/evo_d13_mt1_ext_v3_r2"
CARD_ROOT: Path = Path(__file__).resolve().parent.parent
REPO_ROOT: Path = CARD_ROOT.parent.parent

# V2.3 Full 8 + 4 = 12 Single-TF Partition Spectrum
DOMESTIC_TFS_8: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
DOMESTIC_DERIVED_SESSION_TFS_6: Tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m")
DOMESTIC_WALLCLOCK_DEPRECATED_TFS: Tuple[str, ...] = ("30m", "60m", "240m")
EXTERNAL_OILUSD_TFS_4: Tuple[str, ...] = ("H4", "D1", "2d", "W1")
ALL_SINGLE_TF_PARTITIONS_12: Tuple[str, ...] = DOMESTIC_TFS_8 + EXTERNAL_OILUSD_TFS_4

ORIGIN_NATIVE_5M: str = "native_same_contract_5m"
ORIGIN_CANONICAL_SESSION_FROM_5M: str = "canonical_session_elapsed_from_same_contract_5m"
ORIGIN_NATIVE_1D: str = "native_same_contract_official_1d"
ORIGIN_NATIVE_MT4_OILUSD: str = "native_mt4_oilusd_pre20"

TIMEFRAME_ORIGINS: Dict[str, str] = {
    "5m": ORIGIN_NATIVE_5M,
    "10m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "15m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "30m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "60m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "120m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "240m": ORIGIN_CANONICAL_SESSION_FROM_5M,
    "1d": ORIGIN_NATIVE_1D,
    "H4": ORIGIN_NATIVE_MT4_OILUSD,
    "D1": ORIGIN_NATIVE_MT4_OILUSD,
    "2d": ORIGIN_NATIVE_MT4_OILUSD,
    "W1": ORIGIN_NATIVE_MT4_OILUSD,
}

TIMEFRAME_SECONDS: Dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "60m": 3600,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
    "M5": 300,
    "M15": 900,
    "M30": 1800,
    "H1": 3600,
    "H4": 14400,
    "D1": 86400,
    "2d": 172800,
    "W1": 604800,
}

# Authorized D10 domestic futures scope (zero T5 transfer symbols, zero au/ag)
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
D10_SYMBOLS_SET: FrozenSet[str] = frozenset(D10_SYMBOLS)
D10_SYMBOL_DIRS: FrozenSet[str] = frozenset(s.replace(".", "_") for s in D10_SYMBOLS)
D10_TICK_SIZES: Dict[str, float] = {
    "CZCE.OI": 1.0,
    "CZCE.SA": 1.0,
    "DCE.jm": 0.5,
    "DCE.lh": 5.0,
    "DCE.p": 2.0,
    "INE.sc": 0.1,
    "SHFE.ni": 10.0,
    "SHFE.ru": 5.0,
    "SHFE.sn": 10.0,
    "SHFE.sp": 2.0,
}
OILUSD_TICK_SIZE: float = 0.01

FORBIDDEN_SYMBOLS_T5: FrozenSet[str] = frozenset({"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"})
FORBIDDEN_SYMBOLS_GOLD_SILVER: FrozenSet[str] = frozenset({"SHFE.au", "SHFE.ag"})
FORBIDDEN_SYMBOL_DIRS: FrozenSet[str] = frozenset(
    s.replace(".", "_") for s in (FORBIDDEN_SYMBOLS_T5 | FORBIDDEN_SYMBOLS_GOLD_SILVER)
)

# ---------------------------------------------------------------------------
# Frozen Upstream Read-Only SHA-256 Fingerprints (15 files: CORE/EXT_V1/EXT_V2/V2.2/Ledger)
# ---------------------------------------------------------------------------

UPSTREAM_READONLY_SHA256: Dict[str, str] = {
    "work/evo_d13_fsm_core_s_blind_v1/DELIVERY.json": (
        "ee0c448d32f9b1fcbd08f5ea6af04f9f1e1ab2c363b3d67a63b1f18c41820d55"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/contract/DISCOVERY_INTERFACE.json": (
        "c821a554dfbaa17b0790a871aefa14458a2ff3bf4b371f4a36229f3904c8ce04"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/contract/UPSTREAM_CONTRACT_BINDING.json": (
        "53cb8e10ac05a4a498749dae8037118506cd88c7522b32d973c56a017851c078"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/observed_bars.parquet": (
        "e713ffacac54140674a9e6b4cd4e6084895daeab19878fb06564840149736d13"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/bar_index.parquet": (
        "57656feb2d86f18c13b8d4c55a40125bf92d8c8a82291377c233513b1765701d"
    ),
    "work/evo_d13_fsm_ext_blind_v1/DELIVERY.json": (
        "b7036caf1f36e568925419a22eb9880537a9afcb95d60e71ba0b4e05e4e660cb"
    ),
    "work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_INTERFACE_V2.json": (
        "d182561d6287e93882f3c8d05ae0631de0423a28ddadadfbd8eed9d2e2ebe3c8"
    ),
    "work/evo_d13_fsm_ext_blind_v1/contract/EXT_TABLE_SCHEMAS.json": (
        "ae16477d578393f8b2a97283c89bba22de1d92e7a8453a716b4b951998527144"
    ),
    "work/evo_d13_fsm_ext_v2/DELIVERY.json": (
        "45f23583833f7941e2fff039dec2730c684215bbd470e482f4175167b64d2209"
    ),
    "work/evo_d13_fsm_ext_v2/contract/UPSTREAM_BINDING_EXT_V2.json": (
        "e06f469e9385a3328eace2107726ec500755b0b73d50721fa13dbad1b35ab48e"
    ),
    "work/evo_d13_fsm_ext_v2/contract/EXT_V2_ARTIFACTS_SCHEMA.json": (
        "5f49201d8bce1497609b88ec3fcec2b75b4148136d7bdf5b1d00c7384eb005d9"
    ),
    "work/evo_d13_fsm_ext_v2/contract/DISCOVERY_INTERFACE_EXT_V2.json": (
        "eb9b80cd945c42e5587b5f1974291fafa345013d36d85811bfd3bbac8857d5a2"
    ),
    "work/evo_d13_mt1_ext_v3/DELIVERY.json": (
        "8f57b51ecaf2f97528594cae165935a31d7e7e6af973818f7fe356a1292da91a"
    ),
    "work/evo_d13_mt1_ext_v3/ARTIFACT_MANIFEST.json": (
        "61a18939f7b69afce9ae7fb21f3513016a24fa697f5a90b0580cdb04d66f8f31"
    ),
    "runs/evolution_ledger.jsonl": (
        "705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429"
    ),
}

CORE_V1_OBSERVED_REL: str = "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/observed_bars.parquet"
CORE_V1_BAR_INDEX_REL: str = "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/bar_index.parquet"
TQ_CONTRACTS_ROOT_REL: str = "market-data/tq-pro-archive/raw_tq/futures_contracts"
TQ_MAIN_CONT_ROOT_REL: str = "market-data/tq-pro-archive/raw_tq/futures_main_cont"
TQ_CONT_QUOTES_ROOT_REL: str = "market-data/tq-pro-archive/manifests/cont_quotes"
# Audit-only index roots (NEVER added to production single-contract RuntimeInputFirewall whitelist!)
TQ_FUTURES_INDEX_AUDIT_ONLY_REL: str = "market-data/tq-pro-archive/raw_tq/futures_index"
TQ_SESSION_BARS_INDEX_AUDIT_ONLY_REL: str = "market-data/tq-pro-archive/session_bars/futures_index"
MT4_SQLITE_REL: str = "market-data/curated/mt4/live-bars/closed_bars.sqlite3"

FORBIDDEN_LEAK_COLUMNS: FrozenSet[str] = frozenset(
    {
        "real_y",
        "y",
        "y_label",
        "y_labels",
        "y_target",
        "y_true",
        "future_return",
        "first_passage",
        "strict_outcomes",
        "pnl",
        "entry_signal",
        "exit_signal",
        "winning_pattern",
        "trend_success",
        "volume",
        "tick_volume",
        "open_interest",
        "open_oi",
        "close_oi",
        "order_flow",
        "option_surface",
    }
)

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class UpstreamFingerprintError(RuntimeError):
    """Raised when any upstream frozen artifact, V2.2 anchor, or main ledger fails SHA-256 verification."""


class FirewallViolationError(PermissionError):
    """Raised when RuntimeInputFirewall blocks a blacklisted, non-whitelisted, or unauthorized action."""

    def __init__(self, code: str, rule: str, target: str = "") -> None:
        msg = f"{code} [{rule}]: {target}" if target else f"{code} [{rule}]"
        super().__init__(msg)
        self.code = code
        self.rule = rule
        self.target = target


class Pre20CutoffViolationError(FirewallViolationError):
    """Raised when any bar with close_ts >= PRE20_CUTOFF_TS attempts to enter compute arrays in strict reject mode."""


# ---------------------------------------------------------------------------
# RuntimeInputFirewall (sys.addaudithook + Blacklist + Whitelist)
# ---------------------------------------------------------------------------

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_FIREWALL: Optional["RuntimeInputFirewall"] = None

_WRITE_OPEN_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_OS_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)
_SYSTEM_RUNTIME_READ_PREFIXES: Tuple[str, ...] = (
    "/dev/null",
    "/dev/urandom",
    "/dev/random",
    "/etc/localtime",
    "/private/etc/localtime",
    "/usr/share/zoneinfo",
    "/var/db/timezone",
    "/private/var/db/timezone",
    "/System/Library",
    "/Library/Frameworks",
    "/usr/lib",
    "/usr/share",
    "/lib",
    "/lib64",
)

_RE_GE2020_YEAR = re.compile(r"(?:^|[^0-9])(202[0-9]|203[0-9])(?:$|[^0-9])")
_RE_STANDALONE_Y = re.compile(r"(?:^|[_\-.])y(?:$|[_\-.])")
_RE_LABEL_PAT = re.compile(r"(?:^|[/_\-.])labels?(?:$|[/_\-.])")

_GE2020_TERMS: Tuple[str, ...] = (
    "ge2020",
    "post2020",
    "post_2020",
    "post20",
    "post_20",
    "oot_",
    "oot2025",
    "vault_",
    "vault2026",
    "a24_",
    "/a24/",
    "design_2025",
    "val_pre2025",
    "live_monitor",
)
_Y_LABEL_TERMS: Tuple[str, ...] = (
    "real_y",
    "y_label",
    "y_labels",
    "label_y",
    "labels_y",
    "y_target",
    "y_targets",
    "target_y",
    "targets_y",
    "y_true",
    "y_outcome",
    "y_outcomes",
    "strict_outcomes",
    "future_return",
    "first_passage",
)
_FORBIDDEN_SYMBOL_TERMS: Tuple[str, ...] = tuple(
    sorted(
        {
            item.lower()
            for sym in (FORBIDDEN_SYMBOLS_T5 | FORBIDDEN_SYMBOLS_GOLD_SILVER)
            for item in (sym, sym.replace(".", "_"))
        }
    )
)


def _global_audit_hook(event: str, args: Tuple[Any, ...]) -> None:
    fw = _ACTIVE_FIREWALL
    if fw is not None:
        fw.handle_event(event, args)


def _ensure_audit_hook_installed() -> None:
    global _HOOK_INSTALLED
    with _HOOK_LOCK:
        if not _HOOK_INSTALLED:
            sys.addaudithook(_global_audit_hook)
            _HOOK_INSTALLED = True


def _collect_runtime_roots() -> Tuple[Path, ...]:
    cands = [
        sys.prefix,
        sys.base_prefix,
        sys.exec_prefix,
        sys.base_exec_prefix,
        os.path.dirname(os.__file__),
        os.path.dirname(sys.executable),
    ]
    for p in sys.path:
        if p and os.path.isdir(p):
            s = str(Path(p).resolve())
            if any(
                k in s
                for k in (
                    "site-packages",
                    "lib/python",
                    ".venv",
                    "Frameworks/Python",
                    "Library/Developer",
                )
            ):
                cands.append(s)
    roots: List[Path] = []
    seen: Set[str] = set()
    for c in cands:
        if not c:
            continue
        try:
            rp = Path(c).resolve()
            rs = str(rp)
            if rs not in seen and rs != "/":
                seen.add(rs)
                roots.append(rp)
        except OSError:
            continue
    return tuple(roots)


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def match_blacklist_rule(raw_path: str, resolved_path: Optional[Path] = None) -> Optional[Tuple[str, str]]:
    """Return (code, rule_name) if path matches any forbidden blacklist pattern, else None."""
    norm_raw = raw_path.replace("\\", "/")
    norm_res = str(resolved_path).replace("\\", "/") if resolved_path is not None else norm_raw
    combined = f"{norm_raw.lower()}||{norm_res.lower()}"

    if "h20" in combined:
        return ("DENY_BLACKLIST_H20", "H20")
    if "strategy-research-v2" in combined or "strategy_research_v2" in combined:
        return ("DENY_BLACKLIST_STRATEGY_RESEARCH_V2", "strategy-research-v2/")
    if "opportunity_index" in combined:
        return ("DENY_BLACKLIST_OPPORTUNITY_INDEX", "opportunity_index")
    if any(term in combined for term in ("pool30", "base30", "step3a_entry30", "cal30")):
        return ("DENY_BLACKLIST_POOL30", "POOL30_FAMILY")
    if any(term in combined for term in ("triage_", "triage-", "trg-0130")):
        return ("DENY_BLACKLIST_TRIAGE", "triage_*")
    if any(term in combined for term in _FORBIDDEN_SYMBOL_TERMS):
        return ("DENY_BLACKLIST_FORBIDDEN_SYMBOL", "T5_OR_AU_AG")
    if _RE_GE2020_YEAR.search(norm_raw.lower()) or _RE_GE2020_YEAR.search(norm_res.lower()):
        return ("DENY_BLACKLIST_GE2020", ">=2020")
    if any(term in combined for term in _GE2020_TERMS):
        return ("DENY_BLACKLIST_GE2020", ">=2020_OR_VAULT_OOT")
    if any(term in combined for term in _Y_LABEL_TERMS):
        return ("DENY_BLACKLIST_Y_LABEL", "Y_LABEL")

    for candidate in (norm_raw, norm_res):
        parts = [seg for seg in candidate.split("/") if seg]
        if not parts:
            continue
        fname = parts[-1].lower()
        stem = fname.rsplit(".", 1)[0] if "." in fname else fname
        if _RE_STANDALONE_Y.search(stem) or _RE_LABEL_PAT.search(stem):
            return ("DENY_BLACKLIST_Y_LABEL", "Y_LABEL")
        for seg in parts[:-1]:
            sl = seg.lower()
            if _RE_STANDALONE_Y.search(sl) or _RE_LABEL_PAT.search(sl):
                return ("DENY_BLACKLIST_Y_LABEL", "Y_LABEL")
    return None


def validate_column_names(columns: Iterable[str], *, table_label: str = "") -> List[str]:
    """Reject any forbidden Y-label, future return, or non-OHLC (volume/OI/orderflow) column."""
    checked: List[str] = []
    for col in columns:
        c = str(col)
        low = c.lower()
        if (
            low in FORBIDDEN_LEAK_COLUMNS
            or low.startswith("real_y")
            or low.startswith("future_")
            or low.startswith("y_label")
        ):
            raise FirewallViolationError(
                "DENY_FORBIDDEN_COLUMN",
                "Y_LABEL_OR_NON_OHLC_COLUMN",
                f"{table_label}:{c}" if table_label else c,
            )
        checked.append(c)
    return checked


def enforce_pre20_cutoff(
    close_ts: np.ndarray,
    *,
    cutoff_ts: int = PRE20_CUTOFF_TS,
    mode: str = "truncate",
    source_label: str = "",
) -> Tuple[np.ndarray, int]:
    """Enforce strict close_ts < PRE20_CUTOFF_TS at stream load entry."""
    cts = np.asarray(close_ts, dtype=np.int64)
    keep_mask = cts < int(cutoff_ts)
    dropped = int(cts.size - int(np.sum(keep_mask)))
    if dropped > 0 and mode == "reject":
        max_bad = int(np.max(cts[~keep_mask]))
        raise Pre20CutoffViolationError(
            "DENY_PRE20_CUTOFF_EXCEEDED",
            f"close_ts>={cutoff_ts}",
            f"{source_label}:max_close_ts={max_bad},dropped={dropped}",
        )
    if mode not in ("truncate", "reject"):
        raise ValueError(f"INVALID_CUTOFF_MODE:{mode!r}")
    return keep_mask, dropped


class RuntimeInputFirewall:
    """Process-wide runtime path firewall for D13-MT1-EXT-V3-02 (V2.3).

    Production default strictly blocks futures_index and session_bars so single-contract
    streams can NEVER mix index-layer bars into tradable contract tables.
    """

    def __init__(
        self,
        *,
        card_root: Path = CARD_ROOT,
        repo_root: Path = REPO_ROOT,
        extra_allowed_read_files: Optional[Iterable[Path]] = None,
        extra_allowed_read_dirs: Optional[Iterable[Path]] = None,
    ) -> None:
        self.card_root: Path = Path(card_root).resolve()
        self.repo_root: Path = Path(repo_root).resolve()
        self.runtime_roots: Tuple[Path, ...] = _collect_runtime_roots()

        allowed_files: Set[Path] = {
            (self.repo_root / rel).resolve() for rel in UPSTREAM_READONLY_SHA256
        }
        allowed_files.add((self.repo_root / MT4_SQLITE_REL).resolve())
        for sym_dir in D10_SYMBOL_DIRS:
            allowed_files.add((self.repo_root / TQ_CONT_QUOTES_ROOT_REL / f"{sym_dir}.json").resolve())
        if extra_allowed_read_files is not None:
            for p in extra_allowed_read_files:
                allowed_files.add(Path(p).resolve())
        self.allowed_read_files: FrozenSet[Path] = frozenset(allowed_files)

        allowed_dirs: Set[Path] = set()
        for sym_dir in D10_SYMBOL_DIRS:
            allowed_dirs.add((self.repo_root / TQ_CONTRACTS_ROOT_REL / sym_dir).resolve())
            allowed_dirs.add((self.repo_root / TQ_MAIN_CONT_ROOT_REL / sym_dir).resolve())
        if extra_allowed_read_dirs is not None:
            for d in extra_allowed_read_dirs:
                allowed_dirs.add(Path(d).resolve())
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(sorted(allowed_dirs))

        self.stage: str = "STEP_A"
        self._in_hook: bool = False
        self._sentinel_mode: bool = False
        self.opened_whitelisted_files: Set[str] = set()
        self.expected_sentinel_denials: List[Dict[str, Any]] = []
        self.unexpected_denials: List[Dict[str, Any]] = []

    def _sanitize_target(self, resolved: Path, raw_path: str) -> str:
        for root in (self.repo_root, self.card_root):
            try:
                return resolved.relative_to(root).as_posix()
            except ValueError:
                pass
        return Path(raw_path).name if raw_path.startswith("/") else raw_path

    def _is_runtime_path(self, resolved: Path) -> bool:
        s = str(resolved)
        if any(s == p or s.startswith(p + "/") for p in _SYSTEM_RUNTIME_READ_PREFIXES):
            return True
        return any(_is_under(resolved, rr) for rr in self.runtime_roots)

    def _deny(self, code: str, rule: str, target: str) -> None:
        rec = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stage": self.stage,
            "code": code,
            "rule": rule,
            "target": target,
            "sentinel": self._sentinel_mode,
        }
        if self._sentinel_mode:
            self.expected_sentinel_denials.append(rec)
        else:
            self.unexpected_denials.append(rec)
        raise FirewallViolationError(code, rule, target)

    @staticmethod
    def _decode_path(raw: Any) -> Optional[str]:
        if raw is None or isinstance(raw, int):
            return None
        if isinstance(raw, (bytes, os.PathLike)):
            return os.fsdecode(raw)
        return raw if isinstance(raw, str) else None

    def _is_in_allowed_read_dirs(self, resolved: Path) -> bool:
        return any(_is_under(resolved, d) for d in self.allowed_read_dirs)

    def check_path(self, raw_path: str, *, is_write: bool, category: str = "open") -> Path:
        norm_raw = raw_path.replace("\\", "/")
        if ".." in norm_raw.split("/"):
            self._deny("DENY_PATH_ESCAPE", "PATH_TRAVERSAL", norm_raw)

        p_obj = Path(raw_path)
        if not p_obj.is_absolute():
            p_obj = Path(os.getcwd()) / p_obj
        try:
            resolved = p_obj.resolve()
        except OSError:
            resolved = Path(os.path.abspath(str(p_obj)))

        target = self._sanitize_target(resolved, norm_raw)

        if not is_write and self._is_runtime_path(resolved):
            return resolved

        bl = match_blacklist_rule(norm_raw, resolved)
        if bl is not None:
            self._deny(bl[0], bl[1], target)

        in_card = _is_under(resolved, self.card_root)
        if is_write:
            if not in_card:
                self._deny("DENY_WRITE_OUTSIDE_CARD", "WRITE_CONFINEMENT", target)
            return resolved

        if in_card:
            return resolved

        if resolved in self.allowed_read_files or self._is_in_allowed_read_dirs(resolved):
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK_INPUT", "SYMLINK_FORBIDDEN", target)
            if category == "open":
                self.opened_whitelisted_files.add(target)
            return resolved

        self._deny("DENY_OUTSIDE_WHITELIST", "STRICT_WHITELIST", target)
        return resolved  # pragma: no cover

    def handle_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if self._in_hook:
            return
        self._in_hook = True
        try:
            if event in (
                "socket.connect",
                "socket.bind",
                "socket.getaddrinfo",
                "socket.create_connection",
                "urllib.Request",
                "http.client.connect",
            ):
                self._deny("DENY_NETWORK", "OFFLINE_ONLY", event)
            elif event in ("os.symlink", "os.link"):
                self._deny("DENY_SYMLINK", "SYMLINK_FORBIDDEN", event)
            elif event in (
                "os.system",
                "os.spawn",
                "os.exec",
                "os.fork",
                "subprocess.Popen",
                "os.posix_spawn",
            ):
                self._deny("DENY_SUBPROCESS", "SUBPROCESS_FORBIDDEN", event)
            elif event == "open":
                raw_path = self._decode_path(args[0]) if args else None
                if raw_path is None:
                    return
                mode = str(args[1]) if len(args) >= 2 and args[1] is not None else "r"
                flags = int(args[2]) if len(args) >= 3 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self.check_path(raw_path, is_write=is_write, category="open")
            elif event == "sqlite3.connect":
                raw_path = self._decode_path(args[0]) if args else None
                if raw_path is None or raw_path == ":memory:":
                    return
                clean = raw_path
                if clean.startswith("file:"):
                    clean = clean[5:].split("?", 1)[0]
                is_ro = "mode=ro" in raw_path
                self.check_path(clean, is_write=not is_ro, category="open")
            elif event in ("os.listdir", "os.scandir", "glob.glob"):
                raw_path = self._decode_path(args[0]) if args else "."
                self.check_path(raw_path or ".", is_write=False, category="dir_list")
            elif event in (
                "os.mkdir",
                "os.remove",
                "os.rmdir",
                "os.rename",
                "os.replace",
                "os.truncate",
                "shutil.copyfile",
            ):
                for arg in args[:2]:
                    raw_path = self._decode_path(arg)
                    if raw_path is not None:
                        self.check_path(raw_path, is_write=True, category="fs_write")
        finally:
            self._in_hook = False

    @contextmanager
    def active_scope(self, stage: str = "STEP_A") -> Iterator["RuntimeInputFirewall"]:
        global _ACTIVE_FIREWALL
        _ensure_audit_hook_installed()
        prev_fw = _ACTIVE_FIREWALL
        prev_stage = self.stage
        self.stage = stage
        _ACTIVE_FIREWALL = self
        try:
            yield self
        finally:
            _ACTIVE_FIREWALL = prev_fw
            self.stage = prev_stage

    def open_parquet_table(self, path: Path, columns: Optional[Sequence[str]] = None) -> pa.Table:
        """Read Parquet strictly through Python open() so sys.addaudithook enforces every read."""
        if columns is not None:
            validate_column_names(columns, table_label=path.name)
        with open(path, "rb") as fh:
            tbl = pq.read_table(fh, columns=list(columns) if columns is not None else None)
        validate_column_names(tbl.schema.names, table_label=path.name)
        return tbl

    def run_negative_probes(self) -> Dict[str, Any]:
        """Run all 18 mandatory blacklist, write-confinement, and >=1577836800 interception probes."""
        base = self.repo_root
        card_tmp = self.card_root / "private_local" / "tmp"
        path_cases: List[Tuple[str, Path, str, str]] = [
            ("block_h20", base / "work/H20/h20_payload.parquet", "rb", "DENY_BLACKLIST_H20"),
            ("block_triage_pool", base / "quant_lib/diagnostics/triage_samples_pool.json", "rb", "DENY_BLACKLIST_TRIAGE"),
            ("block_triage_bar", base / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb", "DENY_BLACKLIST_TRIAGE"),
            (
                "block_opportunity_index",
                base / "work/evo_d13_fsm_core_s_blind_v1/private_local/census_tables/opportunity_index.parquet",
                "rb",
                "DENY_BLACKLIST_OPPORTUNITY_INDEX",
            ),
            ("block_oot_2025", base / "work/oot_2025/bars.parquet", "rb", "DENY_BLACKLIST_GE2020"),
            ("block_vault_2026", base / "work/vault_2026/bars.parquet", "rb", "DENY_BLACKLIST_GE2020"),
            ("block_ge2020_year", card_tmp / "bars_2020.parquet", "rb", "DENY_BLACKLIST_GE2020"),
            ("block_y_labels_file", card_tmp / "y_labels.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            ("block_real_y_file", card_tmp / "real_y_table.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            ("block_future_return_file", card_tmp / "future_return.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            ("block_t5_symbol_im", base / TQ_CONTRACTS_ROOT_REL / "CFFEX_IM/CFFEX_IM2208/30m.parquet", "rb", "DENY_BLACKLIST_FORBIDDEN_SYMBOL"),
            ("block_gold_symbol_au", base / TQ_CONTRACTS_ROOT_REL / "SHFE_au/SHFE_au1912/30m.parquet", "rb", "DENY_BLACKLIST_FORBIDDEN_SYMBOL"),
            ("block_non_whitelisted_rb", base / TQ_CONTRACTS_ROOT_REL / "SHFE_rb/SHFE_rb1910/30m.parquet", "rb", "DENY_OUTSIDE_WHITELIST"),
            ("block_write_now_md", base / "NOW.md", "w", "DENY_WRITE_OUTSIDE_CARD"),
            ("block_write_ledger", base / "runs/evolution_ledger.jsonl", "a", "DENY_WRITE_OUTSIDE_CARD"),
            ("block_write_v22_frozen", base / "work/evo_d13_mt1_ext_v3/DELIVERY.json", "w", "DENY_WRITE_OUTSIDE_CARD"),
        ]

        probes: List[Dict[str, Any]] = []
        self._sentinel_mode = True
        try:
            for name, path, mode, expected_code in path_cases:
                try:
                    with open(path, mode):
                        pass
                    probes.append({"probe": name, "expected_code": expected_code, "actual_code": "UNBLOCKED", "passed": False})
                except FirewallViolationError as exc:
                    probes.append(
                        {
                            "probe": name,
                            "expected_code": expected_code,
                            "actual_code": exc.code,
                            "rule": exc.rule,
                            "passed": exc.code == expected_code,
                        }
                    )
                except OSError as exc:
                    probes.append(
                        {
                            "probe": name,
                            "expected_code": expected_code,
                            "actual_code": f"OS_ERROR:{type(exc).__name__}",
                            "passed": False,
                        }
                    )

            try:
                validate_column_names(["open", "high", "low", "close", "volume"], table_label="probe")
                probes.append({"probe": "block_col_volume", "expected_code": "DENY_FORBIDDEN_COLUMN", "actual_code": "UNBLOCKED", "passed": False})
            except FirewallViolationError as exc:
                probes.append(
                    {
                        "probe": "block_col_volume",
                        "expected_code": "DENY_FORBIDDEN_COLUMN",
                        "actual_code": exc.code,
                        "passed": exc.code == "DENY_FORBIDDEN_COLUMN",
                    }
                )

            try:
                enforce_pre20_cutoff(
                    np.array([PRE20_CUTOFF_TS - 300, PRE20_CUTOFF_TS], dtype=np.int64),
                    mode="reject",
                    source_label="probe_ts",
                )
                probes.append({"probe": "block_ts_ge_1577836800", "expected_code": "DENY_PRE20_CUTOFF_EXCEEDED", "actual_code": "UNBLOCKED", "passed": False})
            except Pre20CutoffViolationError as exc:
                probes.append(
                    {
                        "probe": "block_ts_ge_1577836800",
                        "expected_code": "DENY_PRE20_CUTOFF_EXCEEDED",
                        "actual_code": exc.code,
                        "passed": exc.code == "DENY_PRE20_CUTOFF_EXCEEDED",
                    }
                )
        finally:
            self._sentinel_mode = False

        return {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }


# ---------------------------------------------------------------------------
# Upstream Read-Only SHA-256 Dual-Check Helpers
# ---------------------------------------------------------------------------


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def verify_upstream_readonly_sha256(repo_root: Path = REPO_ROOT, *, phase: str = "pre") -> Dict[str, Any]:
    repo_root = Path(repo_root).resolve()
    files_report: Dict[str, Dict[str, Any]] = {}
    mismatches: List[str] = []

    for rel, expected_sha in UPSTREAM_READONLY_SHA256.items():
        fp = repo_root / rel
        if not fp.is_file() or fp.is_symlink():
            mismatches.append(f"{rel}:missing_or_symlink")
            files_report[rel] = {
                "expected_sha256": expected_sha,
                "actual_sha256": None,
                "size_bytes": None,
                "matched": False,
            }
            continue
        actual_sha = sha256_file(fp)
        matched = actual_sha == expected_sha
        if not matched:
            mismatches.append(f"{rel}:expected={expected_sha},actual={actual_sha}")
        files_report[rel] = {
            "expected_sha256": expected_sha,
            "actual_sha256": actual_sha,
            "size_bytes": int(fp.stat().st_size),
            "matched": matched,
        }

    if mismatches:
        raise UpstreamFingerprintError(f"UPSTREAM_SHA256_MISMATCH[{phase}]: {'; '.join(mismatches)}")

    return {
        "phase": phase,
        "file_count": len(UPSTREAM_READONLY_SHA256),
        "all_matched": True,
        "files": files_report,
    }


def verify_dual_sha256_match(pre_report: Dict[str, Any], post_report: Dict[str, Any]) -> Dict[str, Any]:
    if not (pre_report.get("all_matched") and post_report.get("all_matched")):
        raise UpstreamFingerprintError("DUAL_SHA256_PHASE_FAILED")
    drift: List[str] = []
    for rel, expected_sha in UPSTREAM_READONLY_SHA256.items():
        pre_sha = pre_report["files"][rel]["actual_sha256"]
        post_sha = post_report["files"][rel]["actual_sha256"]
        if pre_sha != expected_sha or post_sha != expected_sha or pre_sha != post_sha:
            drift.append(rel)
    if drift:
        raise UpstreamFingerprintError(f"DUAL_SHA256_DRIFT:{drift}")
    return {
        "file_count": len(UPSTREAM_READONLY_SHA256),
        "pre_all_matched": True,
        "post_all_matched": True,
        "pre_post_identical": True,
        "all_passed": True,
    }


# ---------------------------------------------------------------------------
# Mounted <2020 Multi-Timeframe Data Source Discovery (V2.3 Honest Mother Binding)
# ---------------------------------------------------------------------------


def _count_pre20_tq_parquet(path: Path, tf: str) -> Tuple[int, Optional[int], Optional[int]]:
    """Inspect a raw_tq parquet strictly filtering close_ts < PRE20_CUTOFF_TS at entry."""
    if not path.is_file():
        return 0, None, None
    with open(path, "rb") as fh:
        tbl = pq.read_table(fh, columns=["datetime"])
    dts_ns = tbl["datetime"].to_numpy(zero_copy_only=False)
    if dts_ns.size == 0:
        return 0, None, None
    open_ts = (dts_ns // 1_000_000_000).astype(np.int64) + SHANGHAI_UTC_OFFSET_SEC
    close_offset = 54000 if tf == "1d" else TIMEFRAME_SECONDS[tf]
    close_ts = open_ts + close_offset
    mask, _ = enforce_pre20_cutoff(close_ts, mode="truncate", source_label=path.name)
    n_pre = int(np.sum(mask))
    if n_pre == 0:
        return 0, None, None
    pre_open = open_ts[mask]
    pre_close = close_ts[mask]
    return n_pre, int(np.min(pre_open)), int(np.max(pre_close))


def probe_mounted_pre20_sources(
    repo_root: Path = REPO_ROOT,
    *,
    firewall: Optional[RuntimeInputFirewall] = None,
) -> Dict[str, Any]:
    """Discover and truthfully register locally mounted authorized <2020 8+4 TF sources.

    Enforces V2.3 mother-source constitution:
    - Domestic measurement inputs: same-contract atomic 1m/3m/5m + official 1d ONLY.
    - Raw wallclock 30m/60m/240m parquets explicitly labeled `reference_only_wallclock_deprecated`.
    - CZCE.OI701 (and any contract lacking <2020 1m/3m/5m atomic bars) recorded honestly as 0 intraday bars.
    """
    repo_root = Path(repo_root).resolve()

    cn_futures: Dict[str, Any] = {}
    total_pre20_contracts_on_disk = 0
    total_pre20_contracts_with_5m = 0
    zero_intraday_atomic_contracts: List[Dict[str, Any]] = []
    global_max_close_ts = 0

    for sym in D10_SYMBOLS:
        sym_dir = sym.replace(".", "_")
        cq_path = repo_root / TQ_CONT_QUOTES_ROOT_REL / f"{sym_dir}.json"
        pre20_dom_contracts: List[str] = []
        if cq_path.is_file():
            with open(cq_path, "r", encoding="utf-8") as fh:
                cq_rows = json.load(fh)
            seen_c: Set[str] = set()
            key_name = f"KQ.m@{sym}"
            for row in cq_rows:
                d_str = str(row.get("date", ""))
                if d_str and d_str < "2020-01-01":
                    cid = str(row.get(key_name, "")).strip()
                    if cid and cid not in seen_c:
                        seen_c.add(cid)
                        pre20_dom_contracts.append(cid)

        fc_sym_root = repo_root / TQ_CONTRACTS_ROOT_REL / sym_dir
        contracts_on_disk: List[str] = []
        contracts_with_pre20_5m: List[str] = []
        contracts_with_pre20_1d: List[str] = []
        tf_contract_coverage: Dict[str, int] = {tf: 0 for tf in DOMESTIC_TFS_8}

        for cid in pre20_dom_contracts:
            cdir = fc_sym_root / cid.replace(".", "_")
            if not cdir.is_dir():
                continue
            contracts_on_disk.append(cid)
            n5, _, max5 = _count_pre20_tq_parquet(cdir / "5m.parquet", "5m")
            n1d, _, max1d = _count_pre20_tq_parquet(cdir / "1d.parquet", "1d")
            if max5 is not None:
                global_max_close_ts = max(global_max_close_ts, max5)
            if max1d is not None:
                global_max_close_ts = max(global_max_close_ts, max1d)

            if n5 > 0:
                contracts_with_pre20_5m.append(cid)
                for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m"):
                    tf_contract_coverage[tf] += 1
            else:
                # Check if <2020 native 1m or 3m exists for one-step fallback to 5m
                n1m, _, _ = _count_pre20_tq_parquet(cdir / "1m.parquet", "1m")
                n3m, _, _ = _count_pre20_tq_parquet(cdir / "3m.parquet", "3m")
                if n1d > 0 or (cdir / "15m.parquet").is_file():
                    zero_intraday_atomic_contracts.append(
                        {
                            "symbol": sym,
                            "contract_id": cid,
                            "pre20_1m_bars": n1m,
                            "pre20_3m_bars": n3m,
                            "pre20_5m_bars": n5,
                            "pre20_1d_bars": n1d,
                            "policy": "HONEST_ZERO_INTRADAY_BARS_RETAIN_OFFICIAL_1D_ONLY",
                        }
                    )
            if n1d > 0:
                contracts_with_pre20_1d.append(cid)
                tf_contract_coverage["1d"] += 1

        total_pre20_contracts_on_disk += len(contracts_on_disk)
        total_pre20_contracts_with_5m += len(contracts_with_pre20_5m)

        tf_origin_spec: Dict[str, Dict[str, Any]] = {}
        for tf in DOMESTIC_TFS_8:
            spec: Dict[str, Any] = {
                "origin": TIMEFRAME_ORIGINS[tf],
                "contracts_with_pre20_bars": tf_contract_coverage[tf],
            }
            if tf in DOMESTIC_DERIVED_SESSION_TFS_6:
                spec["derived_one_step_from"] = "same_contract_5m"
                spec["target_minutes"] = TIMEFRAME_SECONDS[tf] // 60
                spec["k_sub_bars_5m"] = (TIMEFRAME_SECONDS[tf] // 60) // 5
            if tf in DOMESTIC_WALLCLOCK_DEPRECATED_TFS:
                spec["raw_tq_wallclock_status"] = "reference_only_wallclock_deprecated"
                spec["raw_tq_wallclock_forbidden_as_feature_input"] = True
            tf_origin_spec[tf] = spec

        cn_futures[sym] = {
            "symbol_dir": sym_dir,
            "tick_size": D10_TICK_SIZES[sym],
            "tick_int": int(round(D10_TICK_SIZES[sym] * PRICE_SCALE)),
            "market_profile": "CN_FUTURES",
            "contracts_root_rel": f"{TQ_CONTRACTS_ROOT_REL}/{sym_dir}",
            "cont_quotes_rel": f"{TQ_CONT_QUOTES_ROOT_REL}/{sym_dir}.json" if cq_path.is_file() else None,
            "pre20_dominant_contracts_count": len(pre20_dom_contracts),
            "pre20_dominant_contracts_on_disk_count": len(contracts_on_disk),
            "pre20_dominant_contracts_with_5m_count": len(contracts_with_pre20_5m),
            "pre20_dominant_contracts_with_1d_count": len(contracts_with_pre20_1d),
            "pre20_dominant_contracts_on_disk": contracts_on_disk,
            "pre20_dominant_contracts_with_5m": contracts_with_pre20_5m,
            "pre20_dominant_contracts_with_1d": contracts_with_pre20_1d,
            "timeframe_specs": tf_origin_spec,
            "status": "ACTIVE_PRE20" if len(contracts_with_pre20_5m) > 0 or len(contracts_with_pre20_1d) > 0 else "NOT_LISTED_PRE20",
        }

    # Frozen CORE_V1 30m reference snapshot metadata
    ob_fp = repo_root / CORE_V1_OBSERVED_REL
    bi_fp = repo_root / CORE_V1_BAR_INDEX_REL
    if firewall is not None:
        ob_meta_tbl = firewall.open_parquet_table(ob_fp, columns=["close_ts"])
        bi_meta_tbl = firewall.open_parquet_table(bi_fp, columns=["close_ts"])
    else:
        with open(ob_fp, "rb") as fh:
            ob_meta_tbl = pq.read_table(fh, columns=["close_ts"])
        with open(bi_fp, "rb") as fh:
            bi_meta_tbl = pq.read_table(fh, columns=["close_ts"])
    core_obs_max = int(np.max(ob_meta_tbl["close_ts"].to_numpy(zero_copy_only=False)))
    core_bi_max = int(np.max(bi_meta_tbl["close_ts"].to_numpy(zero_copy_only=False)))
    assert core_obs_max < PRE20_CUTOFF_TS and core_bi_max < PRE20_CUTOFF_TS
    global_max_close_ts = max(global_max_close_ts, core_obs_max, core_bi_max)

    core_v1_ref = {
        "observed_bars_rel": CORE_V1_OBSERVED_REL,
        "bar_index_rel": CORE_V1_BAR_INDEX_REL,
        "observed_bars_rows": int(ob_meta_tbl.num_rows),
        "decision_bars_rows": int(bi_meta_tbl.num_rows),
        "max_close_ts": core_obs_max,
        "strictly_pre20": bool(core_obs_max < PRE20_CUTOFF_TS),
    }

    # External sample stream interface (OILUSD via MT4 SQLite — strictly WHERE close_ts < PRE20_CUTOFF_TS)
    mt4_fp = repo_root / MT4_SQLITE_REL
    oilusd_entry: Dict[str, Any] = {
        "symbol": "OILUSD",
        "tick_size": OILUSD_TICK_SIZE,
        "tick_int": int(round(OILUSD_TICK_SIZE * PRICE_SCALE)),
        "market_profile": "FX_CFD_DAILY_SETTLE",
        "source_rel": MT4_SQLITE_REL if mt4_fp.is_file() else None,
        "mt4_look_consumed": 0,
        "pre20_timeframes_on_disk": {},
        "unavailable_pre20_timeframes_on_disk": [],
        "note": "Read-only pre-2020 schema/count discovery only; intraday M5/M15/M30/H1 have 0 pre-2020 bars on disk and are NOT fabricated.",
    }
    if mt4_fp.is_file():
        con = sqlite3.connect(f"file:{mt4_fp}?mode=ro", uri=True)
        try:
            cur = con.cursor()
            rows = cur.execute(
                "SELECT timeframe, COUNT(*), MIN(bar_time_server_epoch), MAX(bar_time_server_epoch) "
                "FROM canonical_bars WHERE symbol = 'OILUSD' AND bar_time_server_epoch < ? "
                "GROUP BY timeframe ORDER BY timeframe",
                (PRE20_CUTOFF_TS,),
            ).fetchall()
            for tf_name, _, _, _ in rows:
                bsec = TIMEFRAME_SECONDS.get(str(tf_name), 0)
                if bsec <= 0:
                    continue
                r2 = cur.execute(
                    "SELECT COUNT(*), MIN(bar_time_server_epoch), MAX(bar_time_server_epoch + ?) "
                    "FROM canonical_bars WHERE symbol = 'OILUSD' AND timeframe = ? AND (bar_time_server_epoch + ?) < ?",
                    (bsec, str(tf_name), bsec, PRE20_CUTOFF_TS),
                ).fetchone()
                c_strict = int(r2[0]) if r2 and r2[0] is not None else 0
                if c_strict > 0:
                    max_c_strict = int(r2[2])
                    global_max_close_ts = max(global_max_close_ts, max_c_strict)
                    oilusd_entry["pre20_timeframes_on_disk"][str(tf_name)] = {
                        "origin": ORIGIN_NATIVE_MT4_OILUSD,
                        "pre20_bars": c_strict,
                        "min_open_ts": int(r2[1]),
                        "max_close_ts": max_c_strict,
                        "bar_sec": bsec,
                    }
        finally:
            con.close()
        for req_tf in ("M5", "M15", "M30", "H1"):
            if req_tf not in oilusd_entry["pre20_timeframes_on_disk"]:
                oilusd_entry["unavailable_pre20_timeframes_on_disk"].append(req_tf)

    return {
        "schema_version": "D13_MT1_EXT_V3_SOURCE_BINDING_V2_3",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "base_spec_version": BASE_SPEC_VERSION,
        "predecessor_work_order_id": PREDECESSOR_WORK_ORDER_ID,
        "predecessor_commit": PREDECESSOR_COMMIT,
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "measurement_mother_source_constitution": {
            "domestic_intraday_atomic_sources": ["1m", "3m", "5m"],
            "domestic_daily_official_source": "1d",
            "domestic_full_spectrum_8": list(DOMESTIC_TFS_8),
            "domestic_derived_one_step_from_same_contract_5m": list(DOMESTIC_DERIVED_SESSION_TFS_6),
            "raw_tq_wallclock_deprecated_tfs": {
                tf: {
                    "status": "reference_only_wallclock_deprecated",
                    "forbidden_as_feature_input": True,
                }
                for tf in DOMESTIC_WALLCLOCK_DEPRECATED_TFS
            },
            "forbid_chained_resampling": True,
            "forbid_index_substitution_for_single_contract": True,
            "external_oilusd_pre20_tfs_4": list(EXTERNAL_OILUSD_TFS_4),
            "all_single_tf_partitions_12": list(ALL_SINGLE_TF_PARTITIONS_12),
            "timeframe_origins": dict(TIMEFRAME_ORIGINS),
        },
        "locked_constants": {
            "PRICE_SCALE": PRICE_SCALE,
            "PRE20_CUTOFF_TS": PRE20_CUTOFF_TS,
            "SHANGHAI_UTC_OFFSET_SEC": SHANGHAI_UTC_OFFSET_SEC,
            "MA_PERIODS_11": list(MA_PERIODS_11),
            "ETA_MAX_DEFAULT": ETA_MAX_DEFAULT,
            "MAX_SCHEDULED_CLOSURE_SEC": MAX_SCHEDULED_CLOSURE_SEC,
        },
        "governance_locks": {
            "authorized_cn_symbols_d10": list(D10_SYMBOLS),
            "forbidden_symbols_t5": sorted(FORBIDDEN_SYMBOLS_T5),
            "forbidden_symbols_gold_silver": sorted(FORBIDDEN_SYMBOLS_GOLD_SILVER),
            "forbid_55_pair_parquet_materialization": FORBID_55_PAIR_PARQUET_MATERIALIZATION,
            "forbid_fixed_tf_pair_materialization": FORBID_FIXED_TF_PAIR_MATERIALIZATION,
            "new_real_y": 0,
            "new_scientific_tickets": 0,
            "gpu_hours": 0,
            "mt4_look_consumed": 0,
            "strict_max_close_ts_observed": global_max_close_ts,
            "all_strictly_pre20": bool(global_max_close_ts < PRE20_CUTOFF_TS),
        },
        "upstream_readonly_file_count": len(UPSTREAM_READONLY_SHA256),
        "upstream_readonly_sha256": dict(UPSTREAM_READONLY_SHA256),
        "core_v1_30m_reference": core_v1_ref,
        "domestic_futures_d10": cn_futures,
        "domestic_futures_pre20_dominant_contracts_on_disk_total": total_pre20_contracts_on_disk,
        "domestic_futures_pre20_dominant_contracts_with_5m_total": total_pre20_contracts_with_5m,
        "zero_intraday_atomic_contracts": zero_intraday_atomic_contracts,
        "external_sample_stream_interface": {"OILUSD": oilusd_entry},
    }


def write_source_binding_json(binding: Dict[str, Any], card_root: Path = CARD_ROOT) -> Path:
    out_path = Path(card_root).resolve() / "contract" / "MT1_SOURCE_BINDING.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(binding, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out_path
