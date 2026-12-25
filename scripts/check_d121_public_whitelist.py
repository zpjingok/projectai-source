"""Check staged content only. Run from the repository root with Python 3.9+."""
import io
import os
from pathlib import PurePosixPath
import re
import stat
import subprocess
import sys
import zipfile

CARD = re.compile(r"work/evo_(?:cal_rev1|v43_rev1|w20|h20|w23|ev10r)_[^/]+/")
PRIVATE = {"private_local", "tmp", "_verify_tamper_tmp"}
PUBLIC = {
    "contract/D1_2_1_CLOSE.md", "contract/D1_2_1_ANTIGRAVITY.md",
    "SCOPE.json", "verify.py", "commands.txt", "REPORT.md",
    "evidence/summary.json", "evidence/audit.json", "evidence/checks.json",
    "ARTIFACT_MANIFEST.json",
}
EXTERNAL = {"REDTEAM_PRIOR_SEAL.json", "INDEPENDENT_REVIEW_LOCAL.md", "DELIVERY.json"}
LOCAL = {
    "ATTEMPT_LEDGER.jsonl", "AUTHORIZATION.md", "PROTOCOL.json", "INPUT_MANIFEST.json",
    "BUDGET.json", "EXPOSURE.json", "FOLD_PROOF.json", "INCIDENT.md",
}
HOST = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""", re.I
)


def git(*args):
    return subprocess.check_output(["git", *args])


def check_path(name, card=False, member=False):
    path = PurePosixPath(name)
    if PRIVATE.intersection(name.lower().split("/")):
        raise ValueError("private directory")
    if name.lower().endswith((".parquet", ".npz", ".pkl")):
        raise ValueError("private data format")
    if card:
        if path.name in LOCAL or (path.name.startswith("PROTECTED_") and path.suffix == ".json"):
            raise ValueError("local record")
        if name in PUBLIC or name.startswith(("src/", "tests/")):
            return
        if not member and (name in EXTERNAL or re.fullmatch(r"[^/]+_REVIEW\.zip", name)):
            return
        raise ValueError("outside D1.2.1 public list")


def scan(data):
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if HOST.search(text):
        raise ValueError("host path")
    if SECRET.search(text):
        raise ValueError("possible credential")


def check_zip(data, card):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        seen = set()
        for entry in archive.infolist():
            name = entry.filename
            if (name in seen or name.startswith("/") or "\\" in name or
                    ".." in name.split("/") or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("unsafe ZIP entry")
            seen.add(name)
            check_path(name, card, member=True)
            scan(archive.read(entry))


def main():
    # Deletions publish no new bytes. Treat rename destinations as additions.
    names = git("diff", "--cached", "--name-only", "--no-renames",
                "--diff-filter=d", "-z", "--").split(b"\0")
    blocked = False
    for raw in filter(None, names):
        name = os.fsdecode(raw)
        try:
            match = CARD.match(name)
            check_path(name)
            if match:
                check_path(name[match.end():], card=True)
            if name.startswith("work/evo_"):
                data = git("cat-file", "blob", ":" + name)
                if name.lower().endswith(".zip"):
                    check_zip(data, bool(match))
                else:
                    scan(data)
        except (ValueError, OSError, RuntimeError, zipfile.BadZipFile,
                subprocess.CalledProcessError) as exc:
            print(f"BLOCK {name!r} ({exc})", file=sys.stderr)
            blocked = True
    return int(blocked)


if __name__ == "__main__":
    sys.exit(main())
