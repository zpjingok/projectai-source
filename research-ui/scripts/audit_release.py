"""Audit the private portable release against its allowlist and source files."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from datetime import datetime, timezone


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RELEASE = PROJECT_ROOT / "releases" / "strategy-research-workbench"
DEFAULT_LOG_ROOT = PROJECT_ROOT / "runtime" / "logs"

WRAPPER_FILES = {
    ".gitattributes",
    ".gitignore",
    "README.md",
    "allowlist-manifest.csv",
    "requirements.txt",
    "start-macos-linux.command",
    "start-windows.cmd",
    "scripts/run_tests.py",
    "handoff/portable-release.md",
    "handoff/2026-10-08-release.md",
}
REQUIRED_VENDOR_FILES = {
    "research-ui/static/vendor/LICENSE.txt",
    "research-ui/static/vendor/NOTICE.txt",
    "research-ui/static/vendor/provenance.json",
    "research-ui/static/vendor/lightweight-charts.js",
    "research-ui/static/vendor/typings.d.ts",
}
FORBIDDEN_COMPONENTS = {
    "reviews",
    "market-data",
    "storage",
    "registered",
    "strategy-research",
    "strategy-research-v2",
    "history",
    "runtime",
    "releases",
    "outputs",
    ".venv",
    ".deps",
    ".cache",
}
FORBIDDEN_SUFFIXES = {
    ".db",
    ".sqlite",
    ".sqlite3",
    ".parquet",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".key",
    ".pem",
    ".p12",
}
CREDENTIAL_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{50,}"),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{35,}"),
    re.compile(r"AKIA[A-Z0-9]{16}"),
]


def git_lines(release: Path, *args: str) -> set[str]:
    # Keep Unicode paths readable on Windows instead of Git's octal-quoted
    # output, so exact allowlist comparisons work for localized filenames.
    output = subprocess.check_output(
        ["git", "-c", "core.quotepath=false", *args], cwd=release, text=True, encoding="utf-8"
    )
    return {line.replace("\\", "/") for line in output.splitlines() if line}


def safe_relative_path(value: str) -> str:
    path = PurePosixPath(value.replace("\\", "/"))
    if not value or path.as_posix() == "." or path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise ValueError(f"Manifest path is not a safe relative path: {value!r}")
    return path.as_posix()


def audit(release: Path) -> dict[str, object]:
    release = release.resolve()
    if not release.is_dir():
        raise FileNotFoundError(f"Release directory does not exist: {release}")

    manifest_path = release / "allowlist-manifest.csv"
    with manifest_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["source", "destination"]:
            raise ValueError(f"Unexpected allowlist header: {reader.fieldnames!r}")
        rows = list(reader)

    sources = [safe_relative_path(row["source"]) for row in rows]
    destinations = [safe_relative_path(row["destination"]) for row in rows]
    if len(set(sources)) != len(sources):
        raise AssertionError("Allowlist contains duplicate source paths")
    if len(set(destinations)) != len(destinations):
        raise AssertionError("Allowlist contains duplicate destination paths")
    expected = set(destinations) | WRAPPER_FILES

    tracked = git_lines(release, "ls-files")
    deleted = git_lines(release, "ls-files", "--deleted")
    untracked = git_lines(release, "ls-files", "--others", "--exclude-standard")
    present = (tracked - deleted) | untracked
    if present != expected:
        raise AssertionError({
            "unexpected_paths": sorted(present - expected),
            "missing_paths": sorted(expected - present),
        })
    if not REQUIRED_VENDOR_FILES.issubset(expected):
        raise AssertionError(f"Required chart vendor files are missing from allowlist: {sorted(REQUIRED_VENDOR_FILES - expected)}")

    excluded_paths: list[str] = []
    secret_files: list[str] = []
    missing_sources: list[str] = []
    changed_sources: list[str] = []
    for row, source, destination in zip(rows, sources, destinations):
        parts = PurePosixPath(destination).parts
        if FORBIDDEN_COMPONENTS.intersection(parts) or PurePosixPath(destination).suffix.lower() in FORBIDDEN_SUFFIXES:
            excluded_paths.append(destination)
        source_path = PROJECT_ROOT.joinpath(*PurePosixPath(source).parts)
        destination_path = release.joinpath(*PurePosixPath(destination).parts)
        if not source_path.is_file():
            missing_sources.append(source)
            continue
        if not destination_path.is_file() or source_path.read_bytes() != destination_path.read_bytes():
            changed_sources.append(destination)
    for path in sorted(present):
        parts = PurePosixPath(path).parts
        if FORBIDDEN_COMPONENTS.intersection(parts) or PurePosixPath(path).suffix.lower() in FORBIDDEN_SUFFIXES:
            excluded_paths.append(path)
        try:
            body = release.joinpath(*PurePosixPath(path).parts).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            secret_files.append(path)
            continue
        if any(pattern.search(body) for pattern in CREDENTIAL_PATTERNS):
            secret_files.append(path)

    findings = {
        "excluded_paths": sorted(set(excluded_paths)),
        "possible_credential_files": sorted(set(secret_files)),
        "missing_source_files": sorted(set(missing_sources)),
        "source_copy_mismatches": sorted(set(changed_sources)),
    }
    if any(findings.values()):
        raise AssertionError(findings)

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=release, text=True).strip()
    return {
        "release_root": str(release),
        "git_head": head,
        "manifest_source_files": len(rows),
        "present_files": len(present),
        "allowlist_exact": True,
        "source_copies_byte_equal": True,
        "required_vendor_files_present": True,
        "credential_pattern_findings": 0,
        "excluded_paths_present": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", nargs="?", type=Path, default=DEFAULT_RELEASE,
                        help=f"release repository (default: {DEFAULT_RELEASE})")
    parser.add_argument("--log", type=Path, default=None,
                        help="JSON audit log path (default: runtime/logs/release-audit-<UTC timestamp>.json)")
    args = parser.parse_args()
    try:
        result = audit(args.release)
    except (AssertionError, FileNotFoundError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Release audit failed: {exc}", file=sys.stderr)
        return 1

    log_path = args.log or (DEFAULT_LOG_ROOT / f"release-audit-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({**result, "audit_log": str(log_path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
