"""Deterministic Markdown report generator, manifest builder, and JSON-number integrity verifier for `core_v2`.

Changes vs `core_v1`:
- `CORE_VERSION = "core_v2.0.0"`
- `build_core_manifest` enforces mandatory `data_cutoff < 1704067200` (rejects `None` & `>= 2024`).
- ZERO references to `research-ui/data_adapter.py` (never opened, hashed, or imported).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .guard import D_ALLOWED_10, D_CUTOFF_SHANGHAI_EXCLUSIVE, guard_cutoff_shanghai

CORE_VERSION = "core_v2.0.0"
CORE_DIR = os.path.dirname(os.path.abspath(__file__))


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def build_core_manifest(
    data_cutoff: Any,
    *,
    input_manifest_sha256: str = "",
) -> Dict[str, Any]:
    """Build reproducibility manifest with `core_version`, sha256 of every `.py` file in `core_v2/`,
    strictly validated `< 1704067200` `data_cutoff`, and optional `input_manifest_sha256`.
    """
    cutoff_ts, cutoff_iso = guard_cutoff_shanghai(data_cutoff, context="build_core_manifest")
    core_hashes: Dict[str, str] = {}
    for fname in sorted(os.listdir(CORE_DIR)):
        if fname.endswith(".py"):
            core_hashes[fname] = _sha256_file(os.path.join(CORE_DIR, fname))
    return {
        "core_version": CORE_VERSION,
        "core_files_sha256": core_hashes,
        "input_manifest_sha256": str(input_manifest_sha256),
        "data_cutoff_ts": cutoff_ts,
        "data_cutoff_iso": cutoff_iso,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_EXCLUSIVE,
        "allowed_symbols": list(D_ALLOWED_10),
        "zero_legacy_imports": True,
        "zero_network_locked": True,
    }


def collect_json_number_tokens(obj: Any, out: Optional[Set[str]] = None) -> Set[str]:
    """Recursively collect canonical string representations of all numbers stored in `obj`."""
    if out is None:
        out = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, int):
        out.add(str(obj))
        out.add(f"{obj:+d}")
        return out
    if isinstance(obj, float):
        out.add(str(obj))
        for dec in range(0, 8):
            fmt = f"{obj:.{dec}f}"
            out.add(fmt)
            out.add(f"{obj:+.{dec}f}")
            if "." in fmt:
                stripped = fmt.rstrip("0").rstrip(".")
                out.add(stripped)
        return out
    if isinstance(obj, dict):
        for v in obj.values():
            collect_json_number_tokens(v, out)
        return out
    if isinstance(obj, (list, tuple)):
        for item in obj:
            collect_json_number_tokens(item, out)
        return out
    return out


def verify_report_numbers_in_json(
    markdown_text: str,
    result_json: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """Verify every numeric value in `markdown_text` (including inside inline backticks) exists in `result_json`."""
    allowed = collect_json_number_tokens(result_json)
    cleaned = markdown_text
    # 1. Exempt ISO dates and timestamps
    cleaned = re.sub(
        r"\b\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?)?\b",
        " ",
        cleaned,
    )
    # 2. Exempt hex hashes (64-char sha256 or 7..64-char hex with at least one a-f)
    cleaned = re.sub(
        r"\b(?:[0-9a-fA-F]{64}|(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{7,64})\b",
        " ",
        cleaned,
    )
    # 3. Exempt Markdown section headings, compound uppercase IDs, and version/timeframe tokens (do NOT strip backticks!)
    cleaned = re.sub(r"(?m)^#{1,6}\s+\d{1,2}(?:\.\d{1,2})*\.?(?=\s)", " ", cleaned)
    cleaned = re.sub(r"\b[A-Z][A-Z0-9_]*(?:-[A-Za-z0-9_.]+)+\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:core_)?v\d+(?:\.\d+)*\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:Run|Test|test|H|S|F|D|EV|CP|ADV|INC|SENT|TAMP|G|RC)[-_ ]?\d+(?:\.\d+)*\b", " ", cleaned)
    cleaned = re.sub(r"(?:Net-)?\b\d+(?:m|h|d|w|t|tick)\b", " ", cleaned)
    cleaned = re.sub(r"(?<![0-9.])[A-Za-z_][A-Za-z0-9_.-]*", " ", cleaned)

    pattern = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?)(?![0-9.])")
    missing: List[str] = []
    for m in pattern.finditer(cleaned):
        tok = m.group(1)
        plain = tok.lstrip("+")
        if tok not in allowed and plain not in allowed:
            missing.append(tok)
    return len(missing) == 0, missing


def render_markdown_report(
    result_json: Dict[str, Any],
    *,
    sections: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Render standardized Markdown report strictly from `result_json`."""
    manifest = result_json.get("manifest") or {}
    title = str(result_json.get("title") or "core_v2 Strategy Evaluation Report")
    lines: List[str] = [
        f"# {title}",
        "",
        "## Manifest",
        f"- Core Version: `{manifest.get('core_version', CORE_VERSION)}`",
        f"- Data Cutoff: `{manifest.get('data_cutoff_iso', '')}` (ts: `{manifest.get('data_cutoff_ts')}`)",
        f"- Input Manifest SHA256: `{manifest.get('input_manifest_sha256', '')}`",
        "",
    ]

    account = result_json.get("account_summary")
    if isinstance(account, dict) and account:
        lines.extend([
            "## Account Summary (Net of Cost & Daily MtM)",
            "",
            "| Scheme | N | Net2t SumR | Net2t AvgR | Cluster SE | MtM DD | MtM Sharpe | Equal-DD Net2t |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for sch_name, m in account.items():
            lines.append(
                f"| `{sch_name}` | {m['n']} | {m['net2t_sum_r']:+.2f} | {m['net2t_avg_r']:+.3f} | "
                f"{m['cluster_se_net2']:.3f} | {m['mtm_dd_net2']:.2f} | {m['mtm_sharpe']:.2f} | "
                f"{m['equal_dd_net2t']:+.2f} |"
            )
        lines.append("")

    by_pair = result_json.get("by_pair")
    if isinstance(by_pair, dict) and by_pair:
        lines.extend([
            "## Per-Timeframe Pair Breakdown (Gross / Net-1t / Net-2t / Flip / Random Baseline)",
            "",
            "| Pair | N | Gross SumR | Gross AvgR | Net-1t SumR | Net-1t AvgR | Net-2t SumR | Net-2t AvgR | Flip SumR | Flip AvgR | Rand P50 SumR | Rand P50 AvgR | Rand z_avgR |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for pk, pm in by_pair.items():
            strat = pm.get("strategy") or pm
            flip = pm.get("flip") or {}
            rand = pm.get("random") or {}
            lines.append(
                f"| `{pk}` | {strat['n']} | {strat['sumR']:+.2f} | {strat['avgR']:+.3f} | "
                f"{strat.get('net_1tick_sumR', 0.0):+.2f} | {strat.get('net_1tick_avgR', 0.0):+.3f} | "
                f"{strat.get('net_2tick_sumR', 0.0):+.2f} | {strat.get('net_2tick_avgR', 0.0):+.3f} | "
                f"{flip.get('sumR', 0.0):+.2f} | {flip.get('avgR', 0.0):+.3f} | "
                f"{rand.get('p50_sumR', 0.0):+.2f} | {rand.get('p50_avgR', 0.0):+.3f} | "
                f"{rand.get('z_avgR', 0.0):+.3f} |"
            )
        lines.append("")

    sec_list = sections if sections is not None else result_json.get("sections")
    if isinstance(sec_list, list):
        for sec in sec_list:
            heading = sec.get("heading")
            if heading:
                lines.append(f"## {heading}")
                lines.append("")
            tbl = sec.get("table")
            if isinstance(tbl, dict) and tbl.get("columns") and tbl.get("rows") is not None:
                cols = tbl["columns"]
                headers = [c[1] for c in cols]
                keys = [c[0] for c in cols]
                lines.append("| " + " | ".join(headers) + " |")
                lines.append("| " + " | ".join([":---"] + ["---:"] * (len(cols) - 1)) + " |")
                for r in tbl["rows"]:
                    cells = []
                    for idx_c, k in enumerate(keys):
                        val = r.get(k, "")
                        if idx_c == 0 and isinstance(val, str):
                            cells.append(f"`{val}`")
                        else:
                            cells.append(str(val))
                    lines.append("| " + " | ".join(cells) + " |")
                lines.append("")
            bullets = sec.get("bullets")
            if isinstance(bullets, list) and bullets:
                for b in bullets:
                    lines.append(f"- {b}")
                lines.append("")

    return "\n".join(lines) + "\n"


def write_json_and_report(
    result_json: Optional[Dict[str, Any]] = None,
    json_path: Optional[str] = None,
    report_path: Optional[str] = None,
    *,
    results_data: Optional[Dict[str, Any]] = None,
    title: Optional[str] = None,
    sections: Optional[List[Dict[str, Any]]] = None,
) -> str:
    payload = dict(result_json if result_json is not None else (results_data or {}))
    if title is not None:
        payload["title"] = title
    if json_path is None:
        raise ValueError("json_path is required")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    md = render_markdown_report(payload, sections=sections)
    ok, missing = verify_report_numbers_in_json(md, payload)
    if not ok:
        raise ValueError(f"Report contains numbers not found in result JSON: {missing}")
    if report_path is not None:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(md)
    return md
