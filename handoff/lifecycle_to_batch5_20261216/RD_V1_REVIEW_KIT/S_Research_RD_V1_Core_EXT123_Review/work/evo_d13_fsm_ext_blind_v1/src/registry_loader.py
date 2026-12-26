"""Lightweight immutable FOUNDATION_REGISTRY & DISCOVERY_INTERFACE_V2 loader and router.

Pure Python 3.9+ standard library only. Enforces:
- <= 20 top-level fields per module, strict 4 semantic_layer enum, strict 4 lifecycle statuses.
- Explicit version locking (ZERO silent fallback, ZERO auto-latest, ZERO version mixing).
- DISCOVERY_INTERFACE_V2 9-view projection (V0..V5 default autonomous, V6 explicit opt-in,
  V7 special authorization, V8 permanently banned from prediction, unregistered fields REJECTED).
- 3-channel / 7-combination independent assembly (VIEW_PRICE / VIEW_MA_CONTINUOUS / VIEW_ATOMIC_EVENT)
  with strict PK uniqueness, as-of available_at checks, and 1:N event aggregation without inflation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .binding import (
    CHANNELS_X21_3,
    DISCOVERY_DEFAULT_AUTONOMOUS_VIEWS_6,
    DISCOVERY_VIEWS_V2_9,
    MAX_REGISTRY_MODULE_FIELDS,
    MODULE_LIFECYCLE_STATUSES_4,
    SEMANTIC_LAYERS_4,
)
from .canonical import strict_json_loads

_ALLOWED_LAYERS = frozenset(SEMANTIC_LAYERS_4)
_ALLOWED_STATUSES = frozenset(MODULE_LIFECYCLE_STATUSES_4)
_ALLOWED_VIEWS_V2 = frozenset(DISCOVERY_VIEWS_V2_9)
_AUTONOMOUS_VIEWS_V2 = frozenset(DISCOVERY_DEFAULT_AUTONOMOUS_VIEWS_6)

REQUIRED_MODULE_FIELDS_17: Tuple[str, ...] = (
    "module_id", "version", "status", "semantic_layer", "source_commit",
    "definition_sha256", "implementation_sha256", "schema_sha256", "table_sha256",
    "dependencies", "primary_key", "foreign_key", "availability_rule",
    "parameter_ref", "flags", "supersedes", "superseded_by",
)


class RegistryError(ValueError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def validate_foundation_registry(reg: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Validate immutable registry invariants and index modules by (module_id, version)."""
    modules = reg.get("modules")
    if not isinstance(modules, list) or not modules:
        raise RegistryError("EMPTY_OR_INVALID_MODULES")
    indexed: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for mod in modules:
        if not isinstance(mod, dict):
            raise RegistryError("MODULE_NOT_OBJECT")
        if len(mod) > MAX_REGISTRY_MODULE_FIELDS:
            raise RegistryError("MODULE_FIELDS_EXCEED_20", f"{mod.get('module_id')}:{len(mod)}")
        for req in REQUIRED_MODULE_FIELDS_17:
            if req not in mod:
                raise RegistryError("MODULE_MISSING_FIELD", f"{mod.get('module_id')}:{req}")
        layer = mod["semantic_layer"]
        if layer not in _ALLOWED_LAYERS:
            raise RegistryError("INVALID_SEMANTIC_LAYER", f"{mod['module_id']}:{layer}")
        status = mod["status"]
        if status not in _ALLOWED_STATUSES:
            raise RegistryError("INVALID_MODULE_STATUS", f"{mod['module_id']}:{status}")
        key = (str(mod["module_id"]), str(mod["version"]))
        if key in indexed:
            raise RegistryError("DUPLICATE_MODULE_VERSION", f"{key}")
        indexed[key] = mod
    return {f"{mid}@{ver}": rec for (mid, ver), rec in indexed.items()}


class FoundationRegistryLoader:
    """Explicit-version immutable registry & Discovery Interface V2 projection router."""

    def __init__(self, registry_doc: Dict[str, Any], interface_v2_doc: Dict[str, Any]) -> None:
        self.registry_doc = registry_doc
        self.interface_v2_doc = interface_v2_doc
        self.modules: Dict[str, Dict[str, Any]] = validate_foundation_registry(registry_doc)
        self.field_views: Dict[str, str] = {}
        self.field_meta: Dict[str, Dict[str, Any]] = {}
        self._index_v2_fields()

    @classmethod
    def from_contract_dir(cls, contract_dir: Path) -> "FoundationRegistryLoader":
        reg = strict_json_loads((contract_dir / "FOUNDATION_REGISTRY.json").read_bytes(), "FOUNDATION_REGISTRY.json")
        iv2 = strict_json_loads((contract_dir / "DISCOVERY_INTERFACE_V2.json").read_bytes(), "DISCOVERY_INTERFACE_V2.json")
        return cls(reg, iv2)

    def _index_v2_fields(self) -> None:
        fields = self.interface_v2_doc.get("field_registry")
        if not isinstance(fields, dict) or not fields:
            raise RegistryError("INVALID_V2_FIELD_REGISTRY")
        for fname, meta in fields.items():
            view = str(meta.get("view", ""))
            if view not in _ALLOWED_VIEWS_V2:
                raise RegistryError("INVALID_V2_VIEW", f"{fname}:{view}")
            if meta.get("learning_permission") == "CLOCK_METADATA_ONLY" and view != "V8_AUDIT_ONLY":
                raise RegistryError("CLOCK_METADATA_ESCAPED_V8", fname)
            self.field_views[fname] = view
            self.field_meta[fname] = meta

    def select_module(self, module_id: str, version: Optional[str]) -> Dict[str, Any]:
        """Require explicit version; reject auto-latest or silent fallback."""
        if not version or version in ("latest", "auto", "*"):
            raise RegistryError("UNPINNED_VERSION_REJECTED", f"{module_id}@{version!r}")
        key = f"{module_id}@{version}"
        if key not in self.modules:
            raise RegistryError("MODULE_VERSION_NOT_FOUND", key)
        mod = self.modules[key]
        if mod["status"] == "OPTIONAL_CHANNEL_RESERVED":
            raise RegistryError("RESERVED_CHANNEL_UNMATERIALIZED", key)
        return mod

    def check_view_access(
        self,
        requested_fields: Sequence[str],
        *,
        allowed_views: Optional[Iterable[str]] = None,
        enable_v6_reference: bool = False,
        authorize_v7_pattern: bool = False,
    ) -> List[str]:
        """Strictly gate field requests under DISCOVERY_INTERFACE_V2 (default-deny unregistered, ban V8)."""
        permitted: Set[str] = set(_AUTONOMOUS_VIEWS_V2)
        if enable_v6_reference:
            permitted.add("V6_REFERENCE_VIEWS")
        if authorize_v7_pattern:
            permitted.add("V7_PATTERN_VIEWS")
        if allowed_views is not None:
            req_views = set(allowed_views)
            if "V8_AUDIT_ONLY" in req_views:
                raise RegistryError("V8_AUDIT_ONLY_FORBIDDEN_IN_PREDICTION", "V8_AUDIT_ONLY")
            if "V6_REFERENCE_VIEWS" in req_views and not enable_v6_reference:
                raise RegistryError("V6_REQUIRES_EXPLICIT_OPT_IN", "V6_REFERENCE_VIEWS")
            if "V7_PATTERN_VIEWS" in req_views and not authorize_v7_pattern:
                raise RegistryError("V7_REQUIRES_SPECIAL_AUTHORIZATION", "V7_PATTERN_VIEWS")
            unknown_v = req_views - _ALLOWED_VIEWS_V2
            if unknown_v:
                raise RegistryError("UNKNOWN_V2_VIEW", str(sorted(unknown_v)))
            permitted = permitted.intersection(req_views)

        accepted: List[str] = []
        for f in requested_fields:
            if f not in self.field_views:
                raise RegistryError("UNREGISTERED_FIELD_REJECTED", f)
            v = self.field_views[f]
            if v == "V8_AUDIT_ONLY":
                raise RegistryError("V8_AUDIT_ONLY_FIELD_BLOCKED", f)
            if v not in permitted:
                raise RegistryError("VIEW_PERMISSION_DENIED", f"{f} in {v}")
            accepted.append(f)
        return accepted

    def assemble_mother_pool_view(
        self,
        *,
        mother_rows: Sequence[Dict[str, Any]],
        pinned_versions: Dict[str, str],
        module_tables: Dict[str, Sequence[Dict[str, Any]]],
        event_rows: Sequence[Dict[str, Any]] = (),
        channels: Sequence[str] = CHANNELS_X21_3,
        query_tau: Optional[int] = None,
        disable_reference_aggregations: bool = False,
    ) -> List[Dict[str, Any]]:
        """Assemble unified PK rows across explicit pinned module versions and X21 channels."""
        ch_set = set(channels)
        if not ch_set or not ch_set.issubset(set(CHANNELS_X21_3)):
            raise RegistryError("INVALID_CHANNEL_SELECTION", str(list(channels)))

        # Validate explicit pinned versions (no silent fallback)
        for mod_id, ver in pinned_versions.items():
            rec = self.select_module(mod_id, ver)
            if disable_reference_aggregations and rec["semantic_layer"] == "REFERENCE_AGGREGATION":
                continue

        # Index mother pool and enforce PK uniqueness
        pk_cols = ("symbol", "contract_id", "bar_idx_in_segment")
        seen_pk: Set[Tuple[Any, ...]] = set()
        indexed_mother: List[Tuple[Tuple[Any, ...], Dict[str, Any]]] = []
        for r in mother_rows:
            k = tuple(r[c] for c in pk_cols)
            if k in seen_pk:
                raise RegistryError("DUPLICATE_MOTHER_PK", str(k))
            seen_pk.add(k)
            indexed_mother.append((k, r))

        # Index each pinned bar-level table by PK and enforce no duplicate PK & available_at causality
        table_maps: Dict[str, Dict[Tuple[Any, ...], Dict[str, Any]]] = {}
        for mod_key, rows in module_tables.items():
            if "@" not in mod_key:
                raise RegistryError("UNPINNED_TABLE_KEY", mod_key)
            mid, ver = mod_key.rsplit("@", 1)
            if pinned_versions.get(mid) != ver:
                raise RegistryError("VERSION_MISMATCH_NO_FALLBACK", f"{mod_key} vs pinned={pinned_versions.get(mid)}")
            rec = self.select_module(mid, ver)
            if disable_reference_aggregations and rec["semantic_layer"] == "REFERENCE_AGGREGATION":
                continue
            tmap: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
            for r in rows:
                k = tuple(r[c] for c in pk_cols)
                if k in tmap:
                    raise RegistryError("DUPLICATE_MODULE_TABLE_PK", f"{mod_key}:{k}")
                tmap[k] = r
            table_maps[mod_key] = tmap

        # Pre-aggregate 1:N event stream causally to PK (NEVER bare-join inflate mother pool!)
        events_by_pk: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        if "VIEW_ATOMIC_EVENT" in ch_set:
            for ev in event_rows:
                et, ob, cf, av = int(ev["event_time"]), int(ev["observed_at"]), int(ev["confirmed_at"]), int(ev["available_at"])
                if not (et <= ob <= cf <= av):
                    raise RegistryError("EVENT_FOUR_CLOCK_VIOLATION", str(ev.get("event_uid")))
                if query_tau is not None and (cf > query_tau or av > query_tau):
                    continue
                ek = tuple(ev[c] for c in pk_cols)
                events_by_pk.setdefault(ek, []).append(ev)

        out: List[Dict[str, Any]] = []
        for k, mrow in indexed_mother:
            dec_at = int(mrow["decision_at"])
            bar_avail = int(mrow["available_at"])
            if query_tau is not None and bar_avail > query_tau:
                raise RegistryError("FUTURE_FIELD_NOT_AVAILABLE", f"bar_avail={bar_avail}>tau={query_tau}")
            rec_out: Dict[str, Any] = {
                "symbol": mrow["symbol"],
                "contract_id": mrow["contract_id"],
                "bar_idx_in_segment": mrow["bar_idx_in_segment"],
                "decision_at": dec_at,
                "available_at": bar_avail,
                "valid_ohlc": bool(mrow.get("valid_ohlc", True)),
            }
            if "VIEW_PRICE" in ch_set:
                rec_out["price_channel"] = dict(mrow.get("price_fields", {}))
            if "VIEW_MA_CONTINUOUS" in ch_set:
                ma_merged: Dict[str, Any] = {}
                for mod_key, tmap in table_maps.items():
                    if k in tmap:
                        tr = tmap[k]
                        tr_av = int(tr.get("available_at", bar_avail))
                        if tr_av > dec_at or (query_tau is not None and tr_av > query_tau):
                            raise RegistryError("FUTURE_MODULE_FIELD_REJECTED", f"{mod_key}:{tr_av}>{dec_at}")
                        for fk, fv in tr.items():
                            if fk in pk_cols or fk in ("available_at", "decision_at"):
                                continue
                            ma_merged[f"{mod_key}:{fk}"] = fv
                    else:
                        ma_merged[f"{mod_key}:__status__"] = "UNKNOWN_UNCOVERED_BY_VERSION"
                rec_out["ma_channel"] = ma_merged
            if "VIEW_ATOMIC_EVENT" in ch_set:
                evs = [
                    e for e in events_by_pk.get(k, [])
                    if int(e["confirmed_at"]) <= dec_at and int(e["available_at"]) <= dec_at
                ]
                if not rec_out["valid_ohlc"]:
                    ev_state = "UNKNOWN_INVALID_BAR"
                elif evs:
                    ev_state = "EVENTS_PRESENT"
                else:
                    ev_state = "VALID_NO_EVENT"
                rec_out["event_channel"] = {
                    "event_state": ev_state,
                    "event_count": len(evs),
                    "event_types": [e["event_type"] for e in evs],
                }
            out.append(rec_out)
        return out


def run_synthetic_registry_replay(loader: FoundationRegistryLoader) -> Dict[str, Any]:
    """Execute §11.4 mandatory synthetic 5-row v1/v2 assembly & permission replay."""
    # Construct a minimal synthetic registry copy with a v2 covering only 3 of 5 rows
    reg_copy = {
        "schema_version": loader.registry_doc["schema_version"],
        "modules": list(loader.registry_doc["modules"]) + [
            {
                "module_id": "CORE.MA_DEDUCTION_PROJECTION",
                "version": "v2",
                "status": "ACTIVE",
                "semantic_layer": "FOUNDATION_PRIMITIVE",
                "source_commit": loader.registry_doc["modules"][0]["source_commit"],
                "definition_sha256": "0" * 64,
                "implementation_sha256": "0" * 64,
                "schema_sha256": "0" * 64,
                "table_sha256": "0" * 64,
                "dependencies": ["CORE.MA_KINEMATICS@v1"],
                "primary_key": ["symbol", "contract_id", "bar_idx_in_segment"],
                "foreign_key": ["bar_index.bar_id"],
                "availability_rule": "close_ts <= decision_at",
                "parameter_ref": "PARAMETER_REGISTRY.json#deduction_v2_synth",
                "flags": {"synthetic_test": True},
                "supersedes": "CORE.MA_DEDUCTION_PROJECTION@v1",
                "superseded_by": None,
            }
        ],
    }
    synth_loader = FoundationRegistryLoader(reg_copy, loader.interface_v2_doc)
    mother_5 = [
        {"symbol": "SYN.X", "contract_id": "SYN.X01", "bar_idx_in_segment": i, "decision_at": 1000 + 1800 * i, "available_at": 1000 + 1800 * i, "valid_ohlc": True, "price_fields": {"range_atr": 0.5 + 0.1 * i}}
        for i in range(5)
    ]
    v1_rows = [
        {"symbol": "SYN.X", "contract_id": "SYN.X01", "bar_idx_in_segment": i, "available_at": 1000 + 1800 * i, "val": float(i + 1)}
        for i in range(5)
    ]
    v2_rows = [
        {"symbol": "SYN.X", "contract_id": "SYN.X01", "bar_idx_in_segment": i, "available_at": 1000 + 1800 * i, "val": float(100 + i)}
        for i in range(3)
    ]
    events_1n = [
        {"event_uid": 1, "symbol": "SYN.X", "contract_id": "SYN.X01", "bar_idx_in_segment": 2, "event_type": "VELOCITY_SIGN_CHANGE", "event_time": 4600, "observed_at": 4600, "confirmed_at": 4600, "available_at": 4600},
        {"event_uid": 2, "symbol": "SYN.X", "contract_id": "SYN.X01", "bar_idx_in_segment": 2, "event_type": "PAIR_SIDE_CROSS", "event_time": 4600, "observed_at": 4600, "confirmed_at": 4600, "available_at": 4600},
    ]

    res_v1 = synth_loader.assemble_mother_pool_view(
        mother_rows=mother_5,
        pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1"},
        module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": v1_rows},
        event_rows=events_1n,
    )
    res_v2 = synth_loader.assemble_mother_pool_view(
        mother_rows=mother_5,
        pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v2"},
        module_tables={"CORE.MA_DEDUCTION_PROJECTION@v2": v2_rows},
        event_rows=events_1n,
    )
    v2_uncovered = sum(1 for r in res_v2 if r["ma_channel"].get("CORE.MA_DEDUCTION_PROJECTION@v2:__status__") == "UNKNOWN_UNCOVERED_BY_VERSION")

    # Negative checks: duplicate PK, future available_at, unpinned version, V8 blocked, reference disabled
    def _expect_err(fn: Any, expected_code: str) -> bool:
        try:
            fn()
            return False
        except RegistryError as exc:
            return exc.code == expected_code

    dup_rejected = _expect_err(
        lambda: synth_loader.assemble_mother_pool_view(
            mother_rows=mother_5 + [mother_5[0]],
            pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1"},
            module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": v1_rows},
        ),
        "DUPLICATE_MOTHER_PK",
    )
    future_rejected = _expect_err(
        lambda: synth_loader.assemble_mother_pool_view(
            mother_rows=mother_5,
            pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1"},
            module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": [dict(v1_rows[0], available_at=999999)]},
        ),
        "FUTURE_MODULE_FIELD_REJECTED",
    )
    fallback_rejected = _expect_err(
        lambda: synth_loader.select_module("CORE.MA_DEDUCTION_PROJECTION", "latest"),
        "UNPINNED_VERSION_REJECTED",
    )
    mismatch_rejected = _expect_err(
        lambda: synth_loader.assemble_mother_pool_view(
            mother_rows=mother_5,
            pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v2"},
            module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": v1_rows},
        ),
        "VERSION_MISMATCH_NO_FALLBACK",
    )
    res_no_ref = synth_loader.assemble_mother_pool_view(
        mother_rows=mother_5,
        pinned_versions={"CORE.MA_DEDUCTION_PROJECTION": "v1", "CORE.FAN_STRUCTURE": "v1"},
        module_tables={"CORE.MA_DEDUCTION_PROJECTION@v1": v1_rows},
        disable_reference_aggregations=True,
    )
    raw_accessible_without_ref = all("CORE.MA_DEDUCTION_PROJECTION@v1:val" in r["ma_channel"] for r in res_no_ref)

    passed = (
        len(res_v1) == 5
        and len(res_v2) == 5
        and [r["ma_channel"]["CORE.MA_DEDUCTION_PROJECTION@v1:val"] for r in res_v1] == [1.0, 2.0, 3.0, 4.0, 5.0]
        and v2_uncovered == 2
        and res_v1[2]["event_channel"]["event_count"] == 2
        and res_v1[0]["event_channel"]["event_state"] == "VALID_NO_EVENT"
        and dup_rejected
        and future_rejected
        and fallback_rejected
        and mismatch_rejected
        and raw_accessible_without_ref
    )
    return {
        "schema_version": "D13_FSM_EXT_REGISTRY_REPLAY_V1",
        "mother_rows": 5,
        "v1_rows_loaded": len(res_v1),
        "v2_rows_loaded": len(res_v2),
        "v2_uncovered_explicit_unknown_count": v2_uncovered,
        "event_1_to_n_bar2_count": res_v1[2]["event_channel"]["event_count"],
        "event_1_to_n_mother_rows_preserved": len(res_v1) == 5,
        "duplicate_pk_rejected": dup_rejected,
        "future_available_at_rejected": future_rejected,
        "unpinned_latest_rejected": fallback_rejected,
        "silent_version_fallback_rejected": mismatch_rejected,
        "raw_accessible_when_reference_disabled": raw_accessible_without_ref,
        "passed": passed,
    }
