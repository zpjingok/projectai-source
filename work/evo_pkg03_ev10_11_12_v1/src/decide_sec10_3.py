"""Budget pruning gate for SEC10_3 (§10.3) per D1.2 §8.3 after EV10 + EV11 + EV12 complete.

If > 60% of the 380 min builder wall target (228 min) OR > 60% of 38 core-h (22.8 core-h) is used,
OR remaining wall/CPU is insufficient (< 25% = 95 min / 9.5 core-h) for a full SEC10_3 (P0+P1 N=2000 + P2 B=20000),
cleanly writes `evidence/sec10_3_decision.json` with `status = "DEFERRED_BUDGET"`, `p_value = 1.0`, `m_U = 6` intact,
plus `evidence/ledger_detail_sec10_3_pre.json` & `evidence/ledger_detail_sec10_3_final.json`.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

SANDBOX_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    proto = json.loads((SANDBOX_DIR / "PROTOCOL.json").read_text(encoding="utf-8"))
    start = dt.datetime.strptime(proto["budget_contract"]["assignment_started_at_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    now = dt.datetime.now(dt.timezone.utc)
    wall_min = (now - start).total_seconds() / 60.0
    rows = [json.loads(ln) for ln in (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    cpu_ch = sum(float(r.get("total_cpu_seconds", r.get("cpu_seconds", r.get("worker_cpu_seconds", 0.0)))) for r in rows) / 3600.0
    w_pct = wall_min / 380.0
    c_pct = cpu_ch / 38.0
    rem_w = 380.0 - wall_min
    # Empirical full SEC10_3 cost estimate from actual measured Package-03 timings (D1.2 §8.3 x1.25 safety):
    # Measured EV10 11-env P1 (96.4 min) + P2 3-arm IU B=20,000 (~30 min) + 512-bar build & P0 (~10 min) = 136.4 min; x1.25 = 170.5 min.
    est_sec_min = 170.5
    defer = (w_pct > 0.60) or (c_pct > 0.60) or (rem_w < max(95.0, est_sec_min))
    dec = {
        "schema_version": "PKG03_SEC10_3_DECISION_V1",
        "decided_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "card": "SEC10_3", "slot_id": "U_SLOT_06_SEC10_3", "family_m_U": 6, "m_U_never_shrunk": True,
        "elapsed_builder_wall_minutes": round(wall_min, 2), "builder_wall_cap_minutes": 380.0,
        "wall_used_fraction": round(w_pct, 4), "elapsed_cpu_core_hours": round(cpu_ch, 4),
        "cpu_used_fraction": round(c_pct, 4), "remaining_builder_wall_minutes": round(rem_w, 2),
        "estimated_full_sec10_3_wall_minutes": est_sec_min,
        "status": "DEFERRED_BUDGET" if defer else "ELIGIBLE_TO_RUN",
        "p_value": 1.0,
        "reason": (
            "D1.2 §8.3 pruning rule triggered after EV10+EV11+EV12: elapsed %.2f / 380.0 min (%.1f%%), remaining %.2f min < estimated %.1f min for full SEC10_3 (P0+P1 N=2000 + P2 B=20000 + RedTeam reserve). Cleanly deferred with p = 1.0 and m_U = 6 intact."
            % (wall_min, 100.0 * w_pct, rem_w, est_sec_min)
            if defer else "Remaining budget sufficient for full SEC10_3."
        ),
    }
    ev = SANDBOX_DIR / "evidence"
    (ev / "sec10_3_decision.json").write_text(json.dumps(dec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if defer:
        (ev / "ledger_detail_sec10_3_pre.json").write_text(json.dumps({
            "work_order_id": "CP-3 / 3B / Package 03", "card": "SEC10_3", "slot_id": "U_SLOT_06_SEC10_3",
            "family_m_U": 6, "role": "G1_NESTED_MULTISCALE_OPTIONAL_PER_BUDGET",
            "budget_check_wall_min": dec["elapsed_builder_wall_minutes"],
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (ev / "ledger_detail_sec10_3_final.json").write_text(json.dumps({
            "work_order_id": "CP-3 / 3B / Package 03", "card": "SEC10_3", "slot_id": "U_SLOT_06_SEC10_3",
            "final_status": "DEFERRED_BUDGET", "status": "DEFERRED_BUDGET", "p_value": 1.0, "family_m_U": 6,
            "reason": dec["reason"], "elapsed_builder_wall_minutes": dec["elapsed_builder_wall_minutes"],
        }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(dec, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
