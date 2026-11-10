"""Deterministic Markdown report generator from `core_v1` result JSON and manifest builder.

Strictly obeys CORE_V1_SPEC.md:
- Every result JSON records `core_version`, sha256 of all files in `e08_backtest/core_v1/`,
  sha256 of `research-ui/data_adapter.py`, and `data_cutoff`.
- Every number rendered in the Markdown report comes directly from the result JSON fields
  (verified by `verify_report_numbers_in_json`, Test 17).
- Automatically outputs per-pair breakdown + same-environment random entry baseline + true flip
  baseline + 1-tick / 2-tick cost deduction rows.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .data import PROJECT_ROOT, RESEARCH_UI_DIR, parse_data_cutoff

CORE_VERSION = "core_v1.0.0"
CORE_DIR = Path(__file__).resolve().parent


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def build_core_manifest(data_cutoff: str | int | float | None = None) -> dict[str, Any]:
    """Build reproducibility manifest containing `core_version`, sha256 of every `.py` file in
    `e08_backtest/core_v1/`, sha256 of `research-ui/data_adapter.py`, and `data_cutoff`.
    """
    cutoff_ts, cutoff_iso = parse_data_cutoff(data_cutoff)
    core_hashes: dict[str, str] = {}
    for py_file in sorted(CORE_DIR.glob("*.py")):
        core_hashes[py_file.name] = _sha256_file(py_file)
    adapter_path = RESEARCH_UI_DIR / "data_adapter.py"
    adapter_sha = _sha256_file(adapter_path) if adapter_path.is_file() else ""
    return {
        "core_version": CORE_VERSION,
        "core_files_sha256": core_hashes,
        "data_adapter_sha256": adapter_sha,
        "data_cutoff_ts": cutoff_ts,
        "data_cutoff_iso": cutoff_iso or "UNPINNED_LATEST",
    }


def collect_json_number_tokens(obj: Any, out: set[str] | None = None) -> set[str]:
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
        for dec in range(0, 7):
            fmt = f"{obj:.{dec}f}"
            out.add(fmt)
            out.add(f"{obj:+.{dec}f}")
            # Also stripped trailing zeros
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
    result_json: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Verify that every numeric value rendered in `markdown_text` (including numbers inside
    inline backticks, while exempting only hex hashes, ISO dates/times, and explicit identifiers)
    exists in `result_json`.
    """
    allowed = collect_json_number_tokens(result_json)
    cleaned = markdown_text
    # 1. Exempt ISO dates and timestamps: YYYY-MM-DD[THH:MM[:SS][.sss][Z|+HH:MM]]
    cleaned = re.sub(
        r"\b\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?)?\b",
        " ",
        cleaned,
    )
    # 2. Exempt hex hashes (64-char sha256 or 7..64-char hex strings containing at least one a-f letter)
    cleaned = re.sub(
        r"\b(?:[0-9a-fA-F]{64}|(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{7,64})\b",
        " ",
        cleaned,
    )
    # 3. Exempt explicit identifiers (do NOT strip backticks `...` so numbers in backticks are verified):
    # - version strings like core_v1.0.0, core_v1, v1.0.0
    cleaned = re.sub(r"\b(?:core_)?v\d+(?:\.\d+)*\b", " ", cleaned)
    # - explicit Run / Test / Hypothesis / Sample / Rule IDs (e.g. Run 48, Run 58, Test 17, H-08, S-0011, D-17, F-15)
    cleaned = re.sub(r"\b(?:Run|Test|test|H|S|F|D)[-_ ]?\d+\b", " ", cleaned)
    # - timeframe / tick labels like 240m, 120m, 60m, 30m, 15m, 10m, 5m, 1d, 2d, 20d, Net-1t, Net-2t, 1t, 2t
    cleaned = re.sub(r"(?:Net-)?\b\d+(?:m|h|d|w|t|tick)\b", " ", cleaned)
    # - identifier tokens starting with a letter or underscore (e.g. S3_K1_Stop14t_NoCRAll, sha256, L0_Base, Min3_5MA)
    cleaned = re.sub(r"(?<![0-9.])[A-Za-z_][A-Za-z0-9_]*", " ", cleaned)

    # Match standalone numeric tokens (including numbers inside backticks or with trailing R/% unit)
    pattern = re.compile(r"(?<![A-Za-z0-9_.])([+-]?\d+(?:\.\d+)?)(?![0-9.])")
    missing: list[str] = []
    for m in pattern.finditer(cleaned):
        tok = m.group(1)
        plain = tok.lstrip("+")
        if tok not in allowed and plain not in allowed:
            missing.append(tok)
    return len(missing) == 0, missing


def render_markdown_report(
    result_json: dict[str, Any],
    *,
    sections: list[dict[str, Any]] | None = None,
) -> str:
    """Render a standardized Markdown backtest report strictly from `result_json`.

    Every single number in the output comes from `result_json`.
    """
    manifest = result_json.get("manifest") or {}
    title = str(result_json.get("title") or "core_v1 Strategy Evaluation Report")
    lines: list[str] = [
        f"# {title}",
        "",
        "## Manifest",
        f"- Core Version: `{manifest.get('core_version', CORE_VERSION)}`",
        f"- Data Cutoff: `{manifest.get('data_cutoff_iso', 'UNPINNED_LATEST')}` (ts: `{manifest.get('data_cutoff_ts')}`)",
        f"- Data Adapter SHA256: `{manifest.get('data_adapter_sha256', '')}`",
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

    parity = result_json.get("parity_summary")
    if isinstance(parity, dict) and parity and all(isinstance(v, dict) and "core_n" in v for v in parity.values()):
        lines.extend([
            "## Run 48 Parity Summary",
            "",
            "| Layer | Core_v1 Count | Run 48 Count | Exact Trade Matches | Mismatches |",
            "| :--- | ---: | ---: | ---: | ---: |",
        ])
        for layer_name, row in parity.items():
            lines.append(
                f"| `{layer_name}` | {row['core_n']} | {row['run48_n']} | "
                f"{row['exact_matches']} | {row['mismatches']} |"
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

    return "\n".join(lines)


def write_json_and_report(
    result_json: dict[str, Any] | None = None,
    json_path: Path | None = None,
    report_path: Path | None = None,
    *,
    results_data: dict[str, Any] | None = None,
    title: str | None = None,
    sections: list[dict[str, Any]] | None = None,
) -> str:
    """Save `result_json` to `json_path` and optionally write the rendered Markdown report to `report_path`."""
    payload = dict(result_json if result_json is not None else (results_data or {}))
    if title is not None:
        payload["title"] = title
    if json_path is None:
        raise ValueError("json_path is required")
    json_path = Path(json_path)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md = render_markdown_report(payload, sections=sections)
    ok, missing = verify_report_numbers_in_json(md, payload)
    if not ok:
        raise ValueError(f"Report contains numbers not found in result JSON: {missing}")
    if report_path is not None:
        Path(report_path).write_text(md, encoding="utf-8")
    return md
