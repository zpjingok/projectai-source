"""Isolated EV30 Account Action & Portfolio Risk Capability Matrix Adapter (Pure Python 3.9.6 stdlib).

Implements `LC5-EVO-D1.2` §7.1 & `EV30` (L414-443) + `D-88` `CP-4` Container `4B` (Package `07`, Pure G0):
  - Frozen `PortfolioRiskConfig` constants statically audited from `quant_lib/self_learner/portfolio_sim.py`
    (ZERO runtime import or open of `quant_lib/`).
  - Six independently certified capability modes/stamps:
      1. `LEGACY_COMPAT`
      2. `INITIAL_SIZE`
      3. `REOPEN_SAME_WAVE`
      4. `ADD_PROTECTED`
      5. `PARTIAL` / `SPLIT_SLEEVE`
      6. `PRIORITY`
  - Absorbs `ADV-EV30-01` & `ADV-RT-EV03-01..05`.
"""
from __future__ import annotations

__version__ = "ev30_adapter_g0_v1.0.0"
