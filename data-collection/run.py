"""One checkpointed local entry for the MT4 collection lane.

Never starts Wind or MT4 and never trades. MT4 EA must be mounted by the user;
an absent source is a waiting state, not a successful live-data collection.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from inventory import run as update_inventory

MT4_ROOT_NAME = Path("data-collection-route") / "mt4-live-bars"


def invoke(command, project):
    process = subprocess.run(command, cwd=project, capture_output=True, text=True, encoding="utf-8")
    return {"exit_code": process.returncode, "stdout_tail": process.stdout[-800:],
            "stderr_tail": process.stderr[-3000:]}


def run(project: Path, *, mt4_ea=True, mt4_hst_refresh=False, mt4_source: Path | None = None,
        mt4_watch=False, mt4_poll_seconds=30):
    project = project.resolve()
    if mt4_hst_refresh:
        raise ValueError("Project HST snapshots are retired: use the unified MT4 SQLite database and the EA collector")
    results = {"schema": "market_data_collection_run/v1", "started_at_utc": datetime.now(timezone.utc).isoformat(),
               "lanes": {}}
    if mt4_ea:
        source = mt4_source or Path(os.environ["APPDATA"]) / "MetaQuotes" / "Terminal" / "Common" / "Files" / "ProjectAI_MT4" / "closed_bars.csv"
        command = [sys.executable, str(project / MT4_ROOT_NAME / "collector.py"),
                   "--source", str(source),
                   "--output-root", str(project / "market-data" / "curated" / "mt4" / "live-bars"),
                   "--raw-root", str(project / "market-data" / "raw" / "mt4" / "live-bars")]
        if mt4_watch:
            command.extend(["--watch", "--poll-seconds", str(mt4_poll_seconds)])
        results["lanes"]["mt4_ea"] = invoke(command, project)
        results["lanes"]["mt4_ea"]["command"] = " ".join(command)
        results["lanes"]["mt4_ea"]["source_present"] = source.is_file()
        results["lanes"]["mt4_ea"]["state"] = "scanned" if source.is_file() and results["lanes"]["mt4_ea"]["exit_code"] == 0 else (
            "waiting_for_ea_output" if not source.is_file() else "error")
    results["inventory"] = update_inventory(project)
    results["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    results["status"] = "needs_attention" if any(x["exit_code"] != 0 for x in results["lanes"].values()) else (
        "waiting_for_mt4_ea" if results["lanes"].get("mt4_ea", {}).get("state") == "waiting_for_ea_output" else "completed_or_review_required")
    run_path = project / "market-data" / "catalog" / "collection-runs" / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    run_path.parent.mkdir(parents=True, exist_ok=True)
    with run_path.open("x", encoding="utf-8") as file:
        json.dump(results, file, ensure_ascii=False, indent=2)
    results["run_record"] = str(run_path)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--no-mt4-ea", action="store_true")
    parser.add_argument("--mt4-hst-refresh", action="store_true")
    parser.add_argument("--mt4-source", type=Path)
    parser.add_argument("--mt4-watch", action="store_true", help="持续扫描EA输出文件")
    parser.add_argument("--mt4-poll-seconds", type=float, default=30)
    args = parser.parse_args()
    print(json.dumps(run(args.project, mt4_ea=not args.no_mt4_ea, mt4_hst_refresh=args.mt4_hst_refresh,
                         mt4_source=args.mt4_source, mt4_watch=args.mt4_watch,
                         mt4_poll_seconds=args.mt4_poll_seconds), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
