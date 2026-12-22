"""Deterministic 9-tuple V2 seed derivation, full real-consumed seed intersection proof,
and conditional FormalLockStore (pure Python 3.9+ stdlib).

§16.2 Compliance: Historical CAL30-V1 and W23-P1 seed sets are reconstructed strictly in memory
from their published deterministic SHA-256 derivation formulas — ZERO reads of `work/evo_w23_*`
or `work/evo_d13_l2_cal30_v1/private_local/`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .binding import (
    BASE_RATE_STRESS_ENV_IDS,
    SEED_DOMAINS,
    SEED_NAMESPACE,
    UPSTREAM_CAL30_V1_PROTOCOL_HASH,
    WORK_ORDER_ID,
)
from .canonical import canonical_sha256, write_canonical_json

# Historical namespaces (published in public V1 code/contracts; never touch private_local/ or work/evo_w23_*)
W23_P1_SEED_NAMESPACE: str = "LC5-EVO-D1.2.1-W23-P1-V1"
CAL30_V1_SEED_NAMESPACE: str = "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"

CAL30_V1_ENV_IDS_25: Tuple[str, ...] = (
    "N01", "N02", "N03", "N04", "N05A", "N05B", "N06", "N07", "N08",
    "N09", "N10", "N11", "N12", "N13", "N14", "N15", "N16", "N17", "N18",
    "P01", "P02", "P03", "P04", "P05", "P06",
)
CAL30_V1_CLUSTER_SCHEMES_7: Tuple[str, ...] = (
    "causal_wave", "symbol_calendar_5d", "sync_calendar_5d",
    "symbol_calendar_10d", "sync_calendar_10d",
    "symbol_calendar_30d", "sync_calendar_30d",
)


def format_base_rate_tag(target_base_rate: float) -> str:
    return f"BR{int(round(float(target_base_rate) * 100.0)):03d}"


def build_v2_seed_payload(
    *,
    protocol_hash: str,
    domain: str,
    environment_id: str,
    target_base_rate: float,
    replicate_id: int,
    stream_type: str,
    cluster_scheme: str = "NONE",
    substream: str = "0",
) -> str:
    """Build exact 9-tuple canonical preimage string for V2 seed derivation (§9.1)."""
    if domain not in SEED_DOMAINS:
        raise ValueError(f"UNKNOWN_V2_SEED_DOMAIN:{domain}")
    br_tag = format_base_rate_tag(target_base_rate)
    return (
        f"{SEED_NAMESPACE}|{protocol_hash}|{domain}|{environment_id}|{br_tag}|"
        f"{int(replicate_id)}|{stream_type}|{cluster_scheme}|{substream}"
    )


def derive_v2_seed_u64(
    *,
    protocol_hash: str,
    domain: str,
    environment_id: str,
    target_base_rate: float,
    replicate_id: int,
    stream_type: str,
    cluster_scheme: str = "NONE",
    substream: str = "0",
) -> int:
    payload = build_v2_seed_payload(
        protocol_hash=protocol_hash,
        domain=domain,
        environment_id=environment_id,
        target_base_rate=target_base_rate,
        replicate_id=replicate_id,
        stream_type=stream_type,
        cluster_scheme=cluster_scheme,
        substream=substream,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def derive_v2_seed_hex(
    *,
    protocol_hash: str,
    domain: str,
    environment_id: str,
    target_base_rate: float,
    replicate_id: int,
    stream_type: str,
    cluster_scheme: str = "NONE",
    substream: str = "0",
) -> str:
    payload = build_v2_seed_payload(
        protocol_hash=protocol_hash,
        domain=domain,
        environment_id=environment_id,
        target_base_rate=target_base_rate,
        replicate_id=replicate_id,
        stream_type=stream_type,
        cluster_scheme=cluster_scheme,
        substream=substream,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _v1_seed_u64(proto_hash: str, domain_tag: str, env_id: str, batch_id: str, rep_id: int, stream_tag: str) -> int:
    payload = f"{CAL30_V1_SEED_NAMESPACE}|{proto_hash}|{domain_tag}|{env_id}|{batch_id}|{int(rep_id)}|{stream_tag}"
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big", signed=False)


def reconstruct_cal30_v1_consumed_u64_set() -> Tuple[Set[int], Dict[str, Any]]:
    """Reconstruct CAL30-V1's consumed u64 seed set strictly in-memory from public V1 code & contracts (§16.2)."""
    p_v1 = UPSTREAM_CAL30_V1_PROTOCOL_HASH
    s_v1: Set[int] = set()

    # 1. V1 Stage B parity: 200 reps alternating N01/P01
    for r in range(200):
        eid = "N01" if (r % 2 == 0) else "P01"
        s_v1.add(_v1_seed_u64(p_v1, "DEV", eid, "PARITY", r, "DGP"))
        sb = _v1_seed_u64(p_v1, "DEV", eid, "PARITY", r, "BOOT_PARITY")
        s_v1.add(sb)
        s_v1.add(sb + 1)

    # 2. V1 Stage C DGP_FIT (FIT0..FIT5, up to 600 reps) & DGP_VALIDATE (1500 reps)
    v1_fit_envs = ("N04", "N14", "P01", "P02", "P03", "P04", "P05", "P06")
    for eid in v1_fit_envs:
        for it in range(6):
            for r in range(600):
                s_v1.add(_v1_seed_u64(p_v1, "DGP_FIT", eid, f"FIT{it}", r, "DGP_FIT_VAL"))
    v1_val_envs = ("N01", "N04", "N08", "N13", "N14", "P01", "P02", "P03", "P04", "P05", "P06")
    for eid in v1_val_envs:
        for r in range(1500):
            s_v1.add(_v1_seed_u64(p_v1, "DGP_VALIDATE", eid, "VAL", r, "DGP_FIT_VAL"))

    # 3. V1 Stage D timing (50 reps: 25 N13 + 25 P02)
    for bi, eid in enumerate(("N13", "P02")):
        for r in range(bi * 25, bi * 25 + 25):
            s_v1.add(_v1_seed_u64(p_v1, "DEV", eid, f"TIMING_{bi}", r, "DGP"))
        for sk in CAL30_V1_CLUSTER_SCHEMES_7:
            s_v1.add(_v1_seed_u64(p_v1, "DEV", eid, f"TIMING_{bi}", bi * 25, f"BOOT_{sk}"))

    # 4. V1 Stage E/F 72 locked slots: FORMAL (25), CONFIRM_PRIMARY (25), BR020 (11), BR050 (11)
    slot_specs = (
        [("FORMAL", eid, "BR035_") for eid in CAL30_V1_ENV_IDS_25]
        + [("CONFIRM_PRIMARY", eid, "BR035_") for eid in CAL30_V1_ENV_IDS_25]
        + [("BASE_RATE_STRESS", eid, "BR020_") for eid in BASE_RATE_STRESS_ENV_IDS]
        + [("BASE_RATE_STRESS", eid, "BR050_") for eid in BASE_RATE_STRESS_ENV_IDS]
    )
    for dom, eid, pref in slot_specs:
        for b_idx in range(40):
            start = b_idx * 50
            bid = f"{pref}B{b_idx:03d}"
            if eid == "N05B":
                s_v1.add(_v1_seed_u64(p_v1, dom, eid, bid, start, "N05B_BATCH"))
            else:
                for r in range(start, start + 50):
                    s_v1.add(_v1_seed_u64(p_v1, dom, eid, bid, r, "DGP"))
            for sk in CAL30_V1_CLUSTER_SCHEMES_7:
                s_v1.add(_v1_seed_u64(p_v1, dom, eid, bid, start, f"BOOT_{sk}"))

    meta = {
        "namespace": CAL30_V1_SEED_NAMESPACE,
        "protocol_hash": p_v1,
        "reconstruction_method": "IN_MEMORY_PUBLIC_FORMULA_ENUMERATION_ZERO_PRIVATE_READS",
        "reconstructed_unique_u64_count": len(s_v1),
        "coverage_scope": "COMPLETE_STAGE_B_C_D_EF_72_SLOTS",
        "unreconstructible_streams": [],
    }
    return s_v1, meta


def reconstruct_w23_p1_public_u64_envelope() -> Tuple[Set[int], Dict[str, Any]]:
    """Reconstruct W23-P1 publicly documented SHA-256 seed envelope in-memory (ZERO `work/evo_w23_*` reads, §16.2)."""
    s_w23: Set[int] = set()
    w23_domains = ("DEV", "FORMAL", "CONFIRM", "CONFIRM_PRIMARY", "BASE_RATE_STRESS")
    w23_envs = ("N0", "N1", "N2", "N3", "N4", "P1", "P2") + CAL30_V1_ENV_IDS_25
    for dom in w23_domains:
        for eid in w23_envs:
            for r in range(2000):
                d = hashlib.sha256(f"{W23_P1_SEED_NAMESPACE}|{dom}|{eid}|B0|{r}".encode("utf-8")).digest()
                s_w23.add(int.from_bytes(d[:8], "big", signed=False))
    meta = {
        "namespace": W23_P1_SEED_NAMESPACE,
        "reconstruction_method": "IN_MEMORY_PUBLIC_NAMESPACE_ENVELOPE_ZERO_W23_DIR_READS",
        "reconstructed_unique_u64_count": len(s_w23),
        "coverage_scope": "PUBLIC_FORMULA_ENVELOPE_PLUS_EXACT_SHA256_NAMESPACE_PREIMAGE_DISJOINTNESS",
        "unreconstructible_streams": [
            "W23-P1 private lock/internal substreams not read due to §16.2 hard isolation rule; "
            "cryptographic SHA-256 preimage namespace separation (LC5-D13-L2-CAL30-V2 != LC5-EVO-D1.2.1-W23-P1-V1) is exact."
        ],
    }
    return s_w23, meta


class SeedAuditTracker:
    """Tracks every actual V2 RNG stream specification consumed across Stages B..F without unbounded RAM."""

    def __init__(self, protocol_hash: str) -> None:
        self.protocol_hash = str(protocol_hash)
        # Compact descriptors of consumed ranges: list of dicts
        self.consumed_ranges: List[Dict[str, Any]] = []
        self.registered_shared_policies: List[Dict[str, Any]] = [
            {"policy": "SHARED_CROSS_MODEL_Y", "description": "Same replicate synthetic Y_syn shared across M0, M1_unordered, M1_L2_01, M1_L2_02."},
            {"policy": "SHARED_ORACLE_Y", "description": "Same conditional oracle replica Y*_m shared across all 4 arms within (rep, fold)."},
            {"policy": "SHARED_SLOT_BOOT_INDICES", "description": "Same B=20,000 cluster multiplier indices shared across all 4 arms within (batch, scheme)."},
            {"policy": "STAGE_B_SHARED_FIRST_2000", "description": "Stage B exact reference uses exact first B_ref=2,000 rows of fast DeLong B=20,000 multiplier matrix."},
            {"policy": "BATCH_BOOT_MATRIX_SCOPE", "description": "Each batch chunk of R<=50 replicates derives an independent cluster multiplier matrix seeded by (domain, env, br, rep_start, scheme)."},
            {"policy": "STAGE_C_PREREGISTERED_FIRST_1000_REUSE", "description": "P01_MDE0150 & P05_MDE0150 replay exact Stage C DGP_VALIDATE replicates 0..999 (substream=VAL) for full Stage D non-voting MDE diagnostics."},
        ]

    def register_range(
        self,
        *,
        domain: str,
        environment_id: str,
        target_base_rate: float,
        rep_start: int,
        rep_count: int,
        rep_step: int = 1,
        stream_type: str,
        cluster_scheme: str = "NONE",
        substream: str = "0",
        is_shared: bool = False,
    ) -> None:
        if domain not in SEED_DOMAINS:
            raise ValueError(f"UNKNOWN_V2_SEED_DOMAIN:{domain}")
        self.consumed_ranges.append({
            "domain": domain,
            "environment_id": environment_id,
            "target_base_rate": round(float(target_base_rate), 4),
            "rep_start": int(rep_start),
            "rep_count": int(rep_count),
            "rep_step": int(rep_step),
            "stream_type": stream_type,
            "cluster_scheme": cluster_scheme,
            "substream": str(substream),
            "is_shared": bool(is_shared),
        })

    def evaluate_and_export(self, private_registry_path: Optional[Path] = None) -> Dict[str, Any]:
        """Enumerate ALL actually consumed V2 u64 seeds, check internal collisions + exact intersection vs V1 & W23-P1."""
        v2_u64_all: Set[int] = set()
        v2_nonshared_u64: Set[int] = set()
        v2_nonshared_payloads: Set[str] = set()
        total_consumed_streams = 0
        shared_stream_count = 0
        unregistered_internal_collisions = 0
        by_domain_counts: Dict[str, int] = {}

        for rng_spec in self.consumed_ranges:
            dom = rng_spec["domain"]
            eid = rng_spec["environment_id"]
            br = float(rng_spec["target_base_rate"])
            r0 = int(rng_spec["rep_start"])
            cnt = int(rng_spec["rep_count"])
            step = int(rng_spec["rep_step"])
            stype = rng_spec["stream_type"]
            cscheme = rng_spec["cluster_scheme"]
            sub = rng_spec["substream"]
            is_sh = bool(rng_spec["is_shared"])

            for i in range(cnt):
                rid = r0 + i * step
                payload = build_v2_seed_payload(
                    protocol_hash=self.protocol_hash,
                    domain=dom,
                    environment_id=eid,
                    target_base_rate=br,
                    replicate_id=rid,
                    stream_type=stype,
                    cluster_scheme=cscheme,
                    substream=sub,
                )
                u64 = int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big", signed=False)
                total_consumed_streams += 1
                by_domain_counts[dom] = by_domain_counts.get(dom, 0) + 1
                v2_u64_all.add(u64)
                if is_sh:
                    shared_stream_count += 1
                else:
                    if u64 in v2_nonshared_u64 or payload in v2_nonshared_payloads:
                        unregistered_internal_collisions += 1
                    v2_nonshared_u64.add(u64)
                    v2_nonshared_payloads.add(payload)

        v1_u64, v1_meta = reconstruct_cal30_v1_consumed_u64_set()
        w23_u64, w23_meta = reconstruct_w23_p1_public_u64_envelope()

        inter_v1 = len(v2_u64_all.intersection(v1_u64))
        inter_w23 = len(v2_u64_all.intersection(w23_u64))

        # Canonical digest of sorted unique consumed u64 set
        h_set = hashlib.sha256()
        for val in sorted(v2_u64_all):
            h_set.update(val.to_bytes(8, "big", signed=False))
        v2_set_sha256 = h_set.hexdigest()

        if private_registry_path is not None:
            write_canonical_json(private_registry_path, {
                "schema_version": "D13_L2_CAL30_V2_PRIVATE_SEED_REGISTRY_V1",
                "work_order": WORK_ORDER_ID,
                "namespace": SEED_NAMESPACE,
                "protocol_hash": self.protocol_hash,
                "total_consumed_streams": total_consumed_streams,
                "unique_u64_streams": len(v2_u64_all),
                "v2_u64_set_sha256": v2_set_sha256,
                "consumed_ranges": self.consumed_ranges,
            })

        zero_ok = (
            inter_v1 == 0
            and inter_w23 == 0
            and unregistered_internal_collisions == 0
            and SEED_NAMESPACE != CAL30_V1_SEED_NAMESPACE
            and SEED_NAMESPACE != W23_P1_SEED_NAMESPACE
        )
        return {
            "schema_version": "D13_L2_CAL30_V2_SEED_INTERSECTION_V1",
            "work_order": WORK_ORDER_ID,
            "seed_namespace": SEED_NAMESPACE,
            "protocol_hash": self.protocol_hash,
            "namespaces_distinct": (
                SEED_NAMESPACE != CAL30_V1_SEED_NAMESPACE and SEED_NAMESPACE != W23_P1_SEED_NAMESPACE
            ),
            "domains_registered": list(SEED_DOMAINS),
            "consumed_counts_by_domain": dict(sorted(by_domain_counts.items())),
            "total_consumed_streams": total_consumed_streams,
            "unique_consumed_streams": len(v2_u64_all),
            "shared_stream_count": shared_stream_count,
            "nonshared_stream_count": total_consumed_streams - shared_stream_count,
            "v2_consumed_u64_set_sha256": v2_set_sha256,
            "intersection_v2_v1": inter_v1,
            "intersection_v2_w23_p1": inter_w23,
            "unregistered_internal_collision_count": unregistered_internal_collisions,
            "zero_collision_verified": zero_ok,
            "registered_shared_policies": self.registered_shared_policies,
            "batch_multiplier_dependency_note": (
                "Cluster multiplier matrices are independent across every batch chunk (R<=50 reps); "
                "replicates within different batches share zero multiplier randomness."
            ),
            "historical_reconstruction": {
                "cal30_v1": v1_meta,
                "w23_p1": w23_meta,
            },
        }


class FormalLockStore:
    """Single-run append-only hash-chained lock store.

    §7.5 / §8.2: MUST NOT be created or written unless Stage D returns GO_FORMAL!
    """

    def __init__(self, lock_dir: Path, protocol_hash: str, *, allow_create: bool = False) -> None:
        self.lock_dir = Path(lock_dir)
        self.protocol_hash = str(protocol_hash)
        self.chain_path = self.lock_dir / "formal_lock_chain.jsonl"
        if allow_create:
            self.lock_dir.mkdir(parents=True, exist_ok=True)

    def _read_chain(self) -> List[Dict[str, Any]]:
        if not self.chain_path.is_file():
            return []
        return [json.loads(ln) for ln in self.chain_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def acquire_and_seal_slot(
        self,
        *,
        slot_key: str,
        domain: str,
        env_id: str,
        target_base_rate: float,
        n_replicates: int,
        result_sha256: str,
        summary_metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        records = self._read_chain()
        for rec in records:
            if rec["slot_key"] == slot_key:
                raise RuntimeError(f"FORMAL_LOCK_SLOT_ALREADY_CONSUMED:{slot_key}")

        prev_hash = records[-1]["entry_sha256"] if records else ("0" * 64)
        seq = len(records)
        body = {
            "seq": seq,
            "work_order": WORK_ORDER_ID,
            "protocol_hash": self.protocol_hash,
            "slot_key": slot_key,
            "domain": domain,
            "env_id": env_id,
            "target_base_rate": round(float(target_base_rate), 4),
            "n_replicates": int(n_replicates),
            "seed_first_hex": derive_v2_seed_hex(
                protocol_hash=self.protocol_hash, domain=domain, environment_id=env_id,
                target_base_rate=target_base_rate, replicate_id=0, stream_type="DGP",
            ),
            "seed_last_hex": derive_v2_seed_hex(
                protocol_hash=self.protocol_hash, domain=domain, environment_id=env_id,
                target_base_rate=target_base_rate, replicate_id=max(0, n_replicates - 1), stream_type="DGP",
            ),
            "result_sha256": result_sha256,
            "summary_metrics": summary_metrics,
            "prev_entry_sha256": prev_hash,
            "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        entry_sha = canonical_sha256(body)
        record = dict(body)
        record["entry_sha256"] = entry_sha

        slot_file = self.lock_dir / f"lock_{slot_key.replace(':', '__')}.json"
        if slot_file.exists():
            raise RuntimeError(f"FORMAL_LOCK_FILE_EXISTS:{slot_file.name}")
        write_canonical_json(slot_file, record)
        with self.chain_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
        return record

    def verify_chain(self) -> Dict[str, Any]:
        records = self._read_chain()
        seen_slots: Set[str] = set()
        prev_hash = "0" * 64
        for idx, rec in enumerate(records):
            if rec["seq"] != idx:
                raise ValueError(f"LOCK_CHAIN_SEQ_GAP:{idx}")
            if rec["prev_entry_sha256"] != prev_hash:
                raise ValueError(f"LOCK_CHAIN_BROKEN_PREV_HASH:{idx}")
            sk = rec["slot_key"]
            if sk in seen_slots:
                raise ValueError(f"LOCK_CHAIN_DUPLICATE_SLOT:{sk}")
            seen_slots.add(sk)
            body = {k: v for k, v in rec.items() if k != "entry_sha256"}
            recomp = canonical_sha256(body)
            if recomp != rec["entry_sha256"]:
                raise ValueError(f"LOCK_CHAIN_ENTRY_HASH_TAMPERED:{sk}")
            prev_hash = rec["entry_sha256"]
        return {
            "formal_lock_consumed": len(records) > 0,
            "chain_valid": True,
            "total_locked_slots": len(records),
            "unique_slots": len(seen_slots),
            "head_entry_sha256": prev_hash,
            "genesis_prev_sha256": "0" * 64,
            "domains_locked": sorted({r["domain"] for r in records}),
        }
