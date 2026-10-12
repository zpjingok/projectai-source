# Mac source workspace

This working set is organized as a full local source workspace:

- `research-ui/` contains the current research workbench source, prompts, tests, and project instructions.
- `strategy-research-v2/` is reserved for the specifically authorized study files that are selected for this migration.
- `market-data/` is reserved for the separately selected Tianqin data package. Do not add MT4 market data.
- `data-collection/` and `data-collection-route/` contain reviewed source and tests. Collection outputs, credentials, virtual environments, run evidence, and compiled MT4 binaries are excluded.

## Start the research workbench on macOS

Use Python 3.12. From this directory, run:

```bash
./start-research-ui.sh
```

On first start, the script creates the project-local `.venv`, `.pip-cache`, and `.tmp` folders and installs the pinned workbench dependencies from `requirements.txt`. It uses the sibling `strategy-research-v2/` as the research store. The actual authorized study files must be present there before the workbench starts. Set `RESEARCH_UI_PORT` or `RESEARCH_UI_STORAGE_ROOT` to override the defaults for a local run.

The workbench reads registered market data from the sibling `market-data/` directory through `data-collection/inventory.py`. This directory is kept separate from study files.

## Tianqin and MT4 boundaries

The Tianqin collector source and its tests are included. Its `requirements.txt` is separate from the workbench environment because collecting online data requires the Tianqin SDK and the user's account credentials. The startup script does not install or launch the collector. The credential file `data-collection-route/tianqin/新建文本文档.txt` is intentionally excluded; supply credentials locally through the documented secure input method when separately authorized.

MT4 collection source and tests are retained for reference. Compiled `.ex4` binaries and all MT4 database, CSV, and run data are excluded; MT4 collection is not part of this Mac setup.

## Validation boundary

This package is staged on Windows from the current project source. Windows Python tests can validate the copied service and offline Tianqin code. Bash syntax checks only establish that the launcher parses; they do not prove that it runs on a Mac. Complete a real macOS startup and data-path check on the target Mac before treating the setup as accepted.
