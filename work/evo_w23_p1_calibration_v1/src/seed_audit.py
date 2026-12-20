"""Full 22-slot x 3-stage + historical 64-bit seed derivation and collision audit (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Set, Tuple

from .binding import ALL_22_SLOTS, CARD_ORDER, ENV_ORDER, SURVIVING_CARDS
from .calibration_v2 import FORMAL_N, derive_seed


def collect_historical_forbidden_seeds() -> Tuple[int, ...]:
    """Build deterministic sample set of historical project seeds (20261216, EV10/11/14/16, CAL-REV1)."""
    hist: Set[int] = set()
    # Base integer roots and offsets from prior packages
    for base in (20261216, 20261217, 20261218, 20261219):
        for off in range(0, 256):
            hist.add(base + off)
    # CAL-REV1 historical fixture seeds
    for card in ("CAL_FIXTURE_S1", "CAL_FIXTURE_S2", "CAL_FIXTURE_J1", "EV10", "EV11", "EV14", "EV16"):
        for env in ("N0", "P1_delta", "P1_2delta"):
            for stage in ("search", "confirm", "formal"):
                for d in range(32):
                    hist.add(derive_seed(card, env, "CAL_REV1_20261219", stage, 0, d, "all"))
                    hist.add(derive_seed(card, env, "20261216", stage, 0, d, "formal_all"))
    return tuple(sorted(hist))


def _sha256_sorted_ints(vals: Iterable[int]) -> str:
    h = hashlib.sha256()
    for v in sorted(vals):
        h.update(str(int(v)).encode("ascii") + b"\n")
    return h.hexdigest()


def audit_slot_seeds_exact(
    *,
    card: str,
    env: str,
    seed_root: str,
    search_iter_draw_counts: Sequence[Tuple[int, int]],
    confirm_n: int,
    formal_n: int,
    search_comp: str = "effect",
    confirm_comp: str = "effect",
    formal_comp: str = "formal_all",
    forbidden_historical: Set[int],
) -> Dict[str, Any]:
    """Derive exact stage seed sets for one slot and compute SHA-256 commitments matching SeedRegistry."""
    s_search: Set[int] = set()
    for it_id, n_draws in search_iter_draw_counts:
        for d in range(int(n_draws)):
            s_search.add(derive_seed(card, env, seed_root, "search", int(it_id), d, search_comp))

    s_confirm: Set[int] = set()
    for d in range(int(confirm_n)):
        s_confirm.add(derive_seed(card, env, seed_root, "confirm", 0, d, confirm_comp))

    s_formal: Set[int] = set()
    for d in range(int(formal_n)):
        s_formal.add(derive_seed(card, env, seed_root, "formal", 0, d, formal_comp))

    expected_search = sum(int(n) for _, n in search_iter_draw_counts)
    within_search_dup = expected_search - len(s_search)
    within_confirm_dup = int(confirm_n) - len(s_confirm)
    within_formal_dup = int(formal_n) - len(s_formal)

    inter_sc = len(s_search & s_confirm)
    inter_sf = len(s_search & s_formal)
    inter_cf = len(s_confirm & s_formal)
    all_slot = s_search | s_confirm | s_formal
    hist_hits = len(all_slot & forbidden_historical)

    return {
        "card": card,
        "env": env,
        "seed_root": seed_root,
        "counts": {
            "search": len(s_search),
            "confirm": len(s_confirm),
            "formal": len(s_formal),
            "total": len(all_slot),
        },
        "within_stage_duplicates": {
            "search": within_search_dup,
            "confirm": within_confirm_dup,
            "formal": within_formal_dup,
        },
        "cross_stage_intersections": {
            "search_confirm": inter_sc,
            "search_formal": inter_sf,
            "confirm_formal": inter_cf,
        },
        "historical_collisions": hist_hits,
        "stage_commitments_sha256": {
            "search": _sha256_sorted_ints(s_search),
            "confirm": _sha256_sorted_ints(s_confirm),
            "formal": _sha256_sorted_ints(s_formal),
        },
        "all_seeds_set": all_slot,
    }


def run_full_22slot_seed_audit(
    slot_stage_plans: Mapping[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Audit all 22 slots across search/confirm/formal + cross-slot + historical 64-bit collision freedom.

    slot_stage_plans maps f"{card}:{env}" -> {
        "search_iter_draw_counts": [(iter_id, n_draws), ...],
        "confirm_n": int,
        "formal_n": int,
    }.
    """
    hist_tuple = collect_historical_forbidden_seeds()
    hist_set = set(hist_tuple)

    global_seen: Set[int] = set()
    cross_slot_collisions = 0
    within_stage_duplicates_total = 0
    cross_stage_collisions_total = 0
    historical_collisions_total = 0
    per_slot_summary: Dict[str, Dict[str, Any]] = {}
    total_unique_seeds = 0

    for card, env in ALL_22_SLOTS:
        key = f"{card}:{env}"
        plan = slot_stage_plans[key]
        seed_root = SURVIVING_CARDS[card]["seed_root"]
        res = audit_slot_seeds_exact(
            card=card,
            env=env,
            seed_root=seed_root,
            search_iter_draw_counts=plan.get("search_iter_draw_counts", ()),
            confirm_n=int(plan.get("confirm_n", 0)),
            formal_n=int(plan.get("formal_n", 0)),
            forbidden_historical=hist_set,
        )
        slot_seeds: Set[int] = res.pop("all_seeds_set")
        overlap = len(global_seen & slot_seeds)
        cross_slot_collisions += overlap
        global_seen.update(slot_seeds)

        within_stage_duplicates_total += sum(res["within_stage_duplicates"].values())
        cross_stage_collisions_total += sum(res["cross_stage_intersections"].values())
        historical_collisions_total += res["historical_collisions"]
        total_unique_seeds += res["counts"]["total"]
        per_slot_summary[key] = res

    total_collisions = (
        within_stage_duplicates_total
        + cross_stage_collisions_total
        + cross_slot_collisions
        + historical_collisions_total
    )
    return {
        "slots_audited": len(ALL_22_SLOTS),
        "cards": list(CARD_ORDER),
        "environments_per_card": len(ENV_ORDER),
        "historical_forbidden_count": len(hist_tuple),
        "total_unique_seeds_audited": len(global_seen),
        "sum_slot_unique_seeds": total_unique_seeds,
        "within_stage_duplicates_total": within_stage_duplicates_total,
        "cross_stage_collisions_total": cross_stage_collisions_total,
        "cross_slot_collisions_total": cross_slot_collisions,
        "historical_collisions_total": historical_collisions_total,
        "total_collisions": total_collisions,
        "all_disjoint_passed": bool(total_collisions == 0 and len(global_seen) == total_unique_seeds),
        "per_slot": per_slot_summary,
    }
