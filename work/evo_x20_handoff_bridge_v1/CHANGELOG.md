# Changelog — `work/evo_x20_handoff_bridge_v1/`

## v1.0.0 (2026-12-18T15:30:24Z) — Upfront Pre-Registration & Hardening
- Copied hardened `src/core_v2/` from `work/evo_pkg07_ev30_capabilities_v1/src/core_v2/` and added `work/evo_pkg07_` to `SEALED_SANDBOX_PREFIXES`.
- Absorbed all CP-2 / CP-3 / 4A / 4B advisories upfront (`ADV-CP2-GEM-01/02`, `ADV-RT-U20-02/03`, `ADV-RT-PKG03-02/03`, `ADV-RT-EV16-01..03`, `ADV-RT-PKG05-01`, `ADV-RT-EV30-01/02`).
- Locked Dual-Track X20 separation: Track A (`PURE_U_DISCOVERY_TO_X20 = NONE_QUALIFIED_KNOWLEDGE_ONLY`, `0` forced G3 on failed U models) vs Track B (frozen zero-param `A2_SB1_MainTF` 60m `EV03` baseline control substrate).
