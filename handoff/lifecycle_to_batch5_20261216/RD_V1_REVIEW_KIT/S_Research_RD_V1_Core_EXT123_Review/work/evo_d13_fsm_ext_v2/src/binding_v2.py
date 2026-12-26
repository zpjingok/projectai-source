"""Frozen Stage 0 bindings, 10-file upstream SHA-256 dual-check, and RuntimeInputFirewall for D13-FSM-EXT-V2-01 (V1.1).

Strictly Stage 0 scope only. Local offline execution only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

import pyarrow as pa
import pyarrow.parquet as pq

# ---------------------------------------------------------------------------
# Frozen Work Order Constants & Cardinalities (V1.1)
# ---------------------------------------------------------------------------

WORK_ORDER_ID: str = "D13-FSM-EXT-V2-01"
VERSION: str = "V1.1"
PRICE_SCALE: int = 10000
PRE20_CUTOFF_TS: int = 1577836800

EXPECTED_DECISION_BARS: int = 91024
EXPECTED_BILATERAL_ROWS: int = 182048
EXPECTED_OBSERVED_BARS: int = 173439
EXPECTED_SEGMENTS: int = 106

FLOAT_ABS_TOL: float = 1e-12
S0_MAX_WALLCLOCK_SEC: float = 10.0
S0_MAX_RSS_MB: float = 800.0

WORK_DIR_REL: str = "work/evo_d13_fsm_ext_v2"
CARD_ROOT: Path = Path(__file__).resolve().parent.parent
REPO_ROOT: Path = CARD_ROOT.parent.parent

# ---------------------------------------------------------------------------
# Frozen MA Spectrum & Pairs
# ---------------------------------------------------------------------------

MA_PERIODS_11: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
AUTHORIZED_ADJACENT_PAIRS_10: Tuple[Tuple[int, int], ...] = (
    (3, 5),
    (5, 10),
    (10, 20),
    (20, 35),
    (35, 50),
    (50, 60),
    (60, 120),
    (120, 168),
    (168, 300),
    (300, 600),
)
ALL_MA_PAIRS_55: Tuple[Tuple[int, int], ...] = tuple(
    (a, b) for i, a in enumerate(MA_PERIODS_11) for b in MA_PERIODS_11[i + 1 :]
)

ER_WINDOWS_LEGACY_6: Tuple[int, ...] = (3, 5, 10, 20, 35, 60)
ER_WINDOWS_EXT_4: Tuple[int, ...] = (120, 168, 300, 600)
ER_WINDOWS_10: Tuple[int, ...] = ER_WINDOWS_LEGACY_6 + ER_WINDOWS_EXT_4
DEDUCTION_HORIZONS_3: Tuple[int, ...] = (1, 3, 5)

# ---------------------------------------------------------------------------
# Frozen 10 Upstream Read-Only SHA-256 Bindings
# ---------------------------------------------------------------------------

UPSTREAM_SHA256_10: Dict[str, str] = {
    "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/observed_bars.parquet": (
        "e713ffacac54140674a9e6b4cd4e6084895daeab19878fb06564840149736d13"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/decision_base.parquet": (
        "6530481af0c4a70c81be971f264ed7368c9d0f847aa7701b429612bafbc02ea0"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/bar_index.parquet": (
        "57656feb2d86f18c13b8d4c55a40125bf92d8c8a82291377c233513b1765701d"
    ),
    "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/continuous_features.parquet": (
        "00d17d89c3a8d82d6ddd7bb0a704cf8b50e3f426ac88960025a1191429749161"
    ),
    "work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_INTERFACE_V2.json": (
        "d182561d6287e93882f3c8d05ae0631de0423a28ddadadfbd8eed9d2e2ebe3c8"
    ),
    "work/evo_d13_fsm_ext_blind_v1/contract/EXT_TABLE_SCHEMAS.json": (
        "ae16477d578393f8b2a97283c89bba22de1d92e7a8453a716b4b951998527144"
    ),
    "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/ma_deduction_projection_v1.parquet": (
        "0345243b47bcb5f478357087a36dcc7bac2279524b8c128db88810d2c7204953"
    ),
    "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/fluid_micro_derived_v1.parquet": (
        "6601f65fa87b4ddab1d39309c0edbbfbc82a278e6826ab6a95ab369ba6937119"
    ),
    "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/price_path_extended_v1.parquet": (
        "1ae6d884a1859da7609f37b756b84e51f9cd5ab4fe6949db7bfc0209cfa321be"
    ),
    "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/unified_event_stream_ext_v1.parquet": (
        "3c209bfa3aac30a2c8af13c91dbf29c0a7adfd562f06a007f28c6242cbc5f01d"
    ),
}

UPSTREAM_PATHS: Dict[str, str] = {
    "observed_bars": "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/observed_bars.parquet",
    "decision_base": "work/evo_d13_fsm_core_s_blind_v1/private_local/pre20_snapshot/decision_base.parquet",
    "bar_index": "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/bar_index.parquet",
    "continuous_features": "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/continuous_features.parquet",
    "discovery_interface_v2": "work/evo_d13_fsm_ext_blind_v1/contract/DISCOVERY_INTERFACE_V2.json",
    "ext_table_schemas": "work/evo_d13_fsm_ext_blind_v1/contract/EXT_TABLE_SCHEMAS.json",
    "ma_deduction_projection_v1": "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/ma_deduction_projection_v1.parquet",
    "fluid_micro_derived_v1": "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/fluid_micro_derived_v1.parquet",
    "price_path_extended_v1": "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/price_path_extended_v1.parquet",
    "unified_event_stream_ext_v1": "work/evo_d13_fsm_ext_blind_v1/private_local/ext_tables/unified_event_stream_ext_v1.parquet",
}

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
        "open_interest",
        "order_flow",
        "option_surface",
    }
)

# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class UpstreamFingerprintError(RuntimeError):
    """Raised when any of the 10 upstream read-only files fails SHA-256 verification."""


class FirewallViolationError(PermissionError):
    """Raised when RuntimeInputFirewall blocks a blacklisted, non-whitelisted, or unauthorized action."""

    def __init__(self, code: str, rule: str, target: str = "") -> None:
        msg = f"{code} [{rule}]: {target}" if target else f"{code} [{rule}]"
        super().__init__(msg)
        self.code = code
        self.rule = rule
        self.target = target


# ---------------------------------------------------------------------------
# RuntimeInputFirewall (sys.addaudithook + Blacklist + Strict Whitelist)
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

_GE2020_TOKENS: Tuple[str, ...] = (
    "ge2020",
    "post2020",
    "post_2020",
    "post20",
    "post_20",
    "oot_",
    "vault_",
    "design_2025",
    "val_pre2025",
    "live_monitor",
    "/mt4/",
    "curated/mt4",
)
_Y_LABEL_TOKENS: Tuple[str, ...] = (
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
    """Return (code, rule_name) if path matches any Stage 0 forbidden blacklist pattern, else None."""
    norm_raw = raw_path.replace("\\", "/")
    norm_res = str(resolved_path).replace("\\", "/") if resolved_path is not None else norm_raw
    combined = f"{norm_raw.lower()}||{norm_res.lower()}"

    if "h20" in combined:
        return ("DENY_BLACKLIST_H20", "H20")
    if "strategy-research-v2" in combined or "strategy_research_v2" in combined:
        return ("DENY_BLACKLIST_STRATEGY_RESEARCH_V2", "strategy-research-v2/")
    if "opportunity_index" in combined:
        return ("DENY_BLACKLIST_OPPORTUNITY_INDEX", "opportunity_index.parquet")
    if any(tok in combined for tok in ("pool30", "base30", "step3a_entry30", "cal30")):
        return ("DENY_BLACKLIST_POOL30", "POOL30")
    if "market-data" in combined or "market_data" in combined:
        return ("DENY_BLACKLIST_MARKET_DATA", "market-data/")
    if any(tok in combined for tok in ("triage_", "triage-", "trg-0130")):
        return ("DENY_BLACKLIST_TRIAGE", "triage_*")
    if _RE_GE2020_YEAR.search(norm_raw.lower()) or _RE_GE2020_YEAR.search(norm_res.lower()):
        return ("DENY_BLACKLIST_GE2020", ">=2020")
    if any(tok in combined for tok in _GE2020_TOKENS):
        return ("DENY_BLACKLIST_GE2020", ">=2020")
    if any(tok in combined for tok in _Y_LABEL_TOKENS):
        return ("DENY_BLACKLIST_Y_LABEL", "Y_LABEL")

    # Check filename stem and directory segments for standalone Y / label tokens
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
    """Reject any forbidden Y-label or future/non-OHLC leak column."""
    checked: List[str] = []
    for col in columns:
        c = str(col)
        low = c.lower()
        if low in FORBIDDEN_LEAK_COLUMNS or low.startswith("real_y") or low.startswith("future_") or low.startswith("y_label"):
            raise FirewallViolationError(
                "DENY_FORBIDDEN_COLUMN",
                "Y_LABEL_OR_LEAK_COLUMN",
                f"{table_label}:{c}" if table_label else c,
            )
        checked.append(c)
    return checked


class RuntimeInputFirewall:
    """Process-wide runtime path firewall for D13-FSM-EXT-V2-01 Stage 0."""

    def __init__(
        self,
        *,
        card_root: Path = CARD_ROOT,
        repo_root: Path = REPO_ROOT,
        allowed_read_files: Optional[Iterable[Path]] = None,
    ) -> None:
        self.card_root: Path = Path(card_root).resolve()
        self.repo_root: Path = Path(repo_root).resolve()
        self.runtime_roots: Tuple[Path, ...] = _collect_runtime_roots()
        if allowed_read_files is None:
            self.allowed_read_files: FrozenSet[Path] = frozenset(
                (self.repo_root / rel).resolve() for rel in UPSTREAM_SHA256_10
            )
        else:
            self.allowed_read_files = frozenset(Path(p).resolve() for p in allowed_read_files)

        self.stage: str = "S0"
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
        return raw_path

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

        # Allow pure read-only system/venv runtime files before repo blacklist checks
        if not is_write and self._is_runtime_path(resolved):
            return resolved

        # Blacklist ALWAYS takes precedence on non-runtime paths (even inside card_root)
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

        if category == "open" and resolved in self.allowed_read_files:
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK_INPUT", "SYMLINK_FORBIDDEN", target)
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
    def active_scope(self, stage: str = "S0") -> Iterator["RuntimeInputFirewall"]:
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

    def run_blacklist_probes(self) -> Dict[str, Any]:
        """Run mandatory blacklist & confinement negative probes inside active firewall."""
        base = self.repo_root
        card_tmp = self.card_root / "private_local" / "tmp"
        cases: List[Tuple[str, Path, str, str]] = [
            ("block_h20", base / "work/H20/h20_payload.parquet", "rb", "DENY_BLACKLIST_H20"),
            ("block_strategy_research_v2", base / "strategy-research-v2/index.json", "rb", "DENY_BLACKLIST_STRATEGY_RESEARCH_V2"),
            (
                "block_opportunity_index",
                base / "work/evo_d13_fsm_core_s_blind_v1/private_local/census_tables/opportunity_index.parquet",
                "rb",
                "DENY_BLACKLIST_OPPORTUNITY_INDEX",
            ),
            ("block_pool30", base / "work/evo_d13_l2_pool30_v1/private_local/tables/POOL30.parquet", "rb", "DENY_BLACKLIST_POOL30"),
            ("block_market_data", base / "market-data/tq-pro-archive/README.md", "rb", "DENY_BLACKLIST_MARKET_DATA"),
            ("block_triage_pool", base / "quant_lib/diagnostics/triage_samples_pool.json", "rb", "DENY_BLACKLIST_TRIAGE"),
            ("block_triage_bar", base / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb", "DENY_BLACKLIST_TRIAGE"),
            ("block_ge2020_year", card_tmp / "bars_2020.parquet", "rb", "DENY_BLACKLIST_GE2020"),
            ("block_ge2020_oot", base / "work/oot_2025/bars.parquet", "rb", "DENY_BLACKLIST_GE2020"),
            ("block_y_labels_file", card_tmp / "y_labels.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            ("block_y_standalone_file", card_tmp / "train_Y.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            ("block_real_y_file", card_tmp / "real_y_table.parquet", "rb", "DENY_BLACKLIST_Y_LABEL"),
            (
                "block_non_whitelisted_upstream",
                base / "work/evo_d13_fsm_core_s_blind_v1/private_local/core_tables/discrete_states.parquet",
                "rb",
                "DENY_OUTSIDE_WHITELIST",
            ),
            ("block_write_now_md", base / "NOW.md", "w", "DENY_WRITE_OUTSIDE_CARD"),
            ("block_write_ledger", base / "runs/evolution_ledger.jsonl", "a", "DENY_WRITE_OUTSIDE_CARD"),
            ("block_write_outside_tmp", Path("/tmp/d13_ext_v2_probe.tmp"), "w", "DENY_WRITE_OUTSIDE_CARD"),
        ]

        probes: List[Dict[str, Any]] = []
        self._sentinel_mode = True
        try:
            for name, path, mode, expected_code in cases:
                try:
                    with open(path, mode):
                        pass
                    probes.append(
                        {
                            "probe": name,
                            "expected_code": expected_code,
                            "actual_code": "UNBLOCKED",
                            "passed": False,
                        }
                    )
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
        finally:
            self._sentinel_mode = False

        return {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }


# ---------------------------------------------------------------------------
# Upstream 10-File SHA-256 Verification Helpers
# ---------------------------------------------------------------------------


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 hex digest using standard Python open() (routed through active firewall)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            buf = fh.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def verify_upstream_sha256(repo_root: Path = REPO_ROOT, *, phase: str = "pre") -> Dict[str, Any]:
    """Verify all 10 hardcoded upstream read-only files against frozen SHA-256 digests."""
    repo_root = Path(repo_root).resolve()
    files_report: Dict[str, Dict[str, Any]] = {}
    mismatches: List[str] = []

    for rel, expected_sha in UPSTREAM_SHA256_10.items():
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
        "file_count": len(UPSTREAM_SHA256_10),
        "all_matched": True,
        "files": files_report,
    }


def verify_dual_sha256_match(pre_report: Dict[str, Any], post_report: Dict[str, Any]) -> Dict[str, Any]:
    """Verify pre-run and post-run 10-file SHA-256 digests match expected and each other bit-for-bit."""
    if not (pre_report.get("all_matched") and post_report.get("all_matched")):
        raise UpstreamFingerprintError("DUAL_SHA256_PHASE_FAILED")
    drift: List[str] = []
    for rel, expected_sha in UPSTREAM_SHA256_10.items():
        pre_sha = pre_report["files"][rel]["actual_sha256"]
        post_sha = post_report["files"][rel]["actual_sha256"]
        if pre_sha != expected_sha or post_sha != expected_sha or pre_sha != post_sha:
            drift.append(rel)
    if drift:
        raise UpstreamFingerprintError(f"DUAL_SHA256_DRIFT:{drift}")
    return {
        "file_count": len(UPSTREAM_SHA256_10),
        "pre_all_matched": True,
        "post_all_matched": True,
        "pre_post_identical": True,
        "all_passed": True,
    }
