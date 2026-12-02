#!/usr/bin/env python3
"""
Local Gemini API utility for S_Research:
1. compress: Condense NOW.md / report.md / conversation logs into a compact briefing.
2. dedup: Check a new idea/hypothesis against FINDINGS.md, NOW.md, and conversations.

Requires GEMINI_API_KEY in environment. Read-only; never modifies project files.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "gemini-4-neon"
DEFAULT_API_KEY = "AQ.Ab8RN6KXcC2GnbBUvPHmEgOftdolfNOl-jPI9jUnzn7E7hyuwA"
MAX_CHARS = 900_000  # Safe margin under 1M token context


def call_gemini(prompt: str, model: str, api_key: str) -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {exc.code}: {body}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Empty Gemini response: {json.dumps(data, ensure_ascii=False)}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def load_files(paths: list[Path], max_chars: int = MAX_CHARS) -> str:
    chunks: list[str] = []
    total = 0
    for p in paths:
        if not p.exists() or not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        rel = p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
        block = f"\n\n===== FILE: {rel} =====\n{text}"
        if total + len(block) > max_chars:
            remaining = max_chars - total
            if remaining > 500:
                chunks.append(block[:remaining] + "\n...[TRUNCATED]")
            break
        chunks.append(block)
        total += len(block)
    return "".join(chunks)


def default_corpus(mode: str) -> list[Path]:
    files: list[Path] = []
    now = ROOT / "NOW.md"
    findings = ROOT / "knowledge" / "FINDINGS.md"
    if now.exists():
        files.append(now)
    if mode == "dedup" and findings.exists():
        files.append(findings)
        conv_dir = ROOT / "shotcut" / "conversations"
        if conv_dir.exists():
            files.extend(sorted(conv_dir.glob("*.md"), reverse=True)[:15])
    return files


def build_prompt(mode: str, corpus: str, query: str | None) -> str:
    if mode == "compress":
        return (
            "你是量化研究项目的冷峻技术秘书。请将以下项目文档压缩为可直接喂给开发 Agent 的高密度简报：\n"
            "要求：\n"
            "1. 只保留：当前现役/预备役状态、未结案的待拍板事项、关键 Run 编号、核心数字（净R/PF/回撤/胜率）、关键文件路径与硬约束。\n"
            "2. 合并重复描述，删除客套话与过程流水账。\n"
            "3. 严格忠于原文数字与路径，禁止编造。\n\n"
            f"{corpus}"
        )
    if mode == "math":
        desc = query or "请根据输入的 K 线 OHLC 与指标快照，提炼核心形态规律。"
        return (
            "你是成熟量化交易员与数学建模工程师。请严格遵守项目硬边界，针对以下 K 线 OHLC / 指标快照 JSON，"
            "一次性给出 2~3 种正交的数学刻画候选（几何斜率曲率 / 运动学速度加速度 / 概率统计分布）：\n\n"
            f"【现象描述】\n{desc}\n\n"
            "【硬边界（违反即作废）】\n"
            "1. 输入只允许纯 OHLC 及其衍生均线/ATR；严禁使用成交量、持仓量、订单流。\n"
            "2. 严禁任何自然时间/日历过滤参数（如小时、星期、节假日、dt>24h 等，D-75），一律按连续 K 线棒序。\n"
            "3. 严禁堆砌魔数阈值与特例补丁，优先简洁可解释的统一表达。\n\n"
            "【每种候选必须输出】\n"
            "- 名称与视角（几何 / 运动学 / 概率）\n"
            "- 精确数学公式与变量定义\n"
            "- 大白话含义（在看什么、怎么算）\n"
            "- 失效反例（什么时候会判错）\n\n"
            f"{corpus}"
        )
    return (
        "你是量化研究项目的查重审查员。请对照以下历史文档（FINDINGS / NOW / 会话纪要），"
        f"检查新想法是否已被验证、证伪或部分探索过：\n\n"
        f"【待查重新想法】\n{query}\n\n"
        "【输出要求】\n"
        "1. 结论：未做过 / 部分做过 / 已做过并证伪 / 已做过并部分有效。\n"
        "2. 命中的历史 Run 编号、F-xxx 编号、文件名与原话结论。\n"
        "3. 历史关键数字（净R、回撤、样本数、周期分化）及与当前想法的差异点。\n"
        "4. 严格忠于原文，没查到就直说未找到，禁止编造。\n\n"
        f"{corpus}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Gemini API 长文档压缩、查重与数学刻画工具")
    parser.add_argument("--mode", choices=["compress", "dedup", "math"], required=True)
    parser.add_argument("--query", help="dedup 下的待查重想法，或 math 下的现象描述")
    parser.add_argument("--files", nargs="*", help="指定要读取的文件路径（相对或绝对）")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini 模型名（默认 {DEFAULT_MODEL}）")
    parser.add_argument("--out", help="可选：将结果写入指定文件")
    args = parser.parse_args()

    if args.mode == "dedup" and not args.query:
        parser.error("--mode dedup 必须提供 --query")

    api_key = os.environ.get("GEMINI_API_KEY", "").strip() or DEFAULT_API_KEY
    if not api_key:
        print("错误: 未检测到环境变量 GEMINI_API_KEY", file=sys.stderr)
        return 1

    if args.files:
        paths = [Path(f) if Path(f).is_absolute() else (ROOT / f) for f in args.files]
    else:
        paths = default_corpus(args.mode)

    corpus = load_files(paths)
    if not corpus.strip():
        print("错误: 未读取到任何有效文件内容", file=sys.stderr)
        return 1

    prompt = build_prompt(args.mode, corpus, args.query)
    result = call_gemini(prompt, args.model, api_key)

    if args.out:
        out_path = Path(args.out) if Path(args.out).is_absolute() else (ROOT / args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result + "\n", encoding="utf-8")
        print(f"已写入: {out_path}")
    else:
        print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
