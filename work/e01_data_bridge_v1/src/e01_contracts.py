"""E01 Step 1 Core Contracts, Pre-Load Guards, OBS-01 Rational Boundary Auditor,
OBS-02 Cross-Arch Tolerance Comparator, Zero-Payload ZIP/NPY Header Inspector,
and FILL_BRIDGE_G0 Cost/Prewarm Guards.

Pure Python >= 3.9 standard library ONLY (zero third-party dependencies) so cloud Gemini
can replay all synthetic, sentinel, OBS-01, OBS-02, and tamper checks identically.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import struct
import zipfile
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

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
DOMESTIC_ALLOWED_10_SET: frozenset = frozenset(DOMESTIC_ALLOWED_10)

TRANSFER_SYMBOLS_5: frozenset = frozenset(
    {"CFFEX.IM", "CZCE.SH", "GFEX.lc", "SHFE.ao", "SHFE.br"}
)
GOLD_SILVER_2: frozenset = frozenset({"SHFE.au", "SHFE.ag"})

ALLOWED_NPZ_KEYS: frozenset = frozenset({"R", "S", "W", "T", "K_phys"})
FORBIDDEN_NPZ_KEYS: frozenset = frozenset({"I_17", "I_43", "I_89", "M_17", "M_43", "M_89"})

PROJECT_SHANGHAI_WALL_SEC = "PROJECT_SHANGHAI_WALL_SEC"
SHANGHAI_UTC_OFFSET_SEC: int = 28800
D_CUTOFF_SHANGHAI_SEC: int = 1704067200  # 2024-01-01 00:00:00 Shanghai wall clock
D_CUTOFF_UTC_SEC: int = D_CUTOFF_SHANGHAI_SEC - SHANGHAI_UTC_OFFSET_SEC  # 1704038400
D_CUTOFF_UTC_NS: int = D_CUTOFF_UTC_SEC * 1_000_000_000  # 1704038400000000000

FLOAT64_TOL: float = 1e-10
LEGACY_FLOAT32_TOL: float = 1e-6
NARROW_BOUNDARY_BAND: float = 1e-11

# Year-end Friday night session check constants (2023-12-29)
NIGHT_20231229_2100_SHANGHAI: int = 1703854800
NIGHT_20231229_2300_SHANGHAI: int = 1703862000
NIGHT_20231230_0230_SHANGHAI: int = 1703874600


class E01BoundaryError(ValueError):
    """Hard boundary / pre-load isolation violation error."""

    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.details = details or {}


class ForbiddenSymbolError(E01BoundaryError):
    pass


class ForbiddenCutoffError(E01BoundaryError):
    pass


class ForbiddenNPZKeyError(E01BoundaryError):
    pass


class PrewarmMaskViolationError(E01BoundaryError):
    pass


class CostZeroTickTrapError(E01BoundaryError):
    pass


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def canonicalize_symbol(raw: str) -> str:
    """Normalize symbol/dir/contract string (e.g. 'CZCE_OI605__2016', 'KQ.i@SHFE.ni') to 'EXCH.prod'."""
    s = str(raw or "").strip()
    if s.startswith("tianqin:"):
        s = s[len("tianqin:") :]
    if s.startswith("KQ.i@") or s.startswith("KQ.m@"):
        s = s[5:]
    if "__" in s:
        s = s.split("__", 1)[0]
    if "." not in s and "_" in s:
        parts = s.split("_", 1)
        s = f"{parts[0]}.{parts[1]}"
    if "." in s:
        exch, prod = s.split(".", 1)
        prod_clean = prod.rstrip("0123456789")
        if prod_clean:
            return f"{exch}.{prod_clean}"
    return s


def assert_d_allowed_symbol(raw_symbol: str, context: str = "e01") -> str:
    """Pre-load whitelist enforcement: rejects T5, SHFE.au/ag, and any non-D-10 symbol BEFORE path resolution."""
    canon = canonicalize_symbol(raw_symbol)
    if canon in TRANSFER_SYMBOLS_5:
        raise ForbiddenSymbolError(
            "FORBIDDEN_TRANSFER_5_SYMBOL",
            f"[{context}] Transfer T5 symbol blocked before path access: {raw_symbol!r} -> {canon!r}",
            {"raw": raw_symbol, "canonical": canon},
        )
    if canon in GOLD_SILVER_2:
        raise ForbiddenSymbolError(
            "FORBIDDEN_GOLD_SILVER_SYMBOL",
            f"[{context}] Constitutional All_15 excludes gold/silver: {raw_symbol!r} -> {canon!r}",
            {"raw": raw_symbol, "canonical": canon},
        )
    if canon not in DOMESTIC_ALLOWED_10_SET:
        raise ForbiddenSymbolError(
            "SYMBOL_NOT_IN_D_WHITELIST_10",
            f"[{context}] Symbol outside D-domain 10-symbol whitelist: {raw_symbol!r} -> {canon!r}",
            {"raw": raw_symbol, "canonical": canon},
        )
    return canon


def assert_d_cutoff_shanghai(ts: int, field_name: str = "close_ts", context: str = "e01") -> None:
    if int(ts) >= D_CUTOFF_SHANGHAI_SEC:
        raise ForbiddenCutoffError(
            "POST_2023_SHANGHAI_CUTOFF_VIOLATION",
            f"[{context}] {field_name}={ts} >= D_CUTOFF_SHANGHAI_SEC={D_CUTOFF_SHANGHAI_SEC} (2024-01-01 00:00:00).",
            {"field": field_name, "ts": int(ts), "cutoff": D_CUTOFF_SHANGHAI_SEC},
        )


def assert_d_cutoff_utc_ns(ts_ns: int, field_name: str = "datetime", context: str = "e01") -> None:
    if int(ts_ns) >= D_CUTOFF_UTC_NS:
        raise ForbiddenCutoffError(
            "POST_2023_UTC_NS_CUTOFF_VIOLATION",
            f"[{context}] {field_name}={ts_ns} >= D_CUTOFF_UTC_NS={D_CUTOFF_UTC_NS}.",
            {"field": field_name, "ts_ns": int(ts_ns), "cutoff_ns": D_CUTOFF_UTC_NS},
        )


def assert_d_dual_maturity_cutoff(
    signal_close_ts: int,
    maturity_or_exit_ts: Optional[int],
    context: str = "e01",
) -> None:
    """Enforce Gemini Reminder #1: BOTH signal_close_ts AND outcome maturity/exit_ts < 1704067200."""
    assert_d_cutoff_shanghai(signal_close_ts, field_name="signal_close_ts", context=context)
    if maturity_or_exit_ts is not None and int(maturity_or_exit_ts) >= 0:
        assert_d_cutoff_shanghai(int(maturity_or_exit_ts), field_name="maturity_or_exit_ts", context=context)


def assert_allowed_npz_key(member_name: str, context: str = "e01") -> str:
    """Pre-open guard for NPZ members: blocks retired M3 I_*/M_* keys BEFORE opening ZIP stream."""
    stem = member_name[:-4] if member_name.endswith(".npy") else member_name
    if stem in FORBIDDEN_NPZ_KEYS or stem.startswith(("I_", "M_")):
        raise ForbiddenNPZKeyError(
            "FORBIDDEN_RETIRED_IM_NPZ_KEY",
            f"[{context}] Retired M3 key '{member_name}' is physically blocked before stream open.",
            {"member": member_name, "stem": stem},
        )
    if stem not in ALLOWED_NPZ_KEYS:
        raise ForbiddenNPZKeyError(
            "UNLISTED_NPZ_KEY_BLOCKED",
            f"[{context}] NPZ key '{member_name}' not in whitelisted {sorted(ALLOWED_NPZ_KEYS)}.",
            {"member": member_name, "stem": stem},
        )
    return stem


def parse_npy_header_stream(stream: Any) -> Dict[str, Any]:
    """Pure-Python NPY v1.0/2.0/3.0 header parser reading ONLY header bytes (ZERO array payload bytes read)."""
    magic = stream.read(6)
    if magic != b"\x93NUMPY":
        raise E01BoundaryError("INVALID_NPY_MAGIC", f"Invalid .npy magic bytes: {magic!r}")
    ver = stream.read(2)
    major, minor = ver[0], ver[1]
    if major == 1:
        hlen = struct.unpack("<H", stream.read(2))[0]
        prefix_len = 10
    elif major in (2, 3):
        hlen = struct.unpack("<I", stream.read(4))[0]
        prefix_len = 12
    else:
        raise E01BoundaryError("UNSUPPORTED_NPY_VERSION", f"Unsupported .npy version {(major, minor)}")
    header_bytes = stream.read(hlen)
    header_str = header_bytes.decode("latin1" if major < 3 else "utf-8").strip()
    meta = ast.literal_eval(header_str)
    descr = str(meta["descr"])
    shape = tuple(int(x) for x in meta["shape"])
    fortran_order = bool(meta["fortran_order"])

    # Compute exact element byte width from numpy dtype string (e.g. '<f4', '<f8', '<i8', '|b1')
    digits = "".join(ch for ch in descr[2:] if ch.isdigit()) if len(descr) >= 3 else ""
    itemsize = int(digits) if digits else 0
    cols = 1
    for dim in shape[1:]:
        cols *= dim
    row_stride = cols * itemsize if shape else itemsize
    total_elements = 1
    for dim in shape:
        total_elements *= dim
    expected_payload_bytes = total_elements * itemsize

    return {
        "npy_version": f"{major}.{minor}",
        "descr": descr,
        "fortran_order": fortran_order,
        "shape": list(shape),
        "n_rows": shape[0] if shape else 0,
        "n_cols": cols if len(shape) >= 2 else (1 if len(shape) == 1 else 0),
        "itemsize_bytes": itemsize,
        "row_stride_bytes": row_stride,
        "header_total_bytes": prefix_len + hlen,
        "expected_payload_bytes": expected_payload_bytes,
        "payload_bytes_read": 0,
    }


def inspect_npz_headers_zero_payload(npz_path: Path) -> Dict[str, Any]:
    """Inspect .npz archive using ZIP central directory + allowed .npy header ONLY.

    Guarantees:
    - ZERO bytes read from I_*/M_* members (zf.open() is NEVER called on forbidden keys).
    - ZERO array payload bytes read from R/S/W/T/K_phys (only header bytes <= ~256 B read).
    """
    npz_path = Path(npz_path)
    members_report: List[Dict[str, Any]] = []
    allowed_keys_found: List[str] = []
    forbidden_keys_found: List[str] = []
    im_opens = 0
    im_bytes_read = 0
    payload_bytes_read = 0
    header_bytes_read_total = 0

    with zipfile.ZipFile(npz_path, "r") as zf:
        for zi in zf.infolist():
            fname = zi.filename
            stem = fname[:-4] if fname.endswith(".npy") else fname
            is_forbidden = stem in FORBIDDEN_NPZ_KEYS or stem.startswith(("I_", "M_"))
            is_allowed = stem in ALLOWED_NPZ_KEYS
            entry: Dict[str, Any] = {
                "filename": fname,
                "key": stem,
                "compress_type": zi.compress_type,
                "is_uncompressed_zip_stored": zi.compress_type == zipfile.ZIP_STORED,
                "file_size_bytes": zi.file_size,
                "compress_size_bytes": zi.compress_size,
                "zip_header_offset": zi.header_offset,
            }
            if is_forbidden:
                forbidden_keys_found.append(stem)
                entry.update(
                    {
                        "classification": "FORBIDDEN_RETIRED_M3_KEY",
                        "member_opened": False,
                        "bytes_read": 0,
                        "payload_bytes_read": 0,
                    }
                )
            elif is_allowed:
                allowed_keys_found.append(stem)
                assert_allowed_npz_key(fname, context=npz_path.name)
                with zf.open(zi, "r") as stream:
                    hdr = parse_npy_header_stream(stream)
                header_bytes_read_total += hdr["header_total_bytes"]
                entry.update(
                    {
                        "classification": "ALLOWED_FEATURE_BLOCK",
                        "member_opened": True,
                        "header_only_bytes_read": hdr["header_total_bytes"],
                        "payload_bytes_read": 0,
                        "npy_header": hdr,
                        "supports_byte_seek_row_slicing": (
                            zi.compress_type == zipfile.ZIP_STORED and not hdr["fortran_order"]
                        ),
                    }
                )
            else:
                entry.update(
                    {
                        "classification": "UNLISTED_KEY_UNOPENED",
                        "member_opened": False,
                        "bytes_read": 0,
                        "payload_bytes_read": 0,
                    }
                )
            members_report.append(entry)

    return {
        "file_name": npz_path.name,
        "file_size_bytes": npz_path.stat().st_size,
        "member_count": len(members_report),
        "allowed_keys_found": sorted(allowed_keys_found),
        "forbidden_keys_found": sorted(forbidden_keys_found),
        "im_member_opens": im_opens,
        "im_bytes_read": im_bytes_read,
        "payload_bytes_read": payload_bytes_read,
        "header_bytes_read_total": header_bytes_read_total,
        "all_allowed_uncompressed_seekable": all(
            m.get("supports_byte_seek_row_slicing", False)
            for m in members_report
            if m["classification"] == "ALLOWED_FEATURE_BLOCK"
        ),
        "members": members_report,
    }


def validate_prewarm_eval_mask(
    eval_window_mask: Sequence[bool],
    contract_first_real_bar_idx: int,
    prewarm_mode: str = "LEGACY_RATIO_ANCHORED_PREWARM",
) -> Dict[str, Any]:
    """Verify HARD CONSTRAINT 2: ratio-anchored index warmup bars (< first_real_bar_idx) MUST all have eval_window_mask=False."""
    if contract_first_real_bar_idx < 0 or contract_first_real_bar_idx > len(eval_window_mask):
        raise PrewarmMaskViolationError(
            "INVALID_CONTRACT_START_IDX",
            f"contract_first_real_bar_idx={contract_first_real_bar_idx} out of range for len={len(eval_window_mask)}.",
        )
    if prewarm_mode == "STRICT_SINGLE_CONTRACT_OWN_BARS" and contract_first_real_bar_idx > 0:
        raise PrewarmMaskViolationError(
            "STRICT_OWN_BARS_HAS_INDEX_PREWARM",
            f"STRICT_SINGLE_CONTRACT_OWN_BARS cannot have {contract_first_real_bar_idx} prepended index warmup bars.",
        )
    violating_indices = [
        idx for idx in range(contract_first_real_bar_idx) if bool(eval_window_mask[idx])
    ]
    if violating_indices:
        raise PrewarmMaskViolationError(
            "WARMUP_BAR_EVAL_MASK_TRUE",
            f"Index warmup bar(s) {violating_indices[:10]} illegally marked eval_window_mask=True before contract bar 0 (idx={contract_first_real_bar_idx}).",
            {"violating_indices": violating_indices[:20], "contract_first_real_bar_idx": contract_first_real_bar_idx},
        )
    return {
        "passed": True,
        "prewarm_mode": prewarm_mode,
        "n_warmup_bars": contract_first_real_bar_idx,
        "n_eval_true_bars": sum(1 for x in eval_window_mask if bool(x)),
        "violating_indices": [],
    }


def compute_leg_0t_cost_safe(
    fee_intraday_ticks: float,
    fee_overnight_ticks: float,
    tick: float,
    overnight: bool = False,
    fee_buffer_mult: float = 1.03,
    legacy_primary_1t_preset_price: Optional[float] = None,
) -> Dict[str, Any]:
    """HARD CONSTRAINT 5: Compute true 0t roundtrip cost strictly from bilateral leg fees.

    Explicitly diagnoses the data_guard.py:257-264 trap where passing slippage_ticks=0.0
    when primary_roundtrip_price is set silently returns the 1t preset price.
    """
    if tick <= 0.0:
        raise CostZeroTickTrapError("INVALID_TICK_SIZE", f"tick must be > 0, got {tick}")
    fee_ticks = float(fee_overnight_ticks) if overnight else float(fee_intraday_ticks)
    true_0t_price = fee_ticks * float(fee_buffer_mult) * float(tick)
    legacy_bug_0t_return = (
        float(legacy_primary_1t_preset_price) + max(0.0, 0.0 - 1.0) * float(tick)
        if legacy_primary_1t_preset_price is not None
        else true_0t_price
    )
    trap_detected = (
        legacy_primary_1t_preset_price is not None
        and abs(legacy_bug_0t_return - true_0t_price) > 1e-12
    )
    return {
        "true_0t_roundtrip_price": true_0t_price,
        "legacy_data_guard_0t_bug_price": legacy_bug_0t_return,
        "legacy_1t_preset_trap_detected": trap_detected,
        "trap_excess_price": legacy_bug_0t_return - true_0t_price,
    }


def _to_exact_fraction(val: Any) -> Fraction:
    if isinstance(val, Fraction):
        return val
    if isinstance(val, int):
        return Fraction(val, 1)
    if isinstance(val, Decimal):
        return Fraction(val)
    # Use decimal string representation so e.g. 0.3 -> Fraction(3, 10) instead of binary float noise
    return Fraction(str(val))


def audit_first_passage_boundary_rational(
    side: int,
    origin_price: Any,
    bar_high: Any,
    bar_low: Any,
    atr60: Any,
    cost_price: Any,
    up_thr: Any = "1.5",
    down_thr: Any = "1.0",
    narrow_band: float = NARROW_BOUNDARY_BAND,
    scale_factor: Any = "1",
) -> Dict[str, Any]:
    """OBS-01 High-precision rational boundary auditor.

    Compares IEEE-754 float64 evaluation (after scaling by scale_factor) against exact
    rational Fraction evaluation (invariant to non-dyadic scale factors like k=0.3 or k=13.7).
    """
    if side not in (-1, 1):
        raise E01BoundaryError("INVALID_SIDE", f"side must be +1 or -1, got {side}")

    # 1. Exact rational computation (completely scale-invariant!)
    k_q = _to_exact_fraction(scale_factor)
    p_q = _to_exact_fraction(origin_price) * k_q
    h_q = _to_exact_fraction(bar_high) * k_q
    l_q = _to_exact_fraction(bar_low) * k_q
    a_q = _to_exact_fraction(atr60) * k_q
    c_q = _to_exact_fraction(cost_price) * k_q
    up_q = _to_exact_fraction(up_thr)
    dn_q = _to_exact_fraction(down_thr)
    if a_q <= 0:
        raise E01BoundaryError("ZERO_OR_NEG_ATR", "ATR60 must be > 0")

    f_q = h_q if side == 1 else l_q
    d_q = l_q if side == 1 else h_q
    u_exact = (side * (f_q - p_q) - c_q) / a_q
    d_price_exact = (side * (p_q - d_q)) / a_q
    c_over_a_exact = c_q / a_q

    hit_up_exact = u_exact >= up_q
    hit_dn_exact = d_price_exact >= dn_q
    if hit_up_exact and not hit_dn_exact:
        state_exact = "CLEAN_ADVANCE"
    elif hit_dn_exact and not hit_up_exact:
        state_exact = "EARLY_BREAKDOWN"
    elif hit_up_exact and hit_dn_exact:
        state_exact = "DUAL_TOUCH"
    else:
        state_exact = "NEITHER"

    # 2. IEEE-754 float64 computation after non-dyadic scaling
    k_f = float(k_q)
    p_f = float(origin_price) * k_f
    h_f = float(bar_high) * k_f
    l_f = float(bar_low) * k_f
    a_f = float(atr60) * k_f
    c_f = float(cost_price) * k_f
    up_f = float(up_q)
    dn_f = float(dn_q)

    f_f = h_f if side == 1 else l_f
    d_f = l_f if side == 1 else h_f
    u_f64 = (float(side) * (f_f - p_f) - c_f) / a_f
    d_price_f64 = (float(side) * (p_f - d_f)) / a_f
    c_over_a_f64 = c_f / a_f

    hit_up_f64 = u_f64 >= up_f
    hit_dn_f64 = d_price_f64 >= dn_f
    if hit_up_f64 and not hit_dn_f64:
        state_f64 = "CLEAN_ADVANCE"
    elif hit_dn_f64 and not hit_up_f64:
        state_f64 = "EARLY_BREAKDOWN"
    elif hit_up_f64 and hit_dn_f64:
        state_f64 = "DUAL_TOUCH"
    else:
        state_f64 = "NEITHER"

    near_boundary = (
        abs(u_f64 - up_f) <= narrow_band
        or abs(d_price_f64 - dn_f) <= narrow_band
        or abs(c_over_a_f64 - dn_f) <= narrow_band
    )
    f64_vs_exact_mismatch = state_f64 != state_exact

    return {
        "scale_factor": str(scale_factor),
        "u_f64": u_f64,
        "u_exact_fraction": f"{u_exact.numerator}/{u_exact.denominator}",
        "d_price_f64": d_price_f64,
        "d_price_exact_fraction": f"{d_price_exact.numerator}/{d_price_exact.denominator}",
        "c_over_a_exact_fraction": f"{c_over_a_exact.numerator}/{c_over_a_exact.denominator}",
        "state_f64": state_f64,
        "state_exact_rational": state_exact,
        "near_boundary_triggered": near_boundary,
        "f64_boundary_flip_caught": f64_vs_exact_mismatch,
        "resolved_authoritative_state": state_exact if (near_boundary or f64_vs_exact_mismatch) else state_f64,
    }


def compare_cross_arch(
    orig: Any,
    replay: Any,
    exclude_fields: Iterable[str] = (),
    atol: float = FLOAT64_TOL,
    rtol: float = FLOAT64_TOL,
) -> Dict[str, Any]:
    """OBS-02 Cross-architecture comparator:
    - Excludes declared non-deterministic fields.
    - Requires 100% exact equality on all keys, list lengths, and discrete types (str/bool/int/None).
    - Checks all continuous floats within |a - b| <= atol + rtol * max(|a|, |b|).
    """
    excl = set(exclude_fields)
    discrete_errors: List[Dict[str, Any]] = []
    float_errors: List[Dict[str, Any]] = []
    stats = {"n_discrete_checked": 0, "n_floats_checked": 0, "max_abs_diff": 0.0, "max_rel_diff": 0.0}

    def _walk(a: Any, b: Any, path: str) -> None:
        if type(a) is bool or type(b) is bool:
            stats["n_discrete_checked"] += 1
            if type(a) is not type(b) or a != b:
                discrete_errors.append({"path": path, "code": "DISCRETE_BOOL_MISMATCH", "orig": a, "replay": b})
            return

        if isinstance(a, dict) and isinstance(b, dict):
            ka = {k for k in a.keys() if k not in excl}
            kb = {k for k in b.keys() if k not in excl}
            if ka != kb:
                discrete_errors.append(
                    {
                        "path": path,
                        "code": "DISCRETE_KEY_SET_MISMATCH",
                        "missing_in_replay": sorted(ka - kb)[:10],
                        "extra_in_replay": sorted(kb - ka)[:10],
                    }
                )
            for k in sorted(ka & kb):
                _walk(a[k], b[k], f"{path}.{k}" if path else str(k))
            return

        if isinstance(a, list) and isinstance(b, list):
            if len(a) != len(b):
                discrete_errors.append(
                    {"path": path, "code": "DISCRETE_LIST_LEN_MISMATCH", "orig_len": len(a), "replay_len": len(b)}
                )
                return
            for i, (xa, xb) in enumerate(zip(a, b)):
                _walk(xa, xb, f"{path}[{i}]")
            return

        if isinstance(a, int) and isinstance(b, int):
            stats["n_discrete_checked"] += 1
            if a != b:
                discrete_errors.append({"path": path, "code": "DISCRETE_INT_MISMATCH", "orig": a, "replay": b})
            return

        if isinstance(a, float) and isinstance(b, float):
            stats["n_floats_checked"] += 1
            if not (math.isfinite(a) and math.isfinite(b)):
                float_errors.append({"path": path, "code": "NON_FINITE_FLOAT", "orig": str(a), "replay": str(b)})
                return
            abs_d = abs(a - b)
            scale = max(abs(a), abs(b))
            rel_d = abs_d / scale if scale > 0.0 else abs_d
            if abs_d > stats["max_abs_diff"]:
                stats["max_abs_diff"] = abs_d
            if rel_d > stats["max_rel_diff"]:
                stats["max_rel_diff"] = rel_d
            if abs_d > atol + rtol * scale:
                float_errors.append(
                    {
                        "path": path,
                        "code": "CONTINUOUS_FLOAT_TOL_EXCEEDED",
                        "orig": a,
                        "replay": b,
                        "abs_diff": abs_d,
                        "rel_diff": rel_d,
                        "atol": atol,
                        "rtol": rtol,
                    }
                )
            return

        # Any other discrete scalar or mismatched types (e.g. int vs float, str vs str, None)
        stats["n_discrete_checked"] += 1
        if type(a) is not type(b) or a != b:
            discrete_errors.append(
                {
                    "path": path,
                    "code": "DISCRETE_VALUE_OR_TYPE_MISMATCH",
                    "orig_type": type(a).__name__,
                    "replay_type": type(b).__name__,
                    "orig": a,
                    "replay": b,
                }
            )

    _walk(orig, replay, "")
    passed = len(discrete_errors) == 0 and len(float_errors) == 0
    return {
        "passed": passed,
        "atol": atol,
        "rtol": rtol,
        "n_discrete_checked": stats["n_discrete_checked"],
        "n_floats_checked": stats["n_floats_checked"],
        "max_abs_diff": stats["max_abs_diff"],
        "max_rel_diff": stats["max_rel_diff"],
        "discrete_error_count": len(discrete_errors),
        "float_error_count": len(float_errors),
        "discrete_errors": discrete_errors[:20],
        "float_errors": float_errors[:20],
    }
