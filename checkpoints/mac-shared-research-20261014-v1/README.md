# Shared research checkpoint: 2026-10-14

This is a complete, immutable snapshot of the formal research tree and the source needed to restore the current research UI, including the approved AES feature bundle and the two user-provided drawings referenced by the requirements. The complete-tree manifest is `research-assets.json`; the frozen source copy used to prepare and verify that manifest is in the local, ignored `research/` directory. Follow `research-assets.json` as the sole file-membership authority for cold restore. `research-manifest.json` documents the local frozen copy, and `frozen-graph-manifest.json` provides a separate reference-to-object integrity audit.

## Scope

The Git checkout together with all Release assets contains the frozen research tree captured on 2026-10-14: 556 files (166,817,534 bytes before Release packaging), including every sample, revision, scan, feedback record, reference, and gzip object present in that snapshot. The manifest partitions it into 329 Git files and 227 Release files in `research-data-01.zip` (29,780,339 bytes); the paths are disjoint and their union is exactly the frozen tree. The transient Store lock and macOS `.DS_Store` folder metadata are excluded. The formal data was copied under the Store lock; the later `handoff.md` update was captured under the same lock at 2026-10-14 11:38:59 Asia/Shanghai, after the data copy. A graph check found 85 references, 69 referenced objects, no orphan objects, and 62 dataset identities. The full ref-to-object audit is in `frozen-graph-manifest.json`; each reference row records the reference file hash and size, object path and compressed hash and size, raw hash and size, and dataset identity. The validator checks every object, including the gzip CRC and trailer, decompressed length and SHA-256, JSON shape, and the dataset identity fields. These counts describe the frozen snapshot. They do not claim that the current live research tree or the independent market-data repository has those later values.

The source Release does not contain `runtime/migration/20261014-shared-frozen-production/BACKUP-v4`, the Python environments, credentials, `market-data/`, or other runtime backups. The private source tag pins the existing source. For optional catalog browsing or separate market-data access, use the already-published `migration-tianqin-20261012-v1` checkpoint in the separate market-data repository. That checkpoint does not include the live `2026-10-13` market-data update. The research snapshot itself contains the frozen bars needed by its saved research materials.

The two original hand-drawn images are stored under `shotcut/均线S形态手绘/` and are included in Git. They are user source material, not generated replacements.

## Cold restore

Use a new empty project path. Do not restore over a working research tree.

```sh
PROJECT_ROOT="/absolute/path/to/new/S_Research"
[ ! -e "$PROJECT_ROOT" ] || { echo "Choose a new empty path"; exit 2; }
git clone --branch mac-shared-research-20261014-v1 https://github.com/zpjingok/projectai-source.git "$PROJECT_ROOT"
mkdir -p "$PROJECT_ROOT/.migration-staging/mac-shared-research-20261014-v1/research"
gh release download mac-shared-research-20261014-v1 --repo zpjingok/projectai-source --pattern '*.zip' --dir "$PROJECT_ROOT/.migration-staging/mac-shared-research-20261014-v1/research"
python3.12 "$PROJECT_ROOT/migration/restore_assets.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/mac-shared-research-20261014-v1/research-assets.json" --assets "$PROJECT_ROOT/.migration-staging/mac-shared-research-20261014-v1/research" --kind research
python3.12 "$PROJECT_ROOT/migration/verify_research_checkpoint.py" --root "$PROJECT_ROOT" --manifest "$PROJECT_ROOT/checkpoints/mac-shared-research-20261014-v1/research-assets.json"
python3.12 "$PROJECT_ROOT/migration/verify_shared_checkpoint.py" --research-root "$PROJECT_ROOT/strategy-research-v2"
```

The Release manifest divides the exact frozen tree into disjoint Git and Release file sets. The restore command installs missing Release files only and rejects differing existing files. The exact-tree verifier must report the full manifest count, with no extra or missing research files. The graph verifier must report every reference and object as valid. To prepare the Python environment, follow the checkpoint's `README-MAC.md`; do not copy an environment from this machine.

The current `export-expanded` CLI accepts only approved directories under `runtime/tests/shared-storage-20261013`. It is not a portable restore command for an arbitrary clone path. Restore the published ZIP payload with `migration/restore_assets.py`; do not claim that the Release contains an expanded local backup.

Do not run scans, training, collectors, or AES queues as part of restore verification. Do not add the separate latest market-data update to this checkpoint. For future changes, create a new complete tag and Release; never replace this checkpoint's tag or assets.
