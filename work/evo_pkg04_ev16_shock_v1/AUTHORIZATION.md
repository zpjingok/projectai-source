# Authorization (`CP-3 / Container 3C / Package 04 / EV16`)

- Authorized by coordinator board brief `#31` under `LC5-EVO-D1.2` + `D-88` `CP-3`.
- Exclusive write directory: `work/evo_pkg04_ev16_shock_v1/` plus append-only `EV16` rows (`trial_id = 421, 422`) in `runs/evolution_ledger.jsonl`.
- Strict serial execution, `<= 4` workers, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network, `0` Codex dependency.
- Upstream read-only anchors (`U20`, `PKG03`, `core_v1`, `AGENTS.md`, `EV00..03`): `0` byte edits.
- Ceiling self-report: `NEXT_NONE` (awaiting independent local RedTeam audit).
