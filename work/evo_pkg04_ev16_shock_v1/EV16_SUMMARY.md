# Package 04 / EV16 Summary (`EV16_SUMMARY.md`)

```text
Work order        = CP-3 / Container 3C / Package 04 (EV16 Big-Bar Shock)
Shock trigger     = D8_shock >= 1.5 (4,424 bars; 1,921 train / 2,447 outer scorable)
EV16 (G2 slot 4)  = P0 P0_BLIND_PRECHECK_PASS / P1 CALIBRATION_PASS / P2 G2_SLOT_FAIL / slot p 0.445878
m_U               = 6 (never shrunk; CP-3 master Holm complete)
Ledger rows       = 421:EV16_PRE_REGISTERED, 422:EV16_FINAL_RESULT
Highest verdict   = EV16_COMPLETE_PENDING_REDTEAM / NEXT_NONE
```

- Primary `C_shock` vs `B_shock`: `Δmacro_OVR_AUC [0,1]` = 0.001514 (Bonf LB -0.022878), `Brier_skill` = 0.000297 (Bonf LB -0.003594); pure-D-75 `no_clock` `Δmacro` = 0.029775, `Brier_skill` = 0.001413.
- `D8_entry >= 1.5` diagnostic (`DIAGNOSTIC_ONLY_NO_EXTRA_SLOT`): `AP/pi` = 1.1183, `Q80 lift` = 1.1189, signed-gap conservation `< 1e-12` = `True`.
- Isolation: locked = 0, repo_other = 0, network = 0, trace events = 8679; budget wall 53.85 min / CPU 2.6582 core-h.
- Full details: `REPORT.md`; evidence: `evidence/*.json`.

