# Append-only operational clarifications

- 2026-12-13 Astra: near-zero abs(reference)<1e-3 values report absolute fp16 errors only; no absolute rejection threshold may be invented. RESEARCH_DRAFT.md did not set any near-zero absolute threshold and its hash remains unchanged. For other valid values report relative p99/max and fraction above .0005; do not invent an acceptance rate threshold.
