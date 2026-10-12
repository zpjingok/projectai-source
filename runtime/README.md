# Runtime layout

This directory contains replaceable Python environments and runtime-only files for the ProjectAI workspace.

| Path | Purpose |
| --- | --- |
| `venvs/research/` | Research UI and data analysis environment. Rebuild from `requirements-research.txt`. |
| `venvs/collectors/` | Wind, MT4 and Tianqin collection environment. Rebuild from `requirements-collectors.txt`. It matches the former quote-monitor environment except for retired `gm`. |
| `state/tianqin-index-pipeline.lock` | Single-writer lock for the Tianqin index pipeline. |
| `state/tianqin-legacy/` | Isolated destination for the retired realtime-alert collector if explicitly run for a test. Do not start realtime collection or alerts. |
| `tests/` | Ephemeral test fixtures; ignored by Git. |
| `logs/` | Local diagnostic and test output logs. |

The environments are independently created virtual environments; do not copy or rename `site-packages`. Installed packages are reproducible from the pinned requirements files. Wind collection uses PowerShell and Excel COM, so WindPy is not an environment dependency.

## 2026-10-09 deployment status

Root completed the runtime cutover. The MT4 launcher (PID 28668) and child (PID 12268) use the new collector environment. Run `20261009T073648738476Z` reported `source_read_no_new_bars`, `last_error=null`; the default HST recovery scanned 18 files with 0 errors. This was a restart and state check, not a new market-data collection. A post-move SQLite `quick_check` passed and both table counts matched their pre-move counts (1,094,177 and 1,091,973).

The research UI is running from the research environment (launcher PID 28760, child PID 30156); root reported 54 catalog instruments and a browser check of the 415-bar daily view. These are point-in-time deployment checks, not a claim that every research or collection workflow has been fully accepted. The retired Tianqin realtime-alert route remains disabled.
