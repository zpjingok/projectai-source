# Batch 0 v3: P1/P2 repair only

Independent v2 review was CONDITIONAL PASS. Corrected the false conservative available_at claim using last member trading day next midnight. Preserved membership/OHLC and tensor content. Random opaque IDs and independent manifest shuffle replace source-sort IDs; per-file fingerprints removed from manifest. Sensitive mapping remains Mac-local outside candidate.

Current handoff: handoff/kaggle_batch0_finish_v3/README.md. Machine reconciliations: runs/kaggle_batch0_finish_v3/. B0 not refit, no training/backtest/upload/Git actions/2025+ market reads. Original results and independent review byte-preserved. Old row-masking entry marked deprecated with warning. Wait for independent review; upload still requires separate ZPJ approval.

## Independent review received

ZPJ supplied `runs/kaggle_batch0_finish_v3_independent_review/REPORT.md`: PASS, no blockers. Current handoff and NOW synchronized. Existing acceptance and all run results left unchanged. Status remains pending separate ZPJ upload approval; only upload_candidate/ may be selected if later approved, never the full run directory. No upload or Batch 1 training initiated.
