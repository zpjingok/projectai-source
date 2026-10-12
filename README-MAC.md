# Mac source workspace

This working set is organized as a full local source workspace:

- `research-ui/` contains the current research workbench source, prompts, tests, and project instructions.
- `strategy-research-v2/` is reserved for the specifically authorized study files that are selected for this migration.
- `market-data/` is reserved for the separately selected Tianqin data package. Do not add MT4 market data.
- `data-collection/` and `data-collection-route/` contain reviewed source and tests. Collection outputs, credentials, virtual environments, run evidence, and compiled MT4 binaries are excluded.

## Start the research workbench on macOS

Use the project-local Python 3.12 runtime. From this directory, run:

```bash
./start-research-ui-mac.sh
```

You can also double-click `启动研究台.command` in Finder. This opens the formal workbench on `127.0.0.1:8780` using the project runtime and the `strategy-research-v2/` store.

For validation that writes study data, a different `RESEARCH_UI_STORAGE_ROOT` alone does not isolate the application: file paths are resolved relative to the workbench project root. Copy the workbench source and the full research store into a separate project directory, then launch `research-ui/server.py` from that copied project root with the copied store as `--storage-root` and a separate port. Do not use the formal project root for save/restart/reopen tests.

On first start, the script creates the project-local `.venv`, `.pip-cache`, and `.tmp` folders and installs the pinned workbench dependencies from `requirements.txt`. It uses the sibling `strategy-research-v2/` as the research store. The actual authorized study files must be present there before the workbench starts. Set `RESEARCH_UI_PORT` or `RESEARCH_UI_STORAGE_ROOT` to override the defaults for a local run.

The workbench reads registered market data from the sibling `market-data/` directory through `data-collection/inventory.py`. This directory is kept separate from study files.

## Tianqin and MT4 boundaries

The Tianqin collector source and its tests are included. Its `requirements.txt` is separate from the workbench environment because collecting online data requires the Tianqin SDK and the user's account credentials. The startup script does not install or launch the collector. The credential file `data-collection-route/tianqin/新建文本文档.txt` is intentionally excluded; supply credentials locally through the documented secure input method when separately authorized.

MT4 collection source and tests are retained for reference. Compiled `.ex4` binaries and all MT4 database, CSV, and run data are excluded; MT4 collection is not part of this Mac setup.

## Validation boundary

This workspace was deployed and exercised on macOS 27.0.1 arm64 with the project-local CPython 3.12 runtime. Acceptance evidence, including the isolated save/restart/reopen UI checks, API checks, and original-tree comparison, is recorded in `验收-Mac天勤迁移.md` and `runtime/logs/`.



## Current complete research checkpoint

The current Mac source checkpoint is `mac-research-sync-20261012-v1` on private source `main`. Its Release carries a full Tianqin research snapshot; restore instructions and exact file coverage are in `checkpoints/mac-research-sync-20261012-v1/README.md`. Keep `zpjingok/market-data` pinned to `migration-tianqin-20261012-v1`; this research sync does not publish market data. The complete manifest covers 527 Git files plus 333 Release files. Cold recovery must download all six ZIPs, run `migration/restore_assets.py`, then run `migration/verify_research_checkpoint.py`; do not combine older and newer ZIPs or apply this checkpoint as an incremental overlay.
