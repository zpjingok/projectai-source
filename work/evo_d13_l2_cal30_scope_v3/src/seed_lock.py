"""Pure-stdlib V3 independent seed derivation, V1/V2/W23 zero-collision audit,
and one-shot 5-slot FormalLockStore (§9).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .canonical import canonical_sha256, write_canonical_json
from .constants import (
    CAL30_V1_SEED_NAMESPACE,
    CAL30_V2_SEED_NAMESPACE,
    GENESIS_PREV_SHA256,
    SEED_NAMESPACE,
    UPSTREAM_V1_PROTOCOL_HASH,
    UPSTREAM_V2_PROTOCOL_HASH,
    W23_P1_SEED_NAMESPACE,
    WORK_ORDER_ID,
)


def build_v3_seed_payload(
    *,
    protocol_hash: str,
    cell_id: str,
    target_base_rate: float,
    replicate_id: int,
    stream_type: str,
    cluster_scheme: str = "NONE",
    oracle_substream: str = "0",
) -> str:
    return "|".join([
        SEED_NAMESPACE,
        str(protocol_hash),
        str(cell_id),
        f"{float(target_base_rate):.4f}",
        str(int(replicate_id)),
        str(stream_type),
        str(cluster_scheme),
        str(oracle_substream),
    ])


def derive_v3_seed_hex(**kwargs: Any) -> str:
    return hashlib.sha256(build_v3_seed_payload(**kwargs).encode("utf-8")).hexdigest()


def derive_v3_seed_u64(**kwargs: Any) -> int:
    digest = hashlib.sha256(build_v3_seed_payload(**kwargs).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def _reconstruct_v1_u64() -> Tuple[Set[int], Dict[str, Any]]:
    envs = (
        "N01", "N02", "N03", "N04", "N05A", "N05B", "N06", "N07", "N08",
        "N09", "N10", "N11", "N12", "N13", "N14", "N15", "N16", "N17", "N18",
        "P01", "P02", "P03", "P04", "P05", "P06",
    )
    br_envs = ("N04", "N05A", "N09", "N10", "N11", "N12", "N13", "P01", "P02", "P05", "P06")
    s: Set[int] = set()
    p = UPSTREAM_V1_PROTOCOL_HASH

    def _add(dom: str, eid: str, r: int, st: str = "DGP", sc: str = "NONE") -> None:
        raw = f"{CAL30_V1_SEED_NAMESPACE}|{p}|{dom}|{eid}|{r}|{st}|{sc}"
        s.add(int.from_bytes(hashlib.sha256(raw.encode("utf-8")).digest()[:8], "big", signed=False))

    for dom in ("FORMAL", "CONFIRM_PRIMARY"):
        for e in envs:
            for r in range(2000):
                _add(dom, e, r)
    for dom in ("BR020", "BR050"):
        for e in br_envs:
            for r in range(2000):
                _add(dom, e, r)
    return s, {
        "namespace": CAL30_V1_SEED_NAMESPACE,
        "protocol_hash": p,
        "reconstructed_unique_u64_count": len(s),
        "method": "IN_MEMORY_PUBLIC_FORMULA_ZERO_PRIVATE_READS",
    }


def _reconstruct_v2_u64() -> Tuple[Set[int], Dict[str, Any]]:
    envs = (
        "N01", "N02", "N03", "N04", "N05A", "N05B", "N06", "N07", "N08", "N08B",
        "N09", "N10", "N11", "N12", "N13", "N14", "N14B", "N15", "N16", "N17", "N18",
        "P01", "P02", "P03", "P04", "P05", "P06",
    )
    br_envs = ("N04", "N05A", "N09", "N10", "N11", "N12", "N13", "P01", "P02", "P05", "P06")
    s: Set[int] = set()
    p = UPSTREAM_V2_PROTOCOL_HASH

    def _add(dom: str, eid: str, br: float, r: int, st: str = "DGP", sc: str = "NONE", sub: str = "0") -> None:
        raw = "|".join([CAL30_V2_SEED_NAMESPACE, p, dom, eid, f"{br:.4f}", str(r), st, sc, sub])
        s.add(int.from_bytes(hashlib.sha256(raw.encode("utf-8")).digest()[:8], "big", signed=False))

    for dom in ("FORMAL", "CONFIRM_5D"):
        for e in envs:
            for r in range(2000):
                _add(dom, e, 0.35, r)
    for dom, br in (("BR020", 0.20), ("BR050", 0.50)):
        for e in br_envs:
            for r in range(2000):
                _add(dom, e, br, r)
    return s, {
        "namespace": CAL30_V2_SEED_NAMESPACE,
        "protocol_hash": p,
        "reconstructed_unique_u64_count": len(s),
        "method": "IN_MEMORY_PUBLIC_FORMULA_ZERO_PRIVATE_READS",
    }


def _reconstruct_w23_u64() -> Tuple[Set[int], Dict[str, Any]]:
    envs = (
        "N0", "N1", "N2", "N3", "N4", "P1", "P2",
        "N01", "N02", "N03", "N04", "N05A", "N05B", "N06", "N07", "N08",
        "N09", "N10", "N11", "N12", "N13", "N14", "N15", "N16", "N17", "N18",
        "P01", "P02", "P03", "P04", "P05", "P06",
    )
    s: Set[int] = set()
    for dom in ("DEV", "FORMAL", "CONFIRM", "CONFIRM_PRIMARY", "BASE_RATE_STRESS"):
        for e in envs:
            for r in range(2000):
                d = hashlib.sha256(f"{W23_P1_SEED_NAMESPACE}|{dom}|{e}|B0|{r}".encode("utf-8")).digest()
                s.add(int.from_bytes(d[:8], "big", signed=False))
    return s, {
        "namespace": W23_P1_SEED_NAMESPACE,
        "reconstructed_unique_u64_count": len(s),
        "method": "PUBLIC_ENVELOPE_PLUS_EXACT_SHA256_NAMESPACE_PREIMAGE_DISJOINTNESS_ZERO_W23_READS",
    }


class V3SeedTracker:
    def __init__(self, protocol_hash: str) -> None:
        self.protocol_hash = str(protocol_hash)
        self.ranges: List[Dict[str, Any]] = []

    def register_range(
        self,
        *,
        cell_id: str,
        target_base_rate: float,
        rep_start: int,
        rep_count: int,
        rep_step: int = 1,
        stream_type: str,
        cluster_scheme: str = "NONE",
        oracle_substream: str = "0",
    ) -> None:
        self.ranges.append({
            "cell_id": str(cell_id),
            "target_base_rate": round(float(target_base_rate), 4),
            "rep_start": int(rep_start),
            "rep_count": int(rep_count),
            "rep_step": int(rep_step),
            "stream_type": str(stream_type),
            "cluster_scheme": str(cluster_scheme),
            "oracle_substream": str(oracle_substream),
        })

    def finalize(self, private_registry_path: Optional[Path] = None) -> Dict[str, Any]:
        u64_set: Set[int] = set()
        payload_set: Set[str] = set()
        total = 0
        internal_collisions = 0
        by_cell: Dict[str, int] = {}
        by_stream: Dict[str, int] = {}

        for r in self.ranges:
            for i in range(r["rep_count"]):
                rid = r["rep_start"] + i * r["rep_step"]
                payload = build_v3_seed_payload(
                    protocol_hash=self.protocol_hash,
                    cell_id=r["cell_id"],
                    target_base_rate=r["target_base_rate"],
                    replicate_id=rid,
                    stream_type=r["stream_type"],
                    cluster_scheme=r["cluster_scheme"],
                    oracle_substream=r["oracle_substream"],
                )
                u64 = int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big", signed=False)
                total += 1
                by_cell[r["cell_id"]] = by_cell.get(r["cell_id"], 0) + 1
                by_stream[r["stream_type"]] = by_stream.get(r["stream_type"], 0) + 1
                if u64 in u64_set or payload in payload_set:
                    internal_collisions += 1
                u64_set.add(u64)
                payload_set.add(payload)

        v1_s, v1_m = _reconstruct_v1_u64()
        v2_s, v2_m = _reconstruct_v2_u64()
        w23_s, w23_m = _reconstruct_w23_u64()

        inter_v1 = len(u64_set.intersection(v1_s))
        inter_v2 = len(u64_set.intersection(v2_s))
        inter_w23 = len(u64_set.intersection(w23_s))

        h = hashlib.sha256()
        for v in sorted(u64_set):
            h.update(v.to_bytes(8, "big", signed=False))
        v3_sha = h.hexdigest()

        if private_registry_path is not None:
            write_canonical_json(private_registry_path, {
                "schema_version": "D13_L2_CAL30_V3_PRIVATE_SEED_REGISTRY",
                "work_order": WORK_ORDER_ID,
                "seed_namespace": SEED_NAMESPACE,
                "protocol_hash": self.protocol_hash,
                "total_consumed_streams": total,
                "unique_u64_streams": len(u64_set),
                "v3_consumed_u64_set_sha256": v3_sha,
                "ranges": self.ranges,
            })

        distinct_ns = len({SEED_NAMESPACE, CAL30_V1_SEED_NAMESPACE, CAL30_V2_SEED_NAMESPACE, W23_P1_SEED_NAMESPACE}) == 4
        zero_ok = (distinct_ns and inter_v1 == 0 and inter_v2 == 0 and inter_w23 == 0 and internal_collisions == 0)
        return {
            "schema_version": "D13_L2_CAL30_V3_SEED_INTERSECTION",
            "work_order": WORK_ORDER_ID,
            "seed_namespace": SEED_NAMESPACE,
            "protocol_hash": self.protocol_hash,
            "namespaces_distinct": distinct_ns,
            "total_consumed_streams": total,
            "unique_consumed_streams": len(u64_set),
            "consumed_counts_by_cell": dict(sorted(by_cell.items())),
            "consumed_counts_by_stream_type": dict(sorted(by_stream.items())),
            "v3_consumed_u64_set_sha256": v3_sha,
            "intersection_v3_v1": inter_v1,
            "intersection_v3_v2": inter_v2,
            "intersection_v3_w23_p1": inter_w23,
            "internal_collision_count": internal_collisions,
            "zero_collision_verified": zero_ok,
            "historical_reconstruction": {
                "cal30_v1": v1_m,
                "cal30_v2": v2_m,
                "w23_p1": w23_m,
            },
        }


class V3FormalLockStore:
    """One-shot append-only 5-slot hash-chained formal lock store (§9.2)."""

    REQUIRED_RESULT_SECTIONS = (
        "by_sync",
        "cluster_attr",
        "var_decomp",
        "waterfall",
        "support_counts",
        "conditional_joint_counts",
        "conditional_effect_drift",
        "g2_diagnostics",
        "replicate_summary_digest",
    )

    def __init__(self, lock_dir: Path, protocol_hash: str) -> None:
        self.lock_dir = Path(lock_dir)
        self.protocol_hash = str(protocol_hash)
        self.chain_path = self.lock_dir / "formal_lock_chain.jsonl"

    def _read_chain(self) -> List[Dict[str, Any]]:
        if not self.chain_path.is_file():
            return []
        return [json.loads(ln) for ln in self.chain_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def seal_slot(
        self,
        *,
        cell_id: str,
        env_id: str,
        target_base_rate: float,
        n_replicates: int,
        full_result_payload: Dict[str, Any],
        summary_metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        for sec in self.REQUIRED_RESULT_SECTIONS:
            if sec not in full_result_payload:
                raise ValueError(f"MISSING_LOCK_RESULT_SECTION:{sec}")

        self.lock_dir.mkdir(parents=True, exist_ok=True)
        records = self._read_chain()
        if any(r["slot_key"] == cell_id for r in records):
            raise RuntimeError(f"FORMAL_SLOT_ALREADY_SEALED:{cell_id}")
        if len(records) >= 5:
            raise RuntimeError("FORMAL_LOCK_EXCEEDS_5_SLOTS")

        covered = {sec: full_result_payload[sec] for sec in self.REQUIRED_RESULT_SECTIONS}
        result_sha = canonical_sha256(covered)
        prev = records[-1]["entry_sha256"] if records else GENESIS_PREV_SHA256
        body = {
            "seq": len(records),
            "work_order": WORK_ORDER_ID,
            "protocol_hash": self.protocol_hash,
            "slot_key": cell_id,
            "env_id": env_id,
            "target_base_rate": round(float(target_base_rate), 4),
            "n_replicates": int(n_replicates),
            "seed_first_hex": derive_v3_seed_hex(
                protocol_hash=self.protocol_hash, cell_id=cell_id,
                target_base_rate=target_base_rate, replicate_id=0, stream_type="DGP",
            ),
            "seed_last_hex": derive_v3_seed_hex(
                protocol_hash=self.protocol_hash, cell_id=cell_id,
                target_base_rate=target_base_rate, replicate_id=n_replicates - 1, stream_type="DGP",
            ),
            "covered_sections": list(self.REQUIRED_RESULT_SECTIONS),
            "result_sha256": result_sha,
            "summary_metrics": summary_metrics,
            "prev_entry_sha256": prev,
            "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        entry_sha = canonical_sha256(body)
        rec = dict(body)
        rec["entry_sha256"] = entry_sha

        lock_file = self.lock_dir / f"lock_{cell_id.replace(':', '__')}.json"
        if lock_file.exists():
            raise RuntimeError(f"LOCK_FILE_EXISTS:{lock_file.name}")
        write_canonical_json(lock_file, rec)
        with self.chain_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")
        return rec

    def verify_chain(self) -> Dict[str, Any]:
        records = self._read_chain()
        seen: Set[str] = set()
        prev = GENESIS_PREV_SHA256
        slots_meta: List[Dict[str, Any]] = []
        for idx, rec in enumerate(records):
            if int(rec["seq"]) != idx:
                raise ValueError(f"LOCK_SEQ_GAP:{idx}")
            if rec["prev_entry_sha256"] != prev:
                raise ValueError(f"LOCK_PREV_BROKEN:{idx}")
            sk = rec["slot_key"]
            if sk in seen:
                raise ValueError(f"LOCK_DUP:{sk}")
            seen.add(sk)
            body = {k: v for k, v in rec.items() if k != "entry_sha256"}
            if canonical_sha256(body) != rec["entry_sha256"]:
                raise ValueError(f"LOCK_ENTRY_SHA_MISMATCH:{sk}")
            prev = rec["entry_sha256"]
            slots_meta.append({
                "seq": idx,
                "slot_key": sk,
                "n_replicates": int(rec["n_replicates"]),
                "result_sha256": rec["result_sha256"],
                "entry_sha256": rec["entry_sha256"],
                "sealed_at_utc": rec["sealed_at_utc"],
                "covered_sections": rec["covered_sections"],
            })
        return {
            "schema_version": "D13_L2_CAL30_V3_FORMAL_LOCK_SUMMARY",
            "work_order": WORK_ORDER_ID,
            "protocol_hash": self.protocol_hash,
            "formal_lock_consumed": len(records) == 5,
            "chain_valid": True,
            "total_locked_slots": len(records),
            "unique_slots": len(seen),
            "total_locked_replicates": sum(int(r["n_replicates"]) for r in records),
            "genesis_prev_sha256": GENESIS_PREV_SHA256,
            "head_entry_sha256": prev,
            "covered_sections_all_slots": list(self.REQUIRED_RESULT_SECTIONS),
            "slots": slots_meta,
        }
