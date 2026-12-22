# D13-L2-CAL30-03-SCOPE (V1.0) — Step 3A Pure Entry-Ranking Scope Confirmation Report

## 0. Verdict & Hard Boundary Locks

| Key | Value |
|---|---|
| `WORK_ORDER` | `D13-L2-CAL30-03-SCOPE` |
| `BRANCH` / `REQUIRED_PARENT_SHA` | `codex/stop-r2p1-closure-archive` / `cfaf055de8765e09481fe5cf651ba0bee134f782` |
| `PROTOCOL_HASH` | `a32b9e7c2c1478083d4f7a549ca3e1c0a0293ac27f6108d6513b3432f83f6b07` |
| `SEED_NAMESPACE` | `LC5-D13-L2-CAL30-V3-SCOPE` |
| `ENGINEERING_RESULT` | `ENGINEERING_PASS_PENDING_L3` |
| `CALIBRATION_RESULT` | **`CALIBRATION_PASS`** |
| `CALIBRATION_SCOPE` | `STEP_3A_G1_ENTRY_RANKING` |
| `CALIBRATION_PROTOCOL` | `D13-L2-CAL30-03-SCOPE` |
| `LOW_BASE_RATE_DELTA_POWER` | `DESCRIPTIVE_MDE_LIMITED` |
| `G2_FORMAL_CALIBRATION` | `NOT_ESTABLISHED` |
| `G2_FORMAL_PROMOTION` | `NOT_AUTHORIZED` |
| `CAL30_V1` / `CAL30_V2` / `CLOSEOUT` | `CALIBRATION_FAIL` / `CALIBRATION_FAIL` / `VERIFIED_PASS` |
| `REAL_Y` / `SCIENTIFIC_TICKETS` | `0` / `0` |
| `STEP_3A` / `STEP_3B` / `NEXT` | `NOT_ISSUED` / `DEFERRED` / `NONE` |
| `FORMAL_SLOTS` / `TOTAL_REPLICATES` | `5` / `14000` |
| `FORMAL_LOCK_HEAD_SHA256` | `df874c0a4b3fa1363ab99500327d3ef60ea1f95254559ec93b443c020075e948` |

## 1. Stage A Upstream Binding, Engine Equivalence & Guard Isolation

- Upstream files verified: `14` / POOL30 Parquets verified: `10` (`outer_clean_events=3776`, `outer_unique_waves=2086`).
- 5-cell frozen V2 DGP parameter & gamma SHA-256 bindings: `all_verified=True` (zero recalibration).
- V3 vs frozen V2 engine equivalence max abs diff: `0.000e+00` (`<= 1.0e-13`, `bit_exact_g0_g7_decisions=True`).
- Guard isolation: sentinels blocked `4/4`, `unexpected_denials=0`, `real_y=0`, `protected_all_unchanged=True`.
- Seed zero-collision (`LC5-D13-L2-CAL30-V3-SCOPE`): consumed `71960`, `inter_v1=0`, `inter_v2=0`, `inter_w23=0`, `internal=0`.

## 2. SCOPE035:P01 Independent 6,000-Replicate Confirmation (`calendar_5d`)

| Slot | Count / 6,000 | Rate | Wilson 95% CI | Min Required (`>=0.8000` LB) | Verdict |
|---|---:|---:|---|---:|---|
| `L2-01` (`S1`) | `4936 / 6000` | `82.27%` | `[81.28%, 83.21%]` | `4,861` (`4,860` blocked) | `PASS` |
| `L2-02` (`S2`) | `5138 / 6000` | `85.63%` | `[84.72%, 86.50%]` | `4,861` (`4,860` blocked) | `PASS` |

- Micro-batch disclosure: `batch_size=50`, `n_batches=120`, `S1 batch mean/sd=0.8227/0.0523`, `S2 batch mean/sd=0.8563/0.0477`.
- Non-voting historical reference preserved unchanged: `V2 FORMAL=1,644/2,000`, `V2 CONFIRM=1,625/2,000`, `FORMAL+CONFIRM=3,269/4,000 (voting=False)`, `DEV_SENSITIVITY=4,096/5,000 (voting=False)`.

## 3. G0 Support, Direct Joint Intersections, Conditional Coverage & Safety (`calendar_5d`)

| Cell | N | `N_S (G0=1)` | Support | Min 4-Arm Cond Cov / `N_S` | Cov Verdict | Fam Nom FP in `G0=1` | `P06` Cond Full `G1` (`S1`/`S2`) |
|---|---:|---:|---:|---|---|---|---:|
| `SCOPE035:P01` | `6000` | `6000` | `100.00%` | `5785/6000` | `PASS` | N/A | - |
| `SCOPE020:N10` | `2000` | `907` | `45.35%` | `880/907` | `PASS` | `1/907` (PASS) | - |
| `SCOPE020:N13` | `2000` | `1487` | `74.35%` | `1417/1487` | `PASS` | `11/1487` (PASS) | - |
| `SCOPE020:P05` | `2000` | `1565` | `78.25%` | `1499/1565` | `PASS` | N/A | DESCRIPTIVE (`S1_nom=1235/1565`, `S2_nom=1220/1565`) |
| `SCOPE020:P06` | `2000` | `1480` | `74.00%` | `1422/1480` | `PASS` | N/A | `1408/1480` (`95.14%`) / `1437/1480` (`97.09%`) |

## 4. Conditional Target Drift Envelope (§6.4)

| Cell | Rule | `E[theta_cond \| G0=1]` (`s1_X`, `s1_Y`, `s2_X`, `s2_Y`) | `G0=1` Drift (`s1_Y`, `s2_Y`) | Passed |
|---|---|---|---|---|
| `SCOPE035:P01` | `P01_Y_IN_0085_0115` | `0.076098, 0.009799, 0.076390, 0.010091` | `+0.000000, +0.000000` | `True` |
| `SCOPE020:N10` | `ZERO_ARMS_ABS_LE_0015` | `0.000100, 0.000017, 0.000067, -0.000016` | `+0.000007, -0.000012` | `True` |
| `SCOPE020:N13` | `ZERO_ARMS_ABS_LE_0015` | `0.083100, -0.000685, 0.083129, -0.000656` | `-0.000010, +0.000008` | `True` |
| `SCOPE020:P05` | `DESCRIPTIVE_ONLY` | `0.126210, 0.009956, 0.126205, 0.009951` | `+0.000028, +0.000075` | `True` |
| `SCOPE020:P06` | `P06_Y_IN_0170_0230` | `0.128815, 0.020205, 0.128871, 0.020262` | `+0.000069, +0.000165` | `True` |

## 5. Long-Block Stress (`calendar_10d` / `calendar_30d`) & Historical HOLD Disclosure (§7.5)

- Long-block conditional safety hard gate: `calendar_10d=True`, `calendar_30d=True`, `long_dependence_review_required=False`.
- Preserved V2 historical long-block power HOLDs (non-overridden): `10d:P04 S1=1,635/2,000`, `30d:P01 S1=1,605/2,000`, `30d:P04 S1=1,621/2,000`.

| Cell | `5d` (`S1/S2` nom; min cov) | `10d` (`S1/S2` nom; min cov) | `30d` (`S1/S2` nom; min cov) |
|---|---|---|---|
| `SCOPE035:P01` | `4936/5138`; `5785/6000` | `4921/5109`; `5789/6000` | `4858/5068`; `5801/6000` |
| `SCOPE020:N10` | `1/1`; `880/907` | `1/1`; `880/907` | `1/0`; `884/907` |
| `SCOPE020:N13` | `8/7`; `1417/1487` | `9/8`; `1416/1487` | `7/7`; `1420/1487` |
| `SCOPE020:P05` | `1545/1539`; `1499/1565` | `1540/1530`; `1500/1565` | `1485/1480`; `1505/1565` |
| `SCOPE020:P06` | `1960/1981`; `1422/1480` | `1960/1980`; `1420/1480` | `1948/1970`; `1426/1480` |

## 6. Low Base-Rate MDE Profile & Zero-Extra-Fit G2 Readiness (§8)

- Direct synthetic evidence anchors: `{0.20, 0.35, 0.50}` only (`unsimulated_028_072_cutoff_forbidden=True`); `BR020:P05` locked `DESCRIPTIVE_MDE_FLOOR`.
- `G2` hard flags: `G2_FORMAL_CALIBRATION=NOT_ESTABLISHED`, `G2_DIAGNOSTIC_REPORTING=AVAILABLE`, `G2_FORMAL_PROMOTION=NOT_AUTHORIZED`.

| Cell | `BS(M0)` | `BS(Unord)` | `BS(L2-01)` | `BS(L2-02)` | `Skill(L2-01 vs Base)` | `Skill(L2-02 vs Base)` | Platt Fallback Rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| `SCOPE035:P01` | `0.221405` | `0.210828` | `0.208817` | `0.208624` | `0.075345` | `0.076197` | `0.00%` |
| `SCOPE020:N10` | `0.169071` | `0.166108` | `0.166004` | `0.166039` | `-0.103711` | `-0.103919` | `75.95%` |
| `SCOPE020:N13` | `0.156389` | `0.149067` | `0.149171` | `0.149170` | `0.012908` | `0.012912` | `2.06%` |
| `SCOPE020:P05` | `0.156091` | `0.142133` | `0.141163` | `0.140933` | `0.070523` | `0.071990` | `1.18%` |
| `SCOPE020:P06` | `0.149080` | `0.136488` | `0.134481` | `0.133934` | `0.076857` | `0.080559` | `1.00%` |

## 7. Waterfall Conservation, Resource Usage & Tamper Suite (§10, §12)

- `SCOPE020:P06` `calendar_5d` waterfall bridge: `S1 G0=1480`, `G7=1408`, `noG0(bm[0])=1879`; `S2 G7=1437`, `noG0(bm[0])=1922`.
- Compute & quota: `wall=30.86 min <= 60.0`, `cpu=2.487 core-h <= 6.0`, `peak_rss=0.46 GiB <= 16.0`, `gpu=0`, `subagents=1/1 x 1/1`.
- Tamper suite: `22/22` (`status=PASS`, `4861_pass=True`, `4860_blocked=True`).
- Gate issues summary: `safety_failures=0`, `hard_failures=0`, `safety_holds=0`, `drift_holds=0`, `long_block_holds=0`, `hard_holds=0`.
