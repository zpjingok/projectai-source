# Package 05 / EV14 (+ Conditional EV13) Summary (`PKG05_SUMMARY.md`)

```text
Work order        = CP-4 / Container 4A / Package 05 (EV14 first -> conditional EV13)
240m/60m pool     = 31006 eligible parents (62012 rows; 20538 complete-4-child; 3880 block_8_240m)
EV14 (G2 slot 3)  = P0 P0_BLIND_PRECHECK_PASS / P1 CALIBRATION_PASS / P2 G2_SLOT_FAIL / slot p 0.068097
EV13 (G2 slot 5)  = DEFERRED_NO_UPSTREAM_U_POSITIVE / slot p 1.000000
m_U               = 6 (never shrunk; CP-4 final 6-slot Holm complete)
Ledger rows       = 423:EV14_PRE_REGISTERED, 424:EV14_FINAL_RESULT, 425:EV13_CONDITIONAL_GATE_EVALUATED, 426:EV13_FINAL_RESULT
Highest verdict   = PKG05_COMPLETE_PENDING_REDTEAM / NEXT_NONE
```

- Primary full-pool `C_240` vs `B_240` (`B=20,000` bootstrap): `Δmacro_OVR_AUC [0,1]` = 0.002280 (Bonf LB -0.001392), `Brier_skill` = 0.000393 (Bonf LB -0.000261); complete-4 subset `Δmacro` = 0.003377, `Brier_skill` = 0.000601.
- Isolation: locked = 0, repo_other = 0, network = 0, trace events = 5089 (`stage_sum` = 5089); budget wall 105.73 min / CPU 5.0808 core-h.
- Full details: `REPORT.md`; evidence: `evidence/*.json`.

