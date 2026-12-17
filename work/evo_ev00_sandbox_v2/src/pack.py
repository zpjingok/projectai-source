"""Zero-escape deterministic review packager for EV00 (01a_rev2, Python 3 stdlib only).

Operates strictly inside work/evo_ev00_sandbox_v2/. Never traverses outside its own sandbox root.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import zipfile

SANDBOX = Path(__file__).resolve().parents[1]
assert SANDBOX.name == "evo_ev00_sandbox_v2", f"Unexpected sandbox directory: {SANDBOX.name}"

FORBIDDEN_EXTS = {".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc"}
ZIP_FIXED_DT = (2026, 12, 17, 0, 0, 0)

ROLE_MAP = {
    "AUTHORIZATION.md": "governance/authorization",
    "PROTOCOL.json": "governance/protocol",
    "CHANGELOG.md": "governance/changelog",
    "INPUT_MANIFEST.json": "governance/input_manifest",
    "EXPOSURE.json": "governance/exposure_record",
    "FOLD_PROOF.json": "governance/fold_isolation_proof",
    "ATTEMPT_LEDGER.jsonl": "governance/attempt_ledger",
    "BUDGET.json": "governance/budget_accounting",
    "INCIDENT.md": "governance/incident_log",
    "NOT_APPLICABLE.md": "governance/not_applicable_and_reserved",
    "commands.txt": "replay/offline_commands",
    "runs/pilot01/pilot_timing.json": "budget/pilot_1pct_timing",
}


def _role_for(rel_posix: str) -> str:
    if rel_posix in ROLE_MAP:
        return ROLE_MAP[rel_posix]
    if rel_posix.startswith("src/"):
        return "source/stdlib_python"
    if rel_posix.startswith("evidence/"):
        return "evidence/deterministic_output"
    return "artifact/auxiliary"


def build_package(pack_subdir="pack01", zip_name="EV00_01A_REV2_REVIEW.zip"):
    pack_dir = SANDBOX / pack_subdir
    if pack_dir.exists():
        raise RuntimeError(f"Refusing to overwrite existing package directory: {pack_subdir}")
    pack_dir.mkdir(parents=False, exist_ok=False)

    top_files = [
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "CHANGELOG.md",
        "INPUT_MANIFEST.json",
        "EXPOSURE.json",
        "FOLD_PROOF.json",
        "ATTEMPT_LEDGER.jsonl",
        "BUDGET.json",
        "INCIDENT.md",
        "NOT_APPLICABLE.md",
        "commands.txt",
    ]
    for fn in top_files:
        src = SANDBOX / fn
        assert src.is_file() and not src.is_symlink(), f"Missing or symlink top file: {fn}"
        shutil.copyfile(src, pack_dir / fn)

    # Copy pilot timing, attempt records, and dual-replay proof
    for rfile in sorted((SANDBOX / "runs").rglob("*.json")):
        assert not rfile.is_symlink(), f"Symlink run record: {rfile.name}"
        rel = rfile.relative_to(SANDBOX)
        dst = pack_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(rfile, dst)

    # Copy clean source files
    for pf in sorted((SANDBOX / "src").rglob("*.py")):
        assert not pf.is_symlink(), f"Symlink source: {pf.name}"
        rel = pf.relative_to(SANDBOX)
        dst = pack_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pf, dst)

    # Copy canonical deterministic evidence files
    ev_src = SANDBOX / "evidence"
    assert ev_src.is_dir() and not ev_src.is_symlink(), "Missing canonical evidence/"
    (pack_dir / "evidence").mkdir(parents=True, exist_ok=False)
    for ef in sorted(ev_src.iterdir()):
        assert ef.is_file() and not ef.is_symlink(), f"Invalid evidence entry: {ef.name}"
        shutil.copyfile(ef, pack_dir / "evidence" / ef.name)

    # Dynamic host-path & hygiene scan (constructed dynamically to avoid literal self-match)
    bad_patterns = [
        ("/" + "Users" + "/").encode("utf-8"),
        ("/" + "home" + "/").encode("utf-8"),
        ("C:" + "\\").encode("utf-8"),
    ]
    env_user = os.environ.get("USER", "")
    if len(env_user) >= 3:
        bad_patterns.append(env_user.encode("utf-8"))

    entries = []
    for fpath in sorted(pack_dir.rglob("*")):
        assert not fpath.is_symlink(), f"Symlink detected in package: {fpath.name}"
        if fpath.is_dir():
            continue
        rel_posix = fpath.relative_to(pack_dir).as_posix()
        assert ".." not in rel_posix, f"Path traversal in {rel_posix}"
        assert fpath.suffix.lower() not in FORBIDDEN_EXTS, f"Forbidden extension in {rel_posix}"
        raw = fpath.read_bytes()
        for pat in bad_patterns:
            if pat in raw:
                raise RuntimeError(f"Host personal path token found in {rel_posix}")
        entries.append({
            "path": rel_posix,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "role": _role_for(rel_posix),
        })

    manifest = {
        "package_version": "LC5-EVO-D1.2-EV00-01A-REV2",
        "supersedes": "work/evo_ev00_sandbox_v1",
        "file_count_excluding_manifest": len(entries),
        "total_bytes_excluding_manifest": sum(e["bytes"] for e in entries),
        "zero_symlinks": True,
        "zero_host_paths": True,
        "zero_real_data_files": True,
        "files": entries,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (pack_dir / "ARTIFACT_MANIFEST.json").write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    zip_path = SANDBOX / zip_name
    all_pack_files = sorted(p for p in pack_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in all_pack_files:
            rel_posix = fpath.relative_to(pack_dir).as_posix()
            zi = zipfile.ZipInfo(rel_posix, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o100644 & 0xFFFF) << 16
            zf.writestr(zi, fpath.read_bytes())

    zip_bytes = zip_path.read_bytes()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    return {
        "pack_subdir": pack_subdir,
        "zip_name": zip_name,
        "zip_bytes": len(zip_bytes),
        "zip_sha256": zip_sha,
        "artifact_manifest_sha256": manifest_sha,
        "packaged_files_total": len(all_pack_files),
    }


if __name__ == "__main__":
    info = build_package()
    print(json.dumps(info, indent=2, sort_keys=True))
