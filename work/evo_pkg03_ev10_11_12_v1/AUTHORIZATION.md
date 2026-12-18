# Authorization (`CP-3 / Container 3B / Package 03`)

- Authorized by coordinator board brief `#27` under `LC5-EVO-D1.2` + `D-88` `CP-3`.
- Exclusive write directory: `work/evo_pkg03_ev10_11_12_v1/` plus append-only rows in `runs/evolution_ledger.jsonl`.
- Strict serial execution, `<= 4` workers, `OMP_NUM_THREADS=1`, peak RAM `< 4 GB`, `0` network, `0` Codex dependency.
- Upstream sealed read-only anchor: `work/evo_u20_mother_baseline_v1/` (0 byte edits).
- Ceiling self-report: `NEXT_NONE` (awaiting `redteam-pkg03` local audit).
