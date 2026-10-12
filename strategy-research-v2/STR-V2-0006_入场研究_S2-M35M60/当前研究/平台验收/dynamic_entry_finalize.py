"""One-shot finalizer for the STR-V2-0006 dynamic-entry iteration.

This module is inert when imported or run as a script. The root task must
explicitly call prepare() and then execute(prepared) after reviewing readiness.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(r"E:\BaiduSyncdisk\ProjectAI\123")
ROOT = PROJECT / "strategy-research-v2"
UI = PROJECT / "research-ui"
STRATEGY_REL = Path("strategy-research-v2/STR-V2-0006_入场研究_S2-M35M60")
STRATEGY = PROJECT / STRATEGY_REL
CURRENT = STRATEGY / "当前研究"
MACHINE = STRATEGY / "系统记录"
ACCEPTANCE = CURRENT / "平台验收"
SID = "STR-V2-0006"
RULE_ID = "str-v2-0006-s2-m35m60-ma10-return"
RULE_VERSION = "v3"

ANALYSIS = CURRENT / "dynamic_entry_iteration.json"
PUBLISH_RECEIPT = ACCEPTANCE / "dynamic_entry_publish_receipt.json"
ENGINE_VALIDATION = ACCEPTANCE / "dynamic_entry_engine_validation.json"
UI_VALIDATION = ACCEPTANCE / "dynamic_entry_ui_validation.json"
FINALIZATION = ACCEPTANCE / "dynamic_entry_finalization.json"
CURRENT_CANDIDATE = CURRENT / "候选规则.json"
OLD_V2_RULE = MACHINE / "rules" / RULE_ID / "v2.json"
DOCS = {
    "study_note": CURRENT / "研究说明.md",
    "validation_record": CURRENT / "验证记录.md",
    "requirements": ROOT / "需求文档.md",
    "acceptance": ROOT / "验收文档.md",
    "handoff": ROOT / "handoff.md",
}


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        Path(tmp_name).replace(path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def write_text_atomic(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        Path(tmp_name).replace(path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def publisher_module():
    path = ACCEPTANCE / "dynamic_entry_publish.py"
    spec = importlib.util.spec_from_file_location("dynamic_entry_publish_for_finalize", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the publisher verification helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def strategy_store():
    import sys
    if str(UI) not in sys.path:
        sys.path.insert(0, str(UI))
    from store import Store
    return Store(PROJECT, ROOT)


def validate_inputs():
    required = (ANALYSIS, PUBLISH_RECEIPT, ENGINE_VALIDATION, UI_VALIDATION,
                CURRENT_CANDIDATE, OLD_V2_RULE, *DOCS.values())
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("Finalization inputs are not all present: " + ", ".join(missing))
    if FINALIZATION.exists():
        raise RuntimeError("A finalization record already exists; refusing an implicit rerun")

    iteration = read_json(ANALYSIS)
    ready = iteration.get("finalization_ready") is True or iteration.get("status") in {
        "complete", "completed", "finalization_ready", "ready_for_finalization",
        "candidate_frozen_reviewed_anchor_and_attention_comparisons_complete",
    }
    if not ready:
        raise RuntimeError("Final analysis JSON has not declared finalization readiness")
    if iteration.get("scope", {}).get("strategy_id") != SID:
        raise RuntimeError("Final analysis belongs to a different strategy")
    frozen = iteration.get("frozen_comparison_candidate")
    rule = frozen.get("rule") if isinstance(frozen, dict) else None
    if not isinstance(rule, dict) or rule.get("rule_id") != RULE_ID or rule.get("version") != RULE_VERSION:
        raise RuntimeError("Final analysis does not freeze the expected same-rule v3 candidate")
    if rule.get("directions") != ["long", "short"] or frozen.get("engine_format_validated") is not True:
        raise RuntimeError("Frozen candidate must be format-validated and retain both directions")
    provenance = frozen.get("parameter_provenance")
    if not isinstance(provenance, dict) or not provenance:
        raise RuntimeError("Final analysis lacks candidate parameter provenance")
    findings = iteration.get("finalization_findings")
    if not isinstance(findings, dict) or not isinstance(findings.get("unknowns"), list):
        raise RuntimeError("Final analysis must provide an explicit unknowns list")
    if iteration.get("reviewed_anchor_comparison", {}).get("status") not in (
        "completed", "complete", "passed", "targeted_reviewed_anchor_comparison",
    ):
        raise RuntimeError("The final reviewed-anchor comparison has not completed")
    if not isinstance(iteration.get("reviewed_anchor_comparison", {}).get("anchors"), list):
        raise RuntimeError("Final analysis lacks the itemized reviewed-anchor comparison")
    human_scans = iteration.get("human_attention_window_scans") or iteration.get("partial_results", {}).get("human_attention_window_scans", {})
    if human_scans.get("no_independent_holdout") is not True:
        raise RuntimeError("Final analysis must explicitly record zero independent holdout")
    if not isinstance(iteration.get("baseline", {}).get("samples"), list):
        raise RuntimeError("Final analysis lacks its locked sample inventory")

    receipt = read_json(PUBLISH_RECEIPT)
    if receipt.get("status") != "completed" or receipt.get("run_count_limit") != 2:
        raise RuntimeError("Development publication receipt is not complete within the two-run limit")
    if receipt.get("candidate", {}).get("rule_id") != RULE_ID or receipt.get("candidate", {}).get("version") != RULE_VERSION:
        raise RuntimeError("Publish receipt does not identify the frozen v3 candidate")
    runs = receipt.get("runs")
    if not isinstance(runs, list) or len(runs) != 2 or any(run.get("status") not in ("completed", "partial") for run in runs):
        raise RuntimeError("Both authorized development scans must have terminal results")
    if receipt.get("human_feedback_submitted") is not False or receipt.get("review_cursor_modified") is not False:
        raise RuntimeError("Publish receipt indicates feedback or review-cursor mutation")
    if receipt.get("sample_or_snapshot_modified") is not False or receipt.get("old_v2_rule_unchanged") is not True:
        raise RuntimeError("Publish receipt does not protect source samples and the old v2 frozen rule")
    envelope = read_json(CURRENT_CANDIDATE)
    if envelope.get("strategy_id") != SID or envelope.get("rule") != rule:
        raise RuntimeError("Current candidate envelope differs from the final frozen v3 candidate")
    if sha_file(OLD_V2_RULE) != receipt.get("old_v2_frozen_rule", {}).get("sha256"):
        raise RuntimeError("The pre-existing v2 frozen rule differs from the publish receipt")

    engine = read_json(ENGINE_VALIDATION)
    if not str(engine.get("status", "")).startswith("passed"):
        raise RuntimeError("Engine validation has not passed")
    engine_checks = engine.get("checks", [])
    py_check = next((c for c in engine_checks if c.get("name") == "python_rule_matching_process_evolution"), None)
    front_check = next((c for c in engine_checks if c.get("name") == "frontend_pure_tests"), None)
    if not py_check or py_check.get("exit_code") != 0 or not py_check.get("tests_run"):
        raise RuntimeError("Combined rule-engine regression evidence is missing or failed")
    if not front_check or front_check.get("exit_code") != 0 or front_check.get("result") != "passed":
        raise RuntimeError("Frontend regression evidence is missing or failed")

    ui = read_json(UI_VALIDATION)
    if ui.get("finalization_ready") is not True and ui.get("status") not in ("passed", "completed", "accepted"):
        raise RuntimeError("Root UI validation has not declared finalization readiness")
    current_ui_rule = ui.get("current_candidate", {})
    if current_ui_rule.get("rule_id") != RULE_ID or current_ui_rule.get("version") != RULE_VERSION:
        raise RuntimeError("UI validation does not identify the frozen v3 rule")
    ui_checks = ui.get("checks")
    if not isinstance(ui_checks, dict) or not ui_checks:
        raise RuntimeError("UI validation is missing its itemized checks")
    required_ui_flags = (
        "stage_boxes_and_automatic_jump_visible",
        "history_rule_stays_frozen",
        "hidden_ma_stays_hidden",
        "review_cursor_restored",
        "protected_files_equal_to_pre_scan",
        "existing_feedback_files_equal_to_pre_scan",
    )
    missing_flags = [key for key in required_ui_flags if ui_checks.get(key) is not True]
    if missing_flags:
        raise RuntimeError("UI acceptance is missing passing checks: " + ", ".join(missing_flags))
    if ui.get("human_feedback_submitted") is not False:
        raise RuntimeError("UI validation must confirm that no human feedback was submitted")
    screenshots = ui.get("screenshot_paths")
    if not isinstance(screenshots, list) or not screenshots:
        raise RuntimeError("UI validation must retain a real acceptance screenshot")
    for entry in screenshots:
        raw_path = entry.get("path") if isinstance(entry, dict) else entry
        if not raw_path:
            raise RuntimeError("UI screenshot entry has no path")
        path = Path(raw_path)
        if not path.is_absolute():
            path = PROJECT / path
        if not path.is_file():
            raise RuntimeError(f"UI acceptance screenshot is missing: {path}")

    store = strategy_store()
    item = store._item(SID)
    if item.get("storage_layout") != "continuous/v1":
        raise RuntimeError("Target strategy is not in continuous storage layout")
    if item.get("storage_epoch") != iteration.get("baseline", {}).get("sample_index", {}).get("storage_epoch"):
        raise RuntimeError("Storage epoch changed since the final analysis baseline")
    return iteration, receipt, engine, ui, store


def feedback_and_sample_hashes(iteration: dict, publisher) -> dict:
    locked_samples = publisher.verify_locked_samples(iteration)
    baseline_feedback = publisher.verify_baseline_feedback(iteration)
    store = strategy_store()
    raw_samples = {}
    for sample in store.samples(SID):
        sample_id = sample.get("id")
        path = MACHINE / "samples" / f"{sample_id}.json"
        if not path.is_file():
            raise RuntimeError(f"Raw sample file is missing: {sample_id}")
        raw_samples[sample_id] = {
            "path": str(path),
            "revision": sample.get("revision"),
            "sha256": sha_file(path),
        }
    return {
        "locked_samples_and_snapshots": locked_samples,
        "raw_samples": raw_samples,
        "raw_feedback_files": publisher.protect_feedback_files(),
        "baseline_feedback_events": baseline_feedback,
    }


def target_state(iteration: dict, publisher, store) -> dict:
    state = feedback_and_sample_hashes(iteration, publisher)
    state["review_cursor"] = copy.deepcopy(store.review_progress(SID))
    state["old_v2_rule"] = {"path": str(OLD_V2_RULE), "sha256": sha_file(OLD_V2_RULE)}
    return state


def format_findings(items: list) -> str:
    lines = []
    for item in items:
        if isinstance(item, str):
            lines.append(f"- {item}")
        elif isinstance(item, dict):
            text = item.get("finding") or item.get("text")
            evidence = item.get("evidence")
            if not text or not evidence:
                raise RuntimeError("Each structured finding must include finding/text and evidence")
            lines.append(f"- {text}（依据：{evidence}）")
        else:
            raise RuntimeError("Finalization findings must be strings or evidence-bearing objects")
    return "\n".join(lines)


def describe_condition(condition: dict) -> str:
    feature = condition.get("feature")
    params = condition.get("params", {})
    op = {"gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "eq": "=", "neq": "≠"}.get(condition.get("op"), condition.get("op"))
    threshold = condition.get("threshold")
    if feature == "ma_slope":
        description = f"MA{params.get('period')} 的 {params.get('lookback')} 柱 SMA 斜率"
    elif feature == "ma_pair_slope_min":
        description = f"MA{params.get('period')}/MA{params.get('other_period')} 两条斜率先按方向归一再取较小值（lookback={params.get('lookback')}）"
    else:
        description = f"{feature} {json.dumps(params, ensure_ascii=False, sort_keys=True)}"
    return f"{description} {op} {threshold}"


def render_candidate(rule: dict, provenance: dict) -> str:
    lines = [
        f"规则 {rule.get('rule_id')} / {rule.get('version')}，方向：{', '.join(rule.get('directions', []))}；判定：完成柱收盘，去重：首次确认。",
        "过程条件：",
    ]
    for stage in rule.get("stages", []):
        conditions = "；".join(describe_condition(c) for c in stage.get("conditions", []))
        lines.append(f"- {stage.get('id')}（{stage.get('min_bars')}–{stage.get('max_bars')} 柱，最多失败 {stage.get('max_failures')} 次）：{conditions}")
    lines.append("参数来源：")
    explanations = {
        "108_bar_background_cap": "背景搜索/展示最多覆盖108柱；这是当前可计算上限，不排除更久趋势，便于核对已复核 IM M-000007 的约109柱同向背景。",
        "one_bar_pre_adjustment_and_resume": "前置调整和恢复各至少1柱，是引擎可执行的最短边界，不表示样本统计已证明1柱稳定。",
        "16_bar_joint_wait": "MA5/MA10共同等待最多16柱，沿用S-0005可表达的调整探索范围；更长调整暂不覆盖，不等同于判为无效。",
        "first_stage_minimum": "引擎要求至少1柱可计算背景；若慢均线历史不足，可能漏掉SSE等较早形态，这是覆盖限制。",
        "slow_line_speed": "只要求方向一致，不假设斜率速度恒定，也不按尾部年龄筛除背景。",
        "ma_pair_slope_min": "先按多空方向归一MA5和MA10的一柱SMA斜率，再取较小值；等待阶段≤0表示至少一条短线未顺向恢复。",
    }
    lines.extend(
        f"- `{key}`：{explanations.get(key, '参数来源见下方原始JSON值。')}（原始JSON值：{value}）"
        for key, value in provenance.items()
    )
    lines.append("ma_pair_slope_min 先对两条均线斜率按多空方向归一，再取较小值；等待条件 ≤0 表示至少一条短均线尚未恢复，最终确认条件再分别要求 MA5 与 MA10 均沿样本方向顺向。")
    return "\n".join(lines)


def render_input_axes(iteration: dict) -> str:
    summary = iteration.get("input_summary", {})
    cohorts = summary.get("cohorts", {})
    revisions = ", ".join(f"{sid}/r{revision}" for sid, revision in summary.get("sample_revisions", []))
    segments = ", ".join(f"MA{period}: {count}" for period, count in summary.get("attention_segment_counts_by_period", {}).items())
    cohort_text = "; ".join(f"{name}: {values.get('samples')}样本/{values.get('attention_segments')}段" for name, values in cohorts.items())
    return "\n".join([
        f"- 人工样本：{revisions or '未记录'}；方向分布：{json.dumps(summary.get('sample_directions', {}), ensure_ascii=False, sort_keys=True)}。",
        f"- 样本组：{cohort_text or '未记录'}；均线注意段：{segments or '未记录'}。",
        f"- 已评价机器命中投影：{summary.get('reviewed_count', '未记录')} 条；形态轴 {json.dumps(summary.get('pattern_fit_by_label', {}), ensure_ascii=False, sort_keys=True)}；走势轴 {json.dumps(summary.get('outcome_by_label', {}), ensure_ascii=False, sort_keys=True)}。",
        f"- 投影来源 run 分布：{json.dumps(summary.get('reviewed_runs', {}), ensure_ascii=False, sort_keys=True)}；形态×走势联合分布：{json.dumps(summary.get('pattern_fit_x_outcome', []), ensure_ascii=False, sort_keys=True)}。",
        "- 形态符合度与后续走势标签分轴呈现；pending不是负例，走势标签不作为形态正负例。",
        "- 独立留出验证：0。开发扫描、工程回归和 UI 检查都不是独立样本外检验或交易绩效证明。",
    ])


def render_v2_v3_cohort_table(iteration: dict) -> str:
    scans = iteration.get("human_attention_window_scans", {})
    samples = scans.get("samples", [])
    if len(samples) != 7:
        raise RuntimeError(f"Expected seven v2/v3 same-window sample comparisons, found {len(samples)}")
    expected_totals = {"S1-S3_original": (6, 8), "S4-S7_added": (7, 10)}
    totals = {cohort: [0, 0] for cohort in expected_totals}
    lines = [
        "这些是7个人工注意窗口内同窗扫描计数，不是独立留出、形态准确率或表现检验；窗口来自用户注意范围，机器命中仍待人工复核。",
        "",
        "| 样本 | 样本组 | 方向 | v2同窗命中 | v3同窗命中 | 变化 |",
        "|---|---|---|---:|---:|---:|",
    ]
    for sample in samples:
        cohort = sample.get("cohort")
        if cohort not in totals:
            raise RuntimeError(f"Unexpected comparison cohort in {sample.get('sample_id')}: {cohort}")
        v2 = sample.get("current_v2_hit_count_inside_attention_segments")
        v3 = sample.get("candidate_hit_count_inside_attention_segments")
        if not isinstance(v2, int) or not isinstance(v3, int):
            raise RuntimeError(f"Missing same-window v2/v3 counts for {sample.get('sample_id')}")
        totals[cohort][0] += v2
        totals[cohort][1] += v3
        lines.append(f"| {sample.get('sample_id')} | {cohort} | {sample.get('direction')} | {v2} | {v3} | {v3-v2:+d} |")
    for cohort, wanted in expected_totals.items():
        old, new = totals[cohort]
        if (old, new) != wanted:
            raise RuntimeError(f"Unexpected same-window total for {cohort}: {old}->{new}, expected {wanted[0]}->{wanted[1]}")
        lines.append(f"| **{cohort}合计** |  |  | **{old}** | **{new}** | **{new-old:+d}** |")
    lines.append("")
    lines.append("逐样本计数来自 `human_attention_window_scans.samples` 的 v2/v3 同窗结果；该扫描集没有独立留出样本。")
    return "\n".join(lines)


def render_anchor_comparison(iteration: dict) -> str:
    comparison = iteration["reviewed_anchor_comparison"]
    anchors = comparison["anchors"]
    counts = comparison.get("classification_counts", {})
    by_fit = comparison.get("comparison_counts_by_pattern_fit", {})
    lines = [
        f"共 {len(anchors)} 个逐项对账锚点：same_point={counts.get('same_point', 0)}，same_adjustment_delayed={counts.get('same_adjustment_delayed', 0)}，later_separate_candidate={counts.get('later_separate_candidate', 0)}。",
        f"形态 match 的对账分布：{json.dumps(by_fit.get('match', {}), ensure_ascii=False, sort_keys=True)}。这些是复现/时点关系计数，不是准确率或独立样本数。",
        "",
        "| 数据集/周期 | run/match | 原点索引 | 形态轴 | 走势轴 | 对账分类 | v3 候选索引 | 延迟柱数 |",
        "|---|---|---:|---|---|---|---:|---:|",
    ]
    for anchor in anchors:
        lines.append(
            f"| {anchor.get('dataset_id')} / {anchor.get('timeframe')} | "
            f"{anchor.get('run_id')}/{anchor.get('match_id')} | {anchor.get('index')} | "
            f"{anchor.get('pattern_fit')} | {anchor.get('outcome')} | {anchor.get('comparison')} | "
            f"{anchor.get('candidate_signal_index')} | {anchor.get('candidate_delay_bars')} |"
        )
    return "\n".join(lines)


def render_case_caveats(iteration: dict) -> str:
    anchors = iteration["reviewed_anchor_comparison"]["anchors"]
    lines = []
    mismatch = next((a for a in anchors if a.get("pattern_fit") == "mismatch" and a.get("comparison") == "same_adjustment_delayed"), None)
    if mismatch:
        peer = next((
            a for a in anchors
            if a is not mismatch
            and a.get("dataset_id") == mismatch.get("dataset_id")
            and a.get("run_id") == mismatch.get("run_id")
            and a.get("index") == mismatch.get("candidate_signal_index")
        ), None)
        line = (
            f"- 原形态轴 mismatch 锚点 {mismatch.get('match_id')}（index {mismatch.get('index')}）在 v3 被延后 "
            f"{mismatch.get('candidate_delay_bars')} 柱，到 index {mismatch.get('candidate_signal_index')} 才确认。"
        )
        if peer:
            line += f" 同一数据集/运行的同点记录 {peer.get('match_id')} 原形态轴为 {peer.get('pattern_fit')}、走势轴为 {peer.get('outcome')}。"
        line += " 这只说明没有在较早 mismatch 锚点确认，不能证明后续表现更好；不得把走势 failure 改写成形态负例，也不得把共享时点再计为独立样本。"
        lines.append(line)
    pending_success = next((
        a for a in anchors
        if a.get("pattern_fit") == "pending"
        and a.get("outcome") == "success"
        and a.get("comparison") == "same_adjustment_delayed"
    ), None)
    if pending_success:
        lines.append(
            f"- 原形态轴 pending、走势轴 success 的 {pending_success.get('match_id')}（index {pending_success.get('index')}）延后 "
            f"{pending_success.get('candidate_delay_bars')} 柱到 index {pending_success.get('candidate_signal_index')}；"
            "机器延迟不把旧走势 success 转成 v3 的形态确认标签。"
        )
    sse = next((
        a for a in anchors
        if a.get("timeframe") == "1d" and a.get("index") == 68
        and a.get("comparison") == "later_separate_candidate"
    ), None)
    if sse:
        lines.append(
            f"- SSE 日线 {sse.get('match_id')} 原点在 index 68，v3 index {sse.get('candidate_signal_index')} 明确标为 later_separate_candidate，"
            "不是同一调整段的 delayed recovery；它不能继承原锚点的 match/success 标签，也不能用作额外独立恢复样本。"
        )
    matches = [a for a in anchors if a.get("pattern_fit") == "match"]
    exact = [a for a in matches if a.get("comparison") == "same_point"]
    lines.append(
        f"- 原形态轴 match 共 {len(matches)} 条，其中同点 {len(exact)} 条；其余时点变化按 JSON 的分类逐条解释。"
        "不同分类的 later candidate 不作为原锚点恢复证据。"
    )
    return "\n".join(lines)


def render_scans(receipt: dict) -> str:
    lines = [
        "| 样本 | 方向 | 前一柱→目标柱 | 运行状态 | 命中数 | 错误数 |",
        "|---|---|---|---:|---:|---:|",
    ]
    for run in receipt.get("runs", []):
        lines.append(
            f"| {run.get('sample_id')} | {run.get('direction')} | "
            f"{run.get('from_bar', {}).get('source_time')} → {run.get('to_bar', {}).get('source_time')} | "
            f"{run.get('status')} | {run.get('match_count', 0)} | {len(run.get('errors') or [])} |"
        )
    lines.append("")
    for run in receipt.get("runs", []):
        lines.append(f"- {run.get('sample_id')} / {run.get('direction')}：运行 {run.get('run_id')}，状态 {run.get('status')}，{run.get('match_count', 0)} 个机器命中，错误 {len(run.get('errors') or [])} 项。")
        for match in run.get("matches", []):
            lines.append(f"  - {match.get('signal_source_time')}（signal_time={match.get('signal_time')}，match={match.get('match_id')}）；机器候选不继承锚点的人工形态判断或走势标签。")
    return "\n".join(lines)


def render_ui(ui: dict) -> str:
    lines = [f"UI复核时间：{ui.get('checked_at_utc', '见 UI 验收 JSON')}。真实截图："]
    for entry in ui.get("screenshot_paths", []):
        raw_path = entry.get("path") if isinstance(entry, dict) else entry
        label = entry.get("label", "UI验收截图") if isinstance(entry, dict) else "UI验收截图"
        path = Path(raw_path)
        if not path.is_absolute():
            path = PROJECT / path
        link = path.resolve().as_posix()
        lines.append(f"- [{label}]({link})")
    return "\n".join(lines)


def current_body(iteration: dict, receipt: dict, engine: dict, ui: dict) -> str:
    frozen = iteration["frozen_comparison_candidate"]
    rule = frozen["rule"]
    findings = iteration["finalization_findings"]
    py_check = next(c for c in engine["checks"] if c.get("name") == "python_rule_matching_process_evolution")
    improvements = findings.get("improvements") or ["最终分析未列出可宣称的已证实改善。"]
    regressions = findings.get("regressions") or ["最终分析未将单独的回归项另行汇总；逐例错位与代价见下方锚点表。"]
    return "\n".join([
        "本节由最终研究 JSON、开发扫描收据、引擎回归和 UI 验收结果逐项生成。规则只作为当前研究台扫描候选，不代表正式交易采用。",
        "",
        "### 候选规则逻辑与参数来源",
        render_candidate(rule, frozen["parameter_provenance"]),
        "",
        "### 本轮全部输入轴",
        render_input_axes(iteration),
        "",
        "### 七个样本的 v2/v3 同窗结果",
        render_v2_v3_cohort_table(iteration),
        "",
        "### 相较旧规则：改善、退步与未知",
        "**改善或新增能力**",
        format_findings(improvements),
        "",
        "**退步、被过滤的原锚点或代价**",
        format_findings(regressions),
        "",
        "**未知或证据不足**",
        format_findings(findings["unknowns"]),
        "",
        "**逐例锚点对账与边界（延迟不代表后续表现改善）**",
        render_anchor_comparison(iteration),
        "",
        render_case_caveats(iteration),
        "",
        "### 两次开发扫描结果",
        render_scans(receipt),
        "",
        f"过程引擎：{engine.get('engine_version')}；规则匹配/过程规则/Evolution 回归 {py_check.get('tests_run')} 项通过；前端纯测试通过。这些工程检查不是市场效果验证。",
        "",
        "### UI 实际验收",
        render_ui(ui),
        "",
        "### 限制与状态",
        f"独立留出 = 0。规则 {rule.get('rule_id')} {rule.get('version')} 是供人工形态复核的扫描候选；未获得正式交易采用确认。不宣称胜率、收益、泛化或实盘可交易性。两次开发扫描按逐份核验的冻结行情执行，未提交人工反馈。",
    ])


def absolute_markdown_link(label: str, path: Path) -> str:
    return f"[{label}](<{path.resolve().as_posix()}>)"


def validation_body(iteration: dict, receipt: dict, engine: dict, ui: dict) -> str:
    py_check = next(c for c in engine["checks"] if c.get("name") == "python_rule_matching_process_evolution")
    return "\n".join([
        "本记录只列实际执行与验收边界；策略逻辑、逐例归纳及参数来源见固定研究说明。",
        "",
        f"- 候选：{RULE_ID} {RULE_VERSION}；引擎 {engine.get('engine_version')}。",
        f"- 工程回归：规则匹配/过程规则/Evolution {py_check.get('tests_run')} 项通过；前端纯测试通过。",
        f"- 开发扫描：两次冻结行情扫描完成，命中/错误与阶段范围如下。",
        render_scans(receipt),
        "",
        f"- v2/v3 同窗覆盖：7个样本；S1–S3 由 6 增至 8，S4–S7 由 7 增至 10。逐样本数字与限制见 {absolute_markdown_link('研究说明', DOCS['study_note'])}。",
        f"- 已评价锚点：{iteration['reviewed_anchor_comparison'].get('anchor_count')} 个；对账分类为复现/时点关系，不代表准确率。独立留出=0。",
        f"- UI：{render_ui(ui)}",
        "- 保护校验：发布收据记录旧v2规则、既有反馈、样本/冻结行情及复核游标保持不变；新扫描反馈为空。",
        "- 边界：研究扫描候选，不代表正式交易采用或交易绩效验证。",
    ])


def root_document_body(label: str, iteration: dict, receipt: dict, engine: dict, ui: dict) -> str:
    links = [
        absolute_markdown_link("固定研究说明（完整分析与逐例对账）", DOCS["study_note"]),
        absolute_markdown_link("固定验证记录（扫描与验收）", DOCS["validation_record"]),
        absolute_markdown_link("当前候选规则", CURRENT_CANDIDATE),
        absolute_markdown_link("最终分析JSON", ANALYSIS),
        absolute_markdown_link("发布收据JSON", PUBLISH_RECEIPT),
        absolute_markdown_link("引擎验证JSON", ENGINE_VALIDATION),
        absolute_markdown_link("UI验收JSON", UI_VALIDATION),
    ]
    if label == "requirements":
        purpose = "需求状态：研究台支持 MA5/MA10 共同等待后分别确认的通用条件；当前候选保持 long/short 镜像，仍只用于形态扫描与人工复核。"
    elif label == "acceptance":
        purpose = f"验收状态：两次冻结开发扫描完成，工程回归 {next(c.get('tests_run') for c in engine['checks'] if c.get('name') == 'python_rule_matching_process_evolution')} 项通过，7样本同窗计数为 S1–S3 6→8、S4–S7 7→10；UI结果见验收JSON。独立留出=0，未确认正式交易采用。"
    else:
        purpose = "交接状态：发布与开发扫描已完成；待 UI 验收确认后再由 finalizer 更新固定入口。不得将扫描计数解释为独立验证或交易表现。"
    return "\n".join([
        purpose,
        "",
        "细节和可追溯证据：",
        *[f"- {link}" for link in links],
    ])


def document_bodies(iteration: dict, receipt: dict, engine: dict, ui: dict) -> dict:
    return {
        "study_note": current_body(iteration, receipt, engine, ui),
        "validation_record": validation_body(iteration, receipt, engine, ui),
        "requirements": root_document_body("requirements", iteration, receipt, engine, ui),
        "acceptance": root_document_body("acceptance", iteration, receipt, engine, ui),
        "handoff": root_document_body("handoff", iteration, receipt, engine, ui),
    }


def revise_legacy_heading(text: str, *, research_doc: bool) -> str:
    lines = text.splitlines()
    headings = [i for i, line in enumerate(lines) if line.startswith("#")]
    if not headings:
        return "## 历史顶节（原正文保留）\n\n" + text
    if research_doc:
        for index in headings:
            if lines[index].startswith("## "):
                lines[index] = "### 历史顶节｜" + lines[index][3:]
                break
    else:
        first = headings[0]
        line = lines[first]
        level = len(line) - len(line.lstrip("#"))
        title = line[level:].strip()
        lines[first] = "## 历史顶节｜" + title
        for index in headings[1:]:
            if lines[index].startswith("## "):
                lines[index] = "### 历史次节｜" + lines[index][3:]
                break
    return "\n".join(lines)


def update_document(original: str, label: str, body: str) -> str:
    date = datetime.now(timezone.utc).astimezone().date().isoformat()
    research_doc = label in ("study_note", "validation_record")
    if research_doc:
        lines = original.splitlines()
        title_index = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
        if title_index is None:
            history = revise_legacy_heading(original, research_doc=True)
            return f"# {label}｜本轮最终收口（{date}）\n\n{body}\n\n---\n\n{history}\n"
        main_title = lines[title_index]
        remaining = lines[:title_index] + lines[title_index + 1:]
        rest = "\n".join(remaining).lstrip("\n")
        history = revise_legacy_heading(rest, research_doc=True)
        return f"{main_title}\n\n## 本轮最终收口（{date}）\n\n{body}\n\n---\n\n## 历史内容（旧顶节以下原文保留）\n\n{history.rstrip()}\n"
    history = revise_legacy_heading(original, research_doc=False)
    return f"# 本轮最终需求、验收与交接（{date}）\n\n{body}\n\n---\n\n## 历史内容（旧顶节以下原文保留）\n\n{history.rstrip()}\n"


def prepare() -> dict:
    """Validate readiness and render proposed documents without writing files."""
    iteration, receipt, engine, ui, store = validate_inputs()
    publisher = publisher_module()
    protected = target_state(iteration, publisher, store)
    docs_before = {key: path.read_bytes() for key, path in DOCS.items()}
    bodies = document_bodies(iteration, receipt, engine, ui)
    docs_after = {
        key: update_document(raw.decode("utf-8"), key, bodies[key])
        for key, raw in docs_before.items()
    }
    progress = {
        "status": "reviewing",
        "note": f"{RULE_ID} {RULE_VERSION} 为当前扫描候选；工程与 UI 验收已完成，独立留出=0，尚无正式交易采用确认。",
        "artifacts": [
            {"label": "当前候选规则", "path": str(CURRENT_CANDIDATE.relative_to(PROJECT)).replace("\\", "/")},
            {"label": "最终研究分析", "path": str(ANALYSIS.relative_to(PROJECT)).replace("\\", "/")},
            {"label": "开发扫描回执", "path": str(PUBLISH_RECEIPT.relative_to(PROJECT)).replace("\\", "/")},
            {"label": "引擎验证", "path": str(ENGINE_VALIDATION.relative_to(PROJECT)).replace("\\", "/")},
            {"label": "UI 验收", "path": str(UI_VALIDATION.relative_to(PROJECT)).replace("\\", "/")},
        ],
    }
    paths = (ANALYSIS, PUBLISH_RECEIPT, ENGINE_VALIDATION, UI_VALIDATION, CURRENT_CANDIDATE, OLD_V2_RULE)
    return {
        "iteration": iteration,
        "receipt": receipt,
        "engine_validation": engine,
        "ui_validation": ui,
        "store": store,
        "publisher": publisher,
        "protected_before": protected,
        "documents_before": docs_before,
        "documents_after": docs_after,
        "progress_update": progress,
        "input_paths": paths,
        "input_sha256": {str(path): sha_file(path) for path in paths},
        "document_before_sha256": {key: sha_bytes(raw) for key, raw in docs_before.items()},
        "document_after_sha256": {key: sha_bytes(value.encode("utf-8")) for key, value in docs_after.items()},
    }


def assert_unchanged(prepared: dict) -> None:
    for path_text, expected in prepared["input_sha256"].items():
        path = Path(path_text)
        if not path.is_file() or sha_file(path) != expected:
            raise RuntimeError(f"Finalization input changed after readiness review: {path}")
    current = target_state(prepared["iteration"], prepared["publisher"], prepared["store"])
    if current != prepared["protected_before"]:
        raise RuntimeError("Sample, snapshot, human-feedback, old-v2, or review-cursor state changed after readiness review")
    for key, path in DOCS.items():
        if not path.is_file() or sha_file(path) != prepared["document_before_sha256"][key]:
            raise RuntimeError(f"Target Markdown changed after readiness review: {path}")


def execute(prepared: dict) -> dict:
    """Persist baseline first, update fixed docs, refresh Store, and verify preservation."""
    if FINALIZATION.exists():
        raise RuntimeError("A finalization record already exists; refusing a duplicate run")
    assert_unchanged(prepared)
    record = {
        "schema": "str-v2-0006-dynamic-entry-finalization/v1",
        "status": "baseline_persisted_before_document_updates",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "strategy_id": SID,
        "rule_id": RULE_ID,
        "rule_version": RULE_VERSION,
        "input_sha256": prepared["input_sha256"],
        "documents_before_sha256": prepared["document_before_sha256"],
        "documents_prepared_sha256": prepared["document_after_sha256"],
        "protected_before": prepared["protected_before"],
        "review_cursor_before": prepared["protected_before"]["review_cursor"],
        "paths_to_validate_after_write": {key: str(path) for key, path in DOCS.items()},
        "publish_receipt_path": str(PUBLISH_RECEIPT),
        "engine_validation_path": str(ENGINE_VALIDATION),
        "ui_validation_path": str(UI_VALIDATION),
        "markdown_updates_complete": False,
        "store_progress_updated": False,
        "research_refresh_complete": False,
    }
    write_json_atomic(FINALIZATION, record)
    assert_unchanged(prepared)

    for key, path in DOCS.items():
        write_text_atomic(path, prepared["documents_after"][key])
    record["markdown_updates_complete"] = True
    record["documents_after_sha256"] = {key: sha_file(path) for key, path in DOCS.items()}
    record["status"] = "documents_updated"
    write_json_atomic(FINALIZATION, record)

    prepared["store"].update_research_progress(SID, prepared["progress_update"])
    record["store_progress_updated"] = True
    record["research_progress"] = prepared["progress_update"]
    write_json_atomic(FINALIZATION, record)

    refreshed = prepared["store"].refresh_research(SID)
    record["research_refresh_complete"] = bool(refreshed.get("refreshed"))
    record["refresh_summary"] = {
        key: refreshed.get(key)
        for key in ("refreshed", "sample_index_count", "reviewed_count", "source_prompt_version", "prompt_version")
    }
    write_json_atomic(FINALIZATION, record)

    after = target_state(prepared["iteration"], prepared["publisher"], prepared["store"])
    if after != prepared["protected_before"]:
        raise RuntimeError("Finalization changed a sample/snapshot, feedback file, old v2 rule, or review cursor")
    validate_after = (*DOCS.values(), ANALYSIS, PUBLISH_RECEIPT, ENGINE_VALIDATION, UI_VALIDATION, CURRENT_CANDIDATE, OLD_V2_RULE)
    missing = [str(path) for path in validate_after if not path.is_file()]
    if missing:
        raise RuntimeError("A finalized evidence/document path is missing: " + ", ".join(missing))
    record["protected_after"] = after
    record["paths_exist_after"] = {str(path): path.is_file() for path in validate_after}
    record["finalization_json_path"] = str(FINALIZATION)
    record["finalization_json_exists_after"] = FINALIZATION.is_file()
    record["status"] = "completed"
    record["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    write_json_atomic(FINALIZATION, record)
    return record


if __name__ == "__main__":
    raise SystemExit("This finalizer is intentionally inert. Review prepare() and execute() before an authorized run.")

