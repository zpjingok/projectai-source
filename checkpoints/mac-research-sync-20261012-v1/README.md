# Mac Tianqin research checkpoint

Checkpoint tag: `mac-research-sync-20261012-v1` in the private `zpjingok/projectai-source` repository. The market-data checkout remains pinned to the existing `migration-tianqin-20261012-v1` tag and Release in `zpjingok/market-data`; do not advance or rewrite that market tag as part of this checkpoint. Before following these steps, prepare Python 3.12 as described in `README-MAC.md`; choose a new, empty absolute `PROJECT_ROOT` path and stop if it already exists.

The source commit contains 527 research-tree files tracked by Git. The Release contains six ZIP assets covering the other 333 files. Together, the manifest covers all 860 files in `strategy-research-v2/`. `git_files` is the exact Git-tree complement of `files`; the stock `migration/restore_assets.py` validates and restores the ZIP-backed `files` only. Use `migration/verify_research_checkpoint.py` after restore to compare the complete Git-plus-Release tree.

## Cold restore

1. Set `PROJECT_ROOT` to a new, empty absolute directory and clone source at the checkpoint tag and market data at the pinned migration tag:

   ```bash
   : "${PROJECT_ROOT:?Set a new absolute project path}"
   case "$PROJECT_ROOT" in /*) ;; *) echo "PROJECT_ROOT must be absolute"; exit 2;; esac
   [ ! -e "$PROJECT_ROOT" ] || { echo "Choose a new empty path"; exit 2; }
   git clone --branch mac-research-sync-20261012-v1 https://github.com/zpjingok/projectai-source.git "$PROJECT_ROOT"
   git clone --branch migration-tianqin-20261012-v1 https://github.com/zpjingok/market-data.git "$PROJECT_ROOT/market-data"
   ```

2. Download the complete, pinned 11-ZIP market Release and restore it with the market repository manifest. Then download every ZIP from the source Release into a separate staging directory and restore the research payload from the checkpoint manifest:

   ```bash
   mkdir -p "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/market" "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/research"
   gh release download migration-tianqin-20261012-v1 --repo zpjingok/market-data --pattern '*.zip' --dir "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/market"
   python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT/market-data" --manifest "$PROJECT_ROOT/market-data/manifest.json" --assets "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/market" --kind market
   gh release download mac-research-sync-20261012-v1 --repo zpjingok/projectai-source --pattern '*.zip' --dir "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/research"
   python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/mac-research-sync-20261012-v1/research-assets.json" --assets "$PROJECT_ROOT/.migration-staging/mac-research-sync-20261012-v1/research" --kind research
   python3.12 "$PROJECT_ROOT/migration/verify_research_checkpoint.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/mac-research-sync-20261012-v1/research-assets.json"
   ```

The restore utility is intentionally single-manifest and refuses to overwrite differing files; this checkpoint is a complete snapshot, not an incremental overlay. If a later research checkpoint is needed, create a new complete source commit, manifest and Release. Never rewrite this tag or mix assets from different checkpoint Releases. Keep the downloaded ZIPs for repeatable verification. The market repo remains unchanged at its pinned migration tag.

## Current-state safeguards

The active STR-V2-0006 S-0008 is the verified user revision 2; test revision 3 and test sample S-0009 are retained in the local incident archive, not the research tree. S-0009 is reserved and will not be reused; `next_sample_number` is 10. The latest user-created completed run remains part of the checkpoint. Do not run a new scan as part of restore verification.
