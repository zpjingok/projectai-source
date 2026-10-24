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

The pre-upgrade checkpoint published on 2026-10-23 is [`pre-research-upgrade-20261023`](https://github.com/zpjingok/projectai-source/releases/tag/pre-research-upgrade-20261023). See [its recovery guide](checkpoints/pre-research-upgrade-20261023/README.md). It includes the current uncommitted source worktree, full research snapshot, and market-data snapshot in Release assets. Restore those assets into one new empty directory; the tag alone does not contain the uncommitted worktree. All 20,633 files were downloaded and cold-restored with per-file verification. It remains a fixed pre-upgrade snapshot.

## Historical 2026-10-14 checkpoint

The complete research checkpoint published on 2026-10-14 is [`mac-shared-research-20261014-v1`](https://github.com/zpjingok/projectai-source/releases/tag/mac-shared-research-20261014-v1) on private source `main`. Its restore guide and exact file coverage are in `checkpoints/mac-shared-research-20261014-v1/README.md`. The full frozen research tree has 556 files: 329 Git files plus 227 files in one Release asset, `research-data-01.zip`. The graph audit covers 85 references and 69 objects. The research snapshot includes the frozen bars used by its saved materials; this release does not publish the separate market-data repository or its live 2026-10-13 update. For cold recovery, clone the tag, download the Release ZIP, run `migration/restore_assets.py`, then run `migration/verify_research_checkpoint.py` and `migration/verify_shared_checkpoint.py`. Do not combine this snapshot with files from an older checkpoint or restore over an existing research tree.
