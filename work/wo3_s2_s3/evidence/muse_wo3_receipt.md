# Muse Cloud Independent Verification Receipt — `WO-3-S2-S3-20261225`

## 1. Execution & Governance Anchor
- **Branch & Baseline**: `main` (governance baseline `7bf05747058941ad6ee164ee97e6adac435e358a`, `WO-2.1` sealed commit `f61a242fe31cbd1e3bab7505fa9481f77318c335`)
- **Work Order Archive**: `handoff/workorders/WO-3-S2-S3-20261225.md` (`sha256 = 82532c7a8bac3951288d373f14c34188d0919d52ca4ef8667e95cb58f7a93919`)
- **Superseded Pre-Review Draft (recorded in audit replay)**: `WO-3-S2-S3-20261225-DRAFT-V1` (`7849e21fd96949e1a3489a89f2ac588539524be80ef80867d814a5ed09c74bf3`)
- **Statutory Final Verdict**: **`VERDICT_5_FALSIFIED_SURRENDER_SEAL_LINE`**
- **M1 Trajectory/SSL Verdict**: **`M1_SSL_PERMANENTLY_CLOSED_AT_M0`**

## 2. Scientific Budget & Data Isolation Ledger (`PRE20 < 1577836800`)
- `M_S2_unified_total`: `15 / 36` (`D0 = 3` + `S2_Tabular = 8` + `S2_Exp_Seq = 4`; statutory BH-FDR `q_15 <= 0.05`)
- `M_exit_paired`: `8 / 10` (`E1a..E4b` vs `E0`; statutory BH-FDR `q_8 <= 0.05`)
- `Task_D_Assembly_and_DualFriction_Audit`: `0` (`M = 0`)
- `M1_FullSpectrum_SSL`: `0` (`PERMANENTLY_CLOSED`)
- `Outer_2020_2023_K_formal`: `0` (`UNTOUCHED_LOCKED`)
- `GPU_MPS_Hours`: `0.0` (Pure CPU single-thread lock, max RSS across all tasks `<= 814.91 MB <= 1,100 MB`)
- `runs/evolution_ledger.jsonl`: `347` lines / `247,712` bytes (`705bd062bdf81f103468ab94a82477f40ac1060115b883f14f0f5a7f1dfea429`, `0` edits)

## 3. Key Quantitative Checkpoints
- **Locked Selections (Blind Independent)**: `F_best = L1_Logit_L2_Dual` (`0/12` passed 5 gates on full & `<=0.25R` domains; best `<=0.25R` `ΔP_garb = -1.58pp > -2.50pp` surrender line), `E_best = E3a` (`0/8` passed 4 gates; best paired `ΔR = +0.004745R < +0.020R` surrender line).
- **Winner's Curse Haircut (`2018-2019` `rolling_wf`)**: `+0.022770R/trade` (`PostHoc (F_best, E_best) = -0.024689R` vs `Causal_PriorYear_Selector = -0.047459R`).
- **Zero-DOF Dual Dimensionless Friction Gate (`kappa_sl <= 0.15` & `kappa_atr60 <= 0.20`, `M = 0`)**: `DUAL_PASS = 37,964 / 58,846` (`64.51%`); `TF_5m DUAL_PASS` (`2,880` trades, `63.94%`) baseline net `+0.011412R -> +0.026478R` (`CV4`) / `+0.016000R` (`WF`), whereas `TF_10m DUAL_PASS` is `52.97%` (`11,861 / 22,390`, `35.25%` `FAIL_ATR_ONLY`).
- **`35,000 RMB` Joint `(F_best_p65, E_best)` Survivability (`rolling_wf 2017-2019`)**: `1,044` accepted (`29.0/mo`), executed mean `-0.170384R`, ending equity `11,585.23 RMB` (`-66.899%`), `MaxDD = 69.986%`, `ALL_SMALLCAP_GATES_PASS = False`.

## 4. Zero-Trust Gate Status (`wo3_verification_receipt.json`)
- `Gate W3-1` (Causal W=200 Future-Tamper `0.0` & Inner-OOF Zero In-Sample Leakage): **`True`**
- `Gate W3-2` (500-Trade x 8-Rule Bar-by-Bar Replay, Gap-Open Zero-`3t` & Sidecar `<=1e-9`): **`True`**
- `Gate W3-3` (375,188-Row Priority-Queue Realized Equity Zero Future Interp & `Run48` `1lot_equiv`): **`True`**
- `Gate W3-4` (AST S2/S3 Blind Isolation, `0` `strategy-research-v2` Refs & 13 Upstream SHA-256s): **`True`**
