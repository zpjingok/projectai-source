# Container 4D / Package 06 (`EV21` Fixed-Entry Exit · `G4` · `m_action = 12`) Summary (`EV21_SUMMARY.md`)

```text
Work order                = LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 / EV21 (Fixed-Entry Adaptive Exit vs Hold · G4 · m_action = 12)
Action family m_action    = 12 (alpha/12 = 0.004167; NEVER shrunk < 12)
Inherited ceiling (4C)    = DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN (route_d_promotion = False)
EV03 E1 reconciliation    = 1088/1088 exact reason matches (max_pnl_diff = 0.000000 CNY)
Suite 1 (Seq False-Exit)  = CALIBRATION_PASS (N0=91, N1=66, N2_slow=0 <= 126; P1_exhaustion=1776 >= 1636)
Suite 2 (G4 Control-N3v3) = CALIBRATION_FAIL (8/8 nulls PASS; P1_delta=33/2000, P1_2delta=154/2000 FAIL; MDE_sanity=1821/2000 PASS)
Blind outer MDE (80%)    = 0.0976 R_ref (m=12, sync30d, 4.9x delta=0.02) | single alpha=0.05: 0.0697 R_ref
Outer 2020..2023 P2       = LOCKED_BY_P1_STOP (outer_2020_2023_unblinded = False)
Ledger appends            = 429:EV21_PRE_REGISTERED, 430:EV21_FINAL_RESULT, 431:SEC10_6_3_4_DEFERRED_PRE_REGISTERED, 432:SEC10_6_3_4_DEFERRED_FINAL_RESULT
Final status              = EV21_P1_CALIBRATION_FAIL_NO_UNBLIND / DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN / NEXT_NONE
```

- **Isolation & Trace:** `locked = 0`, `repo_other = 0`, `network = 0`, `trace_events = 2465` (`stage_sum = 2465`, `delta = 0`), `max_close_ts = 1703675700 < 1704067200`, `DCE.p INC-E01-S2-01` retained (`0` new exposure).
- **Budget (`L` Tier):** Builder wall `17.7152 / 380.00 min`, CPU `0.011653 / 38.00 core-h`, peak RSS `158.66 MiB`, `within_all_caps = True`.
- **Full Details:** `REPORT.md`; evidence: `evidence/*.json`.
