"""Deterministic Markdown report generator and manifest builder for `core_v2.0.0`.

Pure Python 3.9.6 standard library ONLY. Zero reference to `research-ui/data_adapter.py`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .data import parse_data_cutoff

CORE_VERSION = "core_v2.0.0"
CORE_DIR = Path(__file__).resolve().parent


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def build_core_manifest(
    data_cutoff: Any,
    *,
    whitelist_manifest_sha256: str = "",
) -> Dict[str, Any]:
    """Build reproducibility manifest for `core_v2.0.0` (strictly requires `< 1704067200` cutoff)."""
    cutoff_ts, cutoff_iso = parse_data_cutoff(data_cutoff, enforce_d_cutoff=True)
    core_hashes: Dict[str, str] = {}
    for py_file in sorted(CORE_DIR.glob("*.py")):
        core_hashes[py_file.name] = _sha256_file(py_file)
    return {
        "core_version": CORE_VERSION,
        "core_files_sha256": core_hashes,
        "whitelist_manifest_sha256": whitelist_manifest_sha256,
        "data_cutoff_ts": cutoff_ts,
        "data_cutoff_iso": cutoff_iso,
        "legacy_data_adapter_used": False,
    }


def collect_json_number_tokens(obj: Any, out: Optional[Set[str]] = None) -> Set[str]:
    if out is None:
        out = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, int):
        out.add(str(obj))
        out.add("%+d" % obj)
        return out
    if isinstance(obj, float):
        out.add(str(obj))
        for dec in range(0, 7):
            fmt = ("%%.%df" % dec) % obj
            out.add(fmt)
            out.add(("%%+.%df" % dec) % obj)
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
    """Verify every numeric value in `markdown_text` (including inside inline backticks)
    exists in `result_json`.
    """
    allowed = collect_json_number_tokens(result_json)
    cleaned = markdown_text
    cleaned = re.sub(
        r"\b\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?)?\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"\b(?:[0-9a-fA-F]{64}|(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{7,64})\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\b(?:core_)?v\d+(?:\.\d+)*\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:Run|Test|test|H|S|F|D|EV|CP)[-_ ]?\d+\b", " ", cleaned)
    cleaned = re.sub(r"(?:Net-)?\b\d+(?:m|h|d|w|t|tick)\b", " ", cleaned)
    cleaned = re.sub(r"(?<![0-9.])[A-Za-z_][A-Za-z0-9_]*", " ", cleaned)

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
    manifest = result_json.get("manifest") or {}
    title = str(result_json.get("title") or "core_v2 Strategy Evaluation Report")
    lines: List[str] = [
        "# %s" % title,
        "",
        "## Manifest",
        "- Core Version: `%s`" % manifest.get("core_version", CORE_VERSION),
        "- Data Cutoff: `%s` (ts: `%s`)" % (manifest.get("data_cutoff_iso", ""), manifest.get("data_cutoff_ts")),
        "- Whitelist Manifest SHA256: `%s`" % manifest.get("whitelist_manifest_sha256", ""),
        "",
    ]

    account = result_json.get("account_summary")
    if isinstance(account, dict) and account:
        lines.extend(
            [
                "## Account Summary (Net of Cost & Daily MtM)",
                "",
                "| Scheme | N | Net2t SumR | Net2t AvgR | Cluster SE | MtM DD | MtM Sharpe | Equal-DD Net2t |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for sch_name, m in account.items():
            lines.append(
                "| `%s` | %d | %+.2f | %+.3f | %.3f | %.2f | %.2f | %+.2f |"
                % (
                    sch_name,
                    m["n"],
                    m["net2t_sum_r"],
                    m["net2t_avg_r"],
                    m["cluster_se_net2"],
                    m["mtm_dd_net2"],
                    m["mtm_sharpe"],
                    m["equal_dd_net2t"],
                )
            )
        lines.append("")

    by_pair = result_json.get("by_pair")
    if isinstance(by_pair, dict) and by_pair:
        lines.extend(
            [
                "## Per-Timeframe Pair Breakdown (Gross / Net-1t / Net-2t / Flip / Random Baseline)",
                "",
                "| Pair | N | Gross SumR | Gross AvgR | Net-1t SumR | Net-1t AvgR | Net-2t SumR | Net-2t AvgR | Flip SumR | Flip AvgR | Rand P50 SumR | Rand P50 AvgR | Rand z_avgR |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for pk, pm in by_pair.items():
            strat = pm.get("strategy") or pm
            flip = pm.get("flip") or {}
            rand = pm.get("random") or {}
            lines.append(
                "| `%s` | %d | %+.2f | %+.3f | %+.2f | %+.3f | %+.2f | %+.3f | %+.2f | %+.3f | %+.2f | %+.3f | %+.3f |"
                % (
                    pk,
                    strat["n"],
                    strat["sumR"],
                    strat["avgR"],
                    strat.get("net_1tick_sumR", 0.0),
                    strat.get("net_1tick_avgR", 0.0),
                    strat.get("net_2tick_sumR", 0.0),
                    strat.get("net_2tick_avgR", 0.0),
                    flip.get("sumR", 0.0),
                    flip.get("avgR", 0.0),
                    rand.get("p50_sumR", 0.0),
                    rand.get("p50_avgR", 0.0),
                    rand.get("z_avgR", 0.0),
                )
            )
        lines.append("")

    sec_list = sections if sections is not None else result_json.get("sections")
    if isinstance(sec_list, list):
        for sec in sec_list:
            heading = sec.get("heading")
            if heading:
                lines.append("## %s" % heading)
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
                            cells.append("`%s`" % val)
                        else:
                            cells.append(str(val))
                    lines.append("| " + " | ".join(cells) + " |")
                lines.append("")
            bullets = sec.get("bullets")
            if isinstance(bullets, list) and bullets:
                for b in bullets:
                    lines.append("- %s" % b)
                lines.append("")

    return "\n".join(lines)


def write_json_and_report(
    result_json: Dict[str, Any],
    json_path: Path,
    report_path: Optional[Path] = None,
    *,
    title: Optional[str] = None,
    sections: Optional[List[Dict[str, Any]]] = None,
) -> str:
    payload = dict(result_json)
    if title is not None:
        payload["title"] = title
    json_path = Path(json_path)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md = render_markdown_report(payload, sections=sections)
    ok, missing = verify_report_numbers_in_json(md, payload)
    if not ok:
        raise ValueError("Report contains numbers not found in result JSON: %r" % (missing,))
    if report_path is not None:
        Path(report_path).write_text(md, encoding="utf-8")
    return md
