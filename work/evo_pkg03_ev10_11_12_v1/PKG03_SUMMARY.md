# Package 03 Summary (`PKG03_SUMMARY.md`)

```text
Work order        = CP-3 / Container 3B / Package 03 (EV10 -> EV11 -> EV12 -> SEC10_3)
EV10 (G1 slot 1)  = P1 CALIBRATION_FAIL / P1_STOP_NO_UNBLIND / slot p 1.00000
EV11 (G2 slot 2)  = P1 CALIBRATION_PASS / G2_SLOT_FAIL / slot p 0.68902
EV12 (knowledge)  = 2020:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2021:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2022:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2023:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None)
SEC10_3 (slot 6)  = DEFERRED_BUDGET (p = 1.000)
m_U               = 6 (never shrunk)
Ledger rows       = 413:EV10_PRE_REGISTERED, 414:EV10_FINAL_RESULT, 415:EV11_PRE_REGISTERED, 416:EV11_FINAL_RESULT, 417:EV12_PRE_REGISTERED, 418:EV12_FINAL_RESULT, 419:SEC10_3_PRE_REGISTERED, 420:SEC10_3_FINAL_RESULT
Highest verdict   = PKG03_COMPLETE_PENDING_REDTEAM / NEXT_NONE
```

- EV11 challenger vs B_pace Δmacro = 0.002131, Brier skill = -0.000026; V1_no_clock Δmacro = 0.000843.
- Isolation: locked = 0, repo_other = 0, network = 0; budget wall 217.43 min / CPU 12.558 core-h.
- Full details: `REPORT.md`; evidence: `evidence/*.json`.

