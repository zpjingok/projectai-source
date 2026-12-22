"""Runtime firewall (sys.addaudithook), DISCOVERY_INTERFACE_V2 view guard (NB-L3-EXT01-01..03), and AST scanner.

Pure Python 3.9+ standard library only.
"""

from __future__ import annotations

import ast
import datetime as dt
import json
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

from .binding import (
    DISCOVERY_DEFAULT_VIEWS_V0_V5,
    DISCOVERY_EXPLICIT_REF_VIEWS,
    DISCOVERY_FORBIDDEN_VIEWS,
    EXPECTED_DAILY_MA60_CLASSIFICATION,
    FORBIDDEN_IMAGE_CHART_EXTS,
    FORBIDDEN_IMPORT_MODULES,
    FORBIDDEN_SOURCE_TOKENS,
    P2_FORBIDDEN_SEQUENTIAL_FIELDS_6,
    POSTHOC_ONLY_COLUMNS,
    R21_EXPECTED_BASELINE,
    SEMANTIC_LAYERS_ENUM_4,
)

_HOOK_LOCK = threading.Lock()
_HOOK_INSTALLED = False
_ACTIVE_FIREWALL: Optional["LifecycleRuntimeFirewall"] = None

_WRITE_OPEN_MODES = frozenset({"w", "a", "x", "+"})
_WRITE_OS_FLAGS = (
    getattr(os, "O_WRONLY", 0)
    | getattr(os, "O_RDWR", 0)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)
_SYSTEM_RUNTIME_READ_PREFIXES: Tuple[str, ...] = (
    "/dev/null", "/dev/urandom", "/dev/random",
    "/etc/localtime", "/private/etc/localtime",
    "/usr/share/zoneinfo", "/var/db/timezone", "/private/var/db/timezone",
    "/System/Library", "/Library/Frameworks", "/usr/lib", "/usr/share", "/lib", "/lib64",
    "/opt/homebrew",
)
_ALWAYS_FORBIDDEN_TOKENS: Tuple[str, ...] = (
    "market-data",
    "strategy-research-v2",
    "triage_samples_pool.json",
    "triage_bars",
    "trg-0130.json",
    "quant_lib",
    "live_monitor",
    "curated/mt4",
    "/mt4/",
    "oot_2025",
    "vault_2026",
    "handoff/",
    "evo_d13_g0_base30_v1/private_local",
    "evo_d13_l2_pool30_v1/private_local",
    "evo_d13_l2_step3a_entry30_v1/private_local",
)


class FirewallError(PermissionError):
    def __init__(self, code: str, category: str, detail: str = "") -> None:
        super().__init__(f"{code} [{category}]: {detail}" if detail else f"{code} [{category}]")
        self.code = code
        self.category = category
        self.detail = detail


def _global_audit_hook(event: str, args: Tuple[Any, ...]) -> None:
    fw = _ACTIVE_FIREWALL
    if fw is not None:
        fw.handle_event(event, args)


def _ensure_hook_installed() -> None:
    global _HOOK_INSTALLED
    with _HOOK_LOCK:
        if not _HOOK_INSTALLED:
            sys.addaudithook(_global_audit_hook)
            _HOOK_INSTALLED = True


def _collect_runtime_roots() -> Tuple[Path, ...]:
    cands = [
        sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix,
        os.path.dirname(os.__file__), os.path.dirname(sys.executable),
    ]
    for p in sys.path:
        if p and os.path.isdir(p):
            s = str(Path(p).resolve())
            if any(k in s for k in ("site-packages", "lib/python", ".venv", "Frameworks/Python", "Library/Developer")):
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


class LifecycleRuntimeFirewall:
    """Process-wide runtime path firewall for D13-L-LIFECYCLE-PRE20-01."""

    def __init__(
        self,
        *,
        card_root: Path,
        repo_root: Optional[Path] = None,
        allowed_read_files: Iterable[Path] = (),
        allowed_read_dirs: Iterable[Path] = (),
        access_log_path: Optional[Path] = None,
    ) -> None:
        self.card_root = Path(card_root).resolve()
        self.repo_root = Path(repo_root).resolve() if repo_root is not None else None
        self.runtime_roots = _collect_runtime_roots()
        self.allowed_read_files: FrozenSet[Path] = frozenset(Path(p).resolve() for p in allowed_read_files)
        self.allowed_read_dirs: Tuple[Path, ...] = tuple(Path(p).resolve() for p in allowed_read_dirs)
        self.access_log_path = Path(access_log_path).resolve() if access_log_path is not None else None

        self.stage: str = "lifecycle_build"
        self._in_hook = False
        self._sentinel_mode = False
        self.counts: Dict[str, Dict[str, int]] = {}
        self.expected_sentinels: List[Dict[str, Any]] = []
        self.unexpected_denials: List[Dict[str, Any]] = []
        self.opened_whitelisted_rel: List[str] = []

    def _sanitize_rel(self, resolved: Path, raw_path: str) -> str:
        for prefix, root in (("CARD", self.card_root), ("", self.repo_root)):
            if root is not None:
                try:
                    rel = resolved.relative_to(root).as_posix()
                    return f"{prefix}/{rel}" if prefix else rel
                except ValueError:
                    pass
        parts = [p for p in raw_path.replace("\\", "/").split("/") if p]
        return "/".join(parts[-3:]) if len(parts) > 3 else raw_path

    def _write_log(self, rec: Dict[str, Any]) -> None:
        if self.access_log_path is None:
            return
        try:
            self.access_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.access_log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _record(self, decision: str, category: str, code: str, target_rel: str) -> None:
        st = self.counts.setdefault(self.stage, {})
        key = f"{decision}:{category}"
        st[key] = st.get(key, 0) + 1
        rec = {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stage": self.stage,
            "decision": decision,
            "category": category,
            "code": code,
            "target": target_rel,
            "sentinel": self._sentinel_mode,
        }
        if decision == "DENY":
            self._write_log(rec)
            if self._sentinel_mode:
                self.expected_sentinels.append(rec)
            else:
                self.unexpected_denials.append(rec)
        elif category == "open_whitelisted_file":
            self.opened_whitelisted_rel.append(target_rel)
            self._write_log(rec)

    def _deny(self, code: str, category: str, detail: str) -> None:
        self._record("DENY", category, code, detail)
        raise FirewallError(code, category, detail)

    @staticmethod
    def _decode_path(raw: Any) -> Optional[str]:
        if raw is None or isinstance(raw, int):
            return None
        if isinstance(raw, (bytes, os.PathLike)):
            return os.fsdecode(raw)
        return raw if isinstance(raw, str) else None

    def _is_runtime_path(self, resolved: Path) -> bool:
        s = str(resolved)
        if any(s == p or s.startswith(p + "/") for p in _SYSTEM_RUNTIME_READ_PREFIXES):
            return True
        return any(_is_under(resolved, rr) for rr in self.runtime_roots)

    def _check_path(self, raw_path: str, *, is_write: bool, category: str) -> None:
        norm_raw = raw_path.replace("\\", "/")
        if ".." in norm_raw.split("/"):
            self._deny("DENY_PATH_ESCAPE", category, "parent_traversal")
        p_obj = Path(raw_path)
        if not p_obj.is_absolute():
            p_obj = Path(os.getcwd()) / p_obj
        try:
            resolved = p_obj.resolve()
        except OSError:
            resolved = Path(os.path.abspath(str(p_obj)))

        target_rel = self._sanitize_rel(resolved, raw_path)
        low_raw = norm_raw.lower()
        low_res = str(resolved).replace("\\", "/").lower()
        for tok in _ALWAYS_FORBIDDEN_TOKENS:
            if tok in low_raw or tok in low_res:
                self._deny("DENY_FORBIDDEN_DOMAIN", category, tok)

        in_card = _is_under(resolved, self.card_root)
        if is_write:
            if not in_card:
                self._deny("DENY_WRITE_OUTSIDE_CARD", category, target_rel)
            if resolved.suffix.lower() in FORBIDDEN_IMAGE_CHART_EXTS:
                self._deny("DENY_IMAGE_OR_CHART_WRITE", category, target_rel)
            self._record("ALLOW", f"{category}_write", "ALLOW", target_rel)
            return
        if in_card:
            self._record("ALLOW", f"{category}_card", "ALLOW", target_rel)
            return
        if category == "open" and resolved in self.allowed_read_files:
            if p_obj.is_symlink():
                self._deny("DENY_SYMLINK_INPUT", category, target_rel)
            self._record("ALLOW", "open_whitelisted_file", "ALLOW", target_rel)
            return
        if any(_is_under(resolved, rd) for rd in self.allowed_read_dirs):
            self._record("ALLOW", f"{category}_whitelisted_dir", "ALLOW", target_rel)
            return
        if self._is_runtime_path(resolved):
            self._record("ALLOW", f"{category}_runtime", "ALLOW", target_rel)
            return
        self._deny("DENY_OUTSIDE_FIREWALL", category, target_rel)

    def handle_event(self, event: str, args: Tuple[Any, ...]) -> None:
        if self._in_hook:
            return
        self._in_hook = True
        try:
            if event in ("socket.connect", "socket.bind", "socket.getaddrinfo", "socket.create_connection", "urllib.Request", "http.client.connect"):
                self._deny("DENY_NETWORK", "network", event)
            elif event in ("os.symlink", "os.link"):
                self._deny("DENY_SYMLINK", "filesystem", event)
            elif event in ("os.system", "os.spawn", "os.exec", "os.fork", "subprocess.Popen", "os.posix_spawn"):
                self._deny("DENY_SUBPROCESS", "subprocess", event)
            elif event == "open":
                raw_path = self._decode_path(args[0]) if args else None
                if raw_path is None:
                    return
                mode = str(args[1]) if len(args) >= 2 and args[1] is not None else "r"
                flags = int(args[2]) if len(args) >= 3 and isinstance(args[2], int) else 0
                is_write = any(ch in mode for ch in _WRITE_OPEN_MODES) or bool(flags & _WRITE_OS_FLAGS)
                self._check_path(raw_path, is_write=is_write, category="open")
            elif event in ("os.listdir", "os.scandir", "glob.glob"):
                raw_path = self._decode_path(args[0]) if args else "."
                self._check_path(raw_path or ".", is_write=False, category="dir_list")
            elif event in ("os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.replace", "os.truncate", "shutil.copyfile"):
                for a in args[:2]:
                    raw_path = self._decode_path(a)
                    if raw_path is not None:
                        self._check_path(raw_path, is_write=True, category="fs_write")
        finally:
            self._in_hook = False

    @contextmanager
    def active_scope(self, stage: str = "lifecycle_build") -> Iterator["LifecycleRuntimeFirewall"]:
        global _ACTIVE_FIREWALL
        _ensure_hook_installed()
        prev_fw = _ACTIVE_FIREWALL
        prev_stage = self.stage
        self.stage = stage
        _ACTIVE_FIREWALL = self
        try:
            yield self
        finally:
            _ACTIVE_FIREWALL = prev_fw
            self.stage = prev_stage

    def run_sentinel_probes(self) -> Dict[str, Any]:
        base = self.repo_root if self.repo_root is not None else self.card_root
        probes: List[Dict[str, Any]] = []
        self._sentinel_mode = True
        try:
            cases = [
                ("block_market_data", lambda: open(base / "market-data/tq-pro-archive/README.md", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_triage_pool", lambda: open(base / "quant_lib/diagnostics/triage_samples_pool.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_triage_bar", lambda: open(base / "quant_lib/diagnostics/triage_bars/TRG-0130.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_h20_samples", lambda: open(base / "strategy-research-v2/index.json", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_handoff", lambda: open(base / "handoff/lifecycle_to_batch5_20261216/D13-L-LIFECYCLE-PRE20-01_V1.0_ANTIGRAVITY.md", "rb"), "DENY_FORBIDDEN_DOMAIN"),
                ("block_write_outside_card", lambda: open("/tmp/d13_l_probe.tmp", "w"), "DENY_WRITE_OUTSIDE_CARD"),
                ("block_png_write_in_card", lambda: open(self.card_root / "private_local/tmp/probe.png", "wb"), "DENY_IMAGE_OR_CHART_WRITE"),
            ]
            for name, fn, exp_code in cases:
                try:
                    fn()
                    probes.append({"probe": name, "expected_code": exp_code, "actual_code": "UNBLOCKED", "passed": False})
                except PermissionError as exc:
                    act = getattr(exc, "code", type(exc).__name__)
                    probes.append({"probe": name, "expected_code": exp_code, "actual_code": act, "passed": act == exp_code})
        finally:
            self._sentinel_mode = False
        return {
            "probes_total": len(probes),
            "probes_passed": sum(1 for p in probes if p["passed"]),
            "all_passed": all(p["passed"] for p in probes),
            "probes": probes,
        }


# ---------------------------------------------------------------------------
# NB-L3-EXT01-01..03 Full Interface & Feature View Validation
# ---------------------------------------------------------------------------

def validate_discovery_interface_v2(
    di_v2: Dict[str, Any],
    *,
    semantic_layers_enum: Sequence[str],
    daily_ma60_classification: str,
    r21_actual: Dict[str, int],
) -> Dict[str, Any]:
    """Enforce NB-L3-EXT01-01..03 with zero heuristic shortcuts."""
    errors: List[str] = []
    field_reg = di_v2.get("field_registry", {})
    if not isinstance(field_reg, dict) or not field_reg:
        errors.append("MISSING_FIELD_REGISTRY")
        return {"passed": False, "errors": errors}

    # NB-L3-EXT01-01: EVERY field in V0..V5 must be FOUNDATION_PRIMITIVE & ALLOWED
    v0_v5_set = set(DISCOVERY_DEFAULT_VIEWS_V0_V5)
    v0_v5_checked = 0
    for fname, meta in sorted(field_reg.items()):
        if not isinstance(meta, dict):
            errors.append(f"BAD_FIELD_META:{fname}")
            continue
        view = meta.get("view")
        sem = meta.get("semantic_layer")
        perm = meta.get("learning_permission")
        if view in v0_v5_set:
            v0_v5_checked += 1
            if sem != "FOUNDATION_PRIMITIVE":
                errors.append(f"NB_EXT01_01_BAD_SEMANTIC_LAYER:{fname}:{view}:{sem}")
            if perm != "ALLOWED":
                errors.append(f"NB_EXT01_01_BAD_PERMISSION:{fname}:{view}:{perm}")
            # Explicit guard against reference/anchor leak (e.g. actk_10 in V1)
            if fname.startswith(("actk_", "rolk_", "totk_", "wlen_", "contrib_k_", "rwin_", "temp_")):
                errors.append(f"NB_EXT01_01_ANCHOR_FIELD_IN_V0_V5:{fname}:{view}")
        elif view == "V8_AUDIT_ONLY":
            if perm == "ALLOWED":
                errors.append(f"V8_AUDIT_ONLY_ALLOWED:{fname}")

    if v0_v5_checked != 440:
        errors.append(f"NB_EXT01_01_V0_V5_COUNT_MISMATCH:{v0_v5_checked}!=440")

    # NB-L3-EXT01-02: exact 6 p2 forbidden fields, exact 4 semantic layers, daily_ma60 STRUCTURAL_WARMUP_LIMIT
    p2_forb = di_v2.get("p2_forbidden_sequential_fields", [])
    if not isinstance(p2_forb, list) or set(p2_forb) != set(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6) or len(p2_forb) != 6:
        errors.append(f"NB_EXT01_02_P2_FORBIDDEN_MISMATCH:{p2_forb}")
    if tuple(semantic_layers_enum) != SEMANTIC_LAYERS_ENUM_4 or len(set(semantic_layers_enum)) != 4:
        errors.append(f"NB_EXT01_02_SEMANTIC_LAYERS_MISMATCH:{semantic_layers_enum}")
    if daily_ma60_classification != EXPECTED_DAILY_MA60_CLASSIFICATION:
        errors.append(f"NB_EXT01_02_DAILY_MA60_LABEL:{daily_ma60_classification}")

    # NB-L3-EXT01-03: R21 cross-segment baseline exact cross-assertion
    for k, exp_v in R21_EXPECTED_BASELINE.items():
        act_v = r21_actual.get(k)
        if type(act_v) is not int or act_v != exp_v:
            errors.append(f"NB_EXT01_03_R21_MISMATCH:{k}:{act_v}!={exp_v}")

    return {
        "v0_v5_fields_checked": v0_v5_checked,
        "total_registered_fields": len(field_reg),
        "nb_l3_ext01_01_passed": not any(e.startswith("NB_EXT01_01") for e in errors),
        "nb_l3_ext01_02_passed": not any(e.startswith("NB_EXT01_02") for e in errors),
        "nb_l3_ext01_03_passed": not any(e.startswith("NB_EXT01_03") for e in errors),
        "error_count": len(errors),
        "errors": errors,
        "passed": len(errors) == 0,
    }


def validate_predictor_features(
    feature_names: Sequence[str],
    *,
    allowlist_contract: Dict[str, Any],
    allow_explicit_reference: bool = False,
    forbid_sequential_p2: bool = False,
) -> List[str]:
    """Reject unregistered, V8_AUDIT_ONLY, posthoc-only, unapproved V6/V7, or P2-forbidden fields."""
    v0_v5 = set(allowlist_contract["v0_v5_allowed_fields"])
    v6_v7 = set(allowlist_contract["v6_v7_explicit_reference_fields"])
    v8 = set(allowlist_contract["v8_forbidden_audit_fields"])
    derived_ok = set(allowlist_contract["causal_derived_allowed_fields"])
    posthoc_ban = set(allowlist_contract["posthoc_forbidden_fields"]) | set(POSTHOC_ONLY_COLUMNS)
    p2_ban = set(allowlist_contract["p2_forbidden_sequential_fields"]) | set(P2_FORBIDDEN_SEQUENTIAL_FIELDS_6)

    validated: List[str] = []
    for col in feature_names:
        c = str(col)
        if c in v8:
            raise FirewallError("DENY_V8_AUDIT_FIELD_IN_PREDICTOR", "feature_guard", c)
        if c in posthoc_ban or c.startswith(("posthoc_", "fwd_", "future_", "real_y")):
            raise FirewallError("DENY_POSTHOC_FIELD_IN_PREDICTOR", "feature_guard", c)
        if forbid_sequential_p2 and (c in p2_ban or any(tok in c for tok in p2_ban)):
            raise FirewallError("DENY_SEQUENTIAL_FIELD_IN_P2", "feature_guard", c)
        if c in v6_v7:
            if not allow_explicit_reference:
                raise FirewallError("DENY_IMPLICIT_REFERENCE_VIEW_FIELD", "feature_guard", c)
            validated.append(c)
            continue
        if c in v0_v5 or c in derived_ok:
            validated.append(c)
            continue
        raise FirewallError("DENY_UNREGISTERED_PREDICTOR_FIELD", "feature_guard", c)
    return validated


def audit_src_ast_firewall(card_root: Path) -> Dict[str, Any]:
    """Static AST firewall: forbid torch/lightgbm/GPU/network/market-data/quant_lib/triage & image files."""
    card_root = Path(card_root).resolve()
    violations: List[Dict[str, str]] = []
    scanned = 0
    for fp in sorted((card_root / "src").rglob("*.py")):
        rel = fp.relative_to(card_root).as_posix()
        if "__pycache__" in rel:
            continue
        scanned += 1
        src = fp.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            mods: List[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    mods = [node.module]
            for m in mods:
                if any(m == pref or m.startswith(pref + ".") for pref in FORBIDDEN_IMPORT_MODULES):
                    violations.append({"file": rel, "rule": "FORBIDDEN_IMPORT", "detail": m})
        if rel not in ("src/binding.py", "src/input_firewall.py", "src/y01_y20_acceptance.py"):
            for tok in FORBIDDEN_SOURCE_TOKENS:
                if tok in src:
                    violations.append({"file": rel, "rule": "FORBIDDEN_SOURCE_TOKEN", "detail": tok})
            if rel == "src/price_waves.py":
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        v = node.value
                        if any(v.startswith(p) for p in ("slope_raw_", "vel_p30_", "accel_", "fan_cov_", "me_pullback_")):
                            violations.append({"file": rel, "rule": "PURE_PRICE_WAVE_MA_CONTAMINATION", "detail": v})

    # Zero image / chart files anywhere in card_root
    image_files: List[str] = []
    for fp in sorted(card_root.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(card_root).as_posix()
        if "_verify_tamper_tmp" in rel.split("/"):
            continue
        if fp.suffix.lower() in FORBIDDEN_IMAGE_CHART_EXTS:
            image_files.append(rel)
            violations.append({"file": rel, "rule": "FORBIDDEN_IMAGE_OR_CHART_FILE", "detail": fp.suffix.lower()})

    return {
        "files_scanned": scanned,
        "image_or_chart_files": image_files,
        "image_or_chart_file_count": len(image_files),
        "violation_count": len(violations),
        "violations": violations,
        "passed": len(violations) == 0,
    }
