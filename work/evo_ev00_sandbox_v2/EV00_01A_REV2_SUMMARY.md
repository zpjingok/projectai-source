# EV00 / 01a_rev2 Outer Delivery Summary (`LC5-EVO-D1.2`)

## 1. Self-Report Status & Scope
- **Order / Supersedes**: `LC5-EVO-D1.2 / 01a_rev2 / EV00` (`supersedes: work/evo_ev00_sandbox_v1`, sealed read-only and untouched)
- **Exclusive Directory**: `work/evo_ev00_sandbox_v2/`
- **Engineering Self-Report**: `INTERFACE_PASS_PENDING_REVIEW` (`all_pass = True`, `0` boundary incidents)
- **Scientific Status**: `CALIBRATION_NOT_RUN / MARKET_NOT_TESTED`
- **Next Execution Authority**: `NEXT_NONE`

## 2. Review Archive & Deterministic Fingerprints
- **Review Zip (`work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip`)**: `90917` bytes, SHA-256 `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e`
- **Inner `ARTIFACT_MANIFEST.json`**: SHA-256 `4f5278276f3faf4d51b2a30a173228fd69d0311074f654fd7923333965a16afb` (`34` verified files + manifest = `35` total files; `0` symlinks, `0` host personal paths, `0` real-data tensors/tables)
- **`evidence/REPORT.md`**: `bc33cc0351794de133a959e84980df12ed74a907f67bd546b6a9527e48472d48`
- **`evidence/checks.json`**: `6e7f4dd083e462abbd8434ae94a9567947b8e571841677955a94403552c86d72`
- **`evidence/fixture_truth.json`**: `2ae425e3a58ae0345bdfaac107f55b70cbb01a1d90295cd65b5817e51b7b4ee5`
- **`evidence/min_tables.json`**: `382e86d408d6245db7a6fdb2a9225da64888d21b500f16f8d5eebc84e55262be`
- **`evidence/mutation_diff.json`**: `af17b7c3aaad32d38bca7e39bf00719394efb17814a3e10c5f221ea06fa2d116`
- **`evidence/results.json`**: `53ab4869c05d0e6b316fc8697798da7c6f9cdd0e7217f503245fc8433beb875d`
- **`evidence/schema_map.json`**: `9483c49bcf8c9e3beb1f939f343e49b460648a8389148b998429801c50e90b55`
- **`evidence/smoke_trace.jsonl`**: `1b1928a17c77bc5088dac73c3b8d15a3a5f42f0150b3272c6441ad205eb93f01`

## 3. Verification Counts & 6 Adjudicated Fixes
- **Source & Boundary IDs**: `51 / 51` (`44/44` source + `7/7` boundary), `265 / 265` sub-assertions passed
- **Three-View / Seven-Table Invariants**: `16 / 16`
- **Smoke Wiring (`20261216|EV00_SMOKE_D12|<ENV>|<RR>` big-endian `uint64`)**: `40 / 40` unique IDs, `26 / 40` traces flipped selected column between `pen=0.0` and `0.05`, `10 / 10` wiring mutations passed
- **Manual Wilson 95% Boundary Checks (`N=2000`, `z=1.95996398454` vs 50-digit Decimal)**: `12 / 12`
- **AST Static Audit**: `8` Python files, `0` non-stdlib imports, `truth<->iface` cross-import = `False`, inline `raise` in `cases.py` = `0`, cases calling `iface.*` = `51 / 51`
- **Dual Empty-Directory Replays (`replay01`, `replay02`) + Unzipped Archive Replay**: `8 / 8` deterministic files matched SHA-256 `100%` byte-for-byte

## 4. Budget Ledger (`S` Tier: `60.00 min` / `2.0000 core-h`)
- **`v1` Historical Sunk Cost**: `14.59 min` wall / `0.2431` conservative core-h
- **`v2` Actual Usage (incl. packaging)**: `17.7271 min` wall (`<= 33.41 min` net cap) / measured Python CPU `1.489166 s` (`0.000414 core-h`), conservative 1-core `0.2955 core-h`, conservative 2-core cap `0.5909 core-h` (`<= 1.3569 core-h` net cap), peak RSS `26.25 MiB`
- **Remaining `S` Pool for Independent Review**: `27.6829 min` wall (`>= 12.00 min` required) / `1.4614` (1-core) to `1.166` (2-core) core-h (`>= 0.4000 core-h` required)
