"""Deterministic orthogonal seed derivation and FormalLockStore single-run hash-chain ledger (pure stdlib)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .binding import SEED_DOMAINS, WORK_ORDER_ID
from .canonical import canonical_sha256, write_canonical_json

# Historical W23-P1 seed namespace prefix for zero-collision verification
W23_P1_SEED_NAMESPACE: str = "LC5-EVO-D1.2.1-W23-P1-V1"
CAL30_SEED_NAMESPACE: str = "LC5-EVO-D1.3-D13-L2-CAL30-01-V1"


def derive_seed_u64(
    *,
    protocol_hash: str,
    domain_tag: str,
    env_id: str,
    batch_id: str,
    replicate_id: int,
    stream_tag: str = "MAIN",
) -> int:
    """Derive deterministic 64-bit integer seed via SHA-256 over strictly separated domain tuple."""
    if domain_tag not in SEED_DOMAINS:
        raise ValueError(f"UNKNOWN_SEED_DOMAIN:{domain_tag}")
    payload = f"{CAL30_SEED_NAMESPACE}|{protocol_hash}|{domain_tag}|{env_id}|{batch_id}|{int(replicate_id)}|{stream_tag}"
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big", signed=False)


def derive_seed_hex(
    *,
    protocol_hash: str,
    domain_tag: str,
    env_id: str,
    batch_id: str,
    replicate_id: int,
    stream_tag: str = "MAIN",
) -> str:
    if domain_tag not in SEED_DOMAINS:
        raise ValueError(f"UNKNOWN_SEED_DOMAIN:{domain_tag}")
    payload = f"{CAL30_SEED_NAMESPACE}|{protocol_hash}|{domain_tag}|{env_id}|{batch_id}|{int(replicate_id)}|{stream_tag}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_seed_orthogonality_sample(
    *,
    protocol_hash: str,
    env_ids: Sequence[str],
    sample_reps: int = 50,
) -> Dict[str, Any]:
    """Verify zero collisions across all 8 domains x env_ids x sample_reps and vs W23-P1 namespace."""
    seen: Set[int] = set()
    total = 0
    collisions = 0
    for dom in SEED_DOMAINS:
        for eid in env_ids:
            for r in range(sample_reps):
                s = derive_seed_u64(
                    protocol_hash=protocol_hash,
                    domain_tag=dom,
                    env_id=eid,
                    batch_id="B0",
                    replicate_id=r,
                )
                total += 1
                if s in seen:
                    collisions += 1
                seen.add(s)
    # Check against W23-P1 namespace sample
    w23_collisions = 0
    for eid in env_ids:
        for r in range(sample_reps):
            d_w23 = hashlib.sha256(f"{W23_P1_SEED_NAMESPACE}|FORMAL|{eid}|B0|{r}".encode("utf-8")).digest()
            s_w23 = int.from_bytes(d_w23[:8], "big", signed=False)
            if s_w23 in seen:
                w23_collisions += 1
    return {
        "namespace": CAL30_SEED_NAMESPACE,
        "w23_p1_namespace": W23_P1_SEED_NAMESPACE,
        "namespaces_distinct": CAL30_SEED_NAMESPACE != W23_P1_SEED_NAMESPACE,
        "domains_checked": list(SEED_DOMAINS),
        "sample_seeds_checked": total,
        "internal_collisions": collisions,
        "w23_p1_collisions": w23_collisions,
        "zero_collision_verified": (collisions == 0 and w23_collisions == 0 and CAL30_SEED_NAMESPACE != W23_P1_SEED_NAMESPACE),
    }


class FormalLockStore:
    """Single-run append-only hash-chained lock store preventing silent re-rolls of formal/confirm slots."""

    def __init__(self, lock_dir: Path, protocol_hash: str) -> None:
        self.lock_dir = Path(lock_dir)
        self.protocol_hash = str(protocol_hash)
        self.chain_path = self.lock_dir / "formal_lock_chain.jsonl"
        self.lock_dir.mkdir(parents=True, exist_ok=True)

    def _read_chain(self) -> List[Dict[str, Any]]:
        if not self.chain_path.is_file():
            return []
        return [json.loads(ln) for ln in self.chain_path.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def acquire_and_seal_slot(
        self,
        *,
        slot_key: str,
        domain_tag: str,
        env_id: str,
        batch_id: str,
        n_replicates: int,
        result_sha256: str,
        summary_metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Acquire slot once (fail hard if slot_key already sealed with different result!) and append hash-chain link."""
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
            "domain_tag": domain_tag,
            "env_id": env_id,
            "batch_id": batch_id,
            "n_replicates": int(n_replicates),
            "seed_first_hex": derive_seed_hex(
                protocol_hash=self.protocol_hash, domain_tag=domain_tag, env_id=env_id, batch_id=batch_id, replicate_id=0
            ),
            "seed_last_hex": derive_seed_hex(
                protocol_hash=self.protocol_hash, domain_tag=domain_tag, env_id=env_id, batch_id=batch_id, replicate_id=max(0, n_replicates - 1)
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
            "chain_valid": True,
            "total_locked_slots": len(records),
            "unique_slots": len(seen_slots),
            "head_entry_sha256": prev_hash,
            "genesis_prev_sha256": "0" * 64,
            "domains_locked": sorted({r["domain_tag"] for r in records}),
        }
