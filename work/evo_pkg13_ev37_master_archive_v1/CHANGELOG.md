# Changelog — `work/evo_pkg13_ev37_master_archive_v1/`

## v1.0.0 (2026-12-18T17:35:56Z) — Container 5A / Package 13 (`EV37`) Master Archive Release
- Copied and hardened `src/core_v2/` from `work/evo_pkg06_ev21_exit_v1/src/core_v2/` (pure Python 3.9.6 stdlib): added CP-5 zero-parquet & post-2023 tokens (`2024`, `2025`, `2026`, `test_core_v1.py`, `market-data/`, `.parquet`), sealed `work/evo_pkg06_`, denied `AGENTS.md` reads, and eliminated literal host-path tokens (`ADV-CP4-GEM-01`).
- Implemented full-trial master ledger (`341` pre-existing rows parsed + full `LC5-EVO` Master Card Registry with `0` promoted winners and Cross-Route Zero-Contamination Preservation Clause), 6-category Statutory Exclusion Ledger + quantitative negative-result heritage extracted live from sealed JSONs, Kahn-verified acyclic Dependency DAG + `src/query_archive.py` CLI (`--lineage`, `--impact`), and live disk-verified Snapshot Registry (`ADV-CP4-GEM-02`).
- Appended authorized rows `trial_id = 433, 434` (`L342..L343`) to `runs/evolution_ledger.jsonl` with triple-prefix byte verification (`319/331/341`), built 24-case tamper-test harness and pure-stdlib unit tests.

## v1.0.1 (2026-12-18) — `ADV-CP4-GEM-01` Prose/Docstring Sanitization (Zero Evidence or Ledger Changes)
- Removed literal host-path example tokens from `PROTOCOL.json` advisory description prose and `src/{ev37_core,preregister_ev37,verify_ev37}.py` docstrings so regex/grep scans across the entire bundle return `0` matches outside `tests/`.
- Preserved `preregistered_v1_0_0_sha256` (`ef8af49338fb813dc341202c3b0c42f322510beddc142a7817f7357eb56b588a`, matching `runs/evolution_ledger.jsonl` `L342..L343`) and kept all `evidence/*.json` digests byte-identical.

