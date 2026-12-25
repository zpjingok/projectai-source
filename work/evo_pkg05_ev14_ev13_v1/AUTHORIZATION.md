# Authorization (`CP-4 / Container 4A / Package 05 / EV14 -> conditional EV13`)

- Authorized by coordinator board brief `#35` under `LC5-EVO-D1.2` + `D-88` `CP-4` (strict serial, single machine, `0` Codex dependency).
- Exclusive write directory: `work/evo_pkg05_ev14_ev13_v1/` plus append-only rows `trial_id = 423..426` in `runs/evolution_ledger.jsonl`.
- `<= 4` worker processes, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network; builder target `<= 380 min / 38 core-h`.
- Read-only: `e08_backtest/core_v1/**`, `knowledge/**`, `handoff/**`, `AGENTS.md`, `quant_lib/**`, `live_monitor/**`, all sealed sandboxes.
- Ceiling self-report: `NEXT_NONE` (awaiting independent local RedTeam).
