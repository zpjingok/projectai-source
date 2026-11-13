"""Run 95 (Claude): append H-19 / H-20 to strategy-research-v2/MR-模型复盘/hypotheses.json (append-only).
Sample lists come from ratios.json (single bars) and composition.json (multi boxes probing MA5 but not MA10)."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
ROOT = H.parents[2]
LEDGER = ROOT / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
RUN = "e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude"

ratios = json.loads((H / "ratios.json").read_text())
comp = json.loads((H / "composition.json").read_text())
single = sorted(r["full_id"] for r in ratios["samples"] if r["kind"] == "single")
g = ratios["groups"]
ss, sl = g["single short"]["ratio"], g["single long (mirrored)"]["ratio"]
probe = sorted(r["full_id"] for r in comp["samples"]
               if r["n"] > 1 and r["counter_gap_atr"]["5"] <= 0 and r["counter_gap_atr"]["10"] > 0)
src = "STR-V2-0010/S-0353"

h19 = {
    "id": "H-19",
    "title": "单根好K 形状：开盘端长影线（阴线长上影 / 阳线长下影）+ 收盘端一点点影线（不光头光脚），放在顺势均线背景里",
    "status": "candidate",
    "status_cn": "🟡 候选（Run 95 只做了样本描述，没有回测；D-59 后新回测暂停）",
    "run": "Run 95",
    "run_link": f"{RUN}/ratios_report.md",
    "merged_to_live": False,
    "last_reviewed_at": "2026-11-12",
    "keywords": ["H-19", "好K", "单根", "上影", "下影", "镜像", "光头", "R1", "R4", "STR-V2-0010"],
    "pre_registered_spec": {
        "note": "ZPJ 11-12：这些不是铁律，都当回测参数调，多轮找胜率高的；参数清单见 param_space.md（A 单根 / C 均线）",
        "param_space": f"{RUN}/param_space.md",
        "shape_short": "R1=(h-o)/(h-l) 开盘端影线；R4=(c-l)/(h-l) 收盘端影线；多单镜像 R1=(o-l)/(h-l)、R4=(h-c)/(h-l)",
        "sample_ranges": {
            "short_R1_median_p25_p75": [round(ss["R1"]["median"], 2), round(ss["R1"]["p25"], 2), round(ss["R1"]["p75"], 2)],
            "short_R1_same_size_median": round(ss["R1"]["ctrl_median"], 2),
            "long_R1_median": round(sl["R1"]["median"], 2),
            "short_R4_median_p90": [round(ss["R4"]["median"], 2), round(ss["R4"]["p90"], 2)],
            "short_R4_same_size_median": round(ss["R4"]["ctrl_median"], 2),
            "short_R3_body_over_wick_median": round(ss["R3"]["median"], 2),
            "R2_body_share_not_distinguishing_u": round(ss["R2"]["u"], 2),
        },
        "ma_context": "MA20 顺势斜率、均线 5>10>20>35>60 大致成立、K 前价格在 MA20 顺势一侧；试探到哪条均线不固定（MA5/MA10/MA20/两线之间，ZPJ 11-12）",
        "first_baseline": "composition.py 草稿 d1（覆盖 70/135，同图 33‰）",
        "to_test": "回测放开后：每个参数单独一版，按周期分开，同环境随机入场 + 同点反手 + 扣 1~2 tick；光头/光脚作为开关单测",
    },
    "conclusion": "样本描述（Run 95）：单根 66 个；和同图同大小顺势 K 比，开盘端影线更长、收盘端影线更短（多数 0~0.10、少数 = 0），实体占比本身不区分。胜率未测。",
    "samples": single,
}

h20 = {
    "id": "H-20",
    "title": "趋势中回踩碰 MA5 不碰 MA10 + 长影线被打回 + 收破框内前低（来源 STR-V2-0010/S-0353）",
    "status": "candidate",
    "status_cn": "🟡 候选（ZPJ 11-12 认为是趋势中的高胜率形态；Run 95 只做了样本描述，没有回测）",
    "run": "Run 95",
    "run_link": f"{RUN}/report.md",
    "merged_to_live": False,
    "last_reviewed_at": "2026-11-12",
    "keywords": ["H-20", "好K", "多根", "回踩 MA5", "不碰 MA10", "长上影", "破前低", "S-0353", "STR-V2-0010"],
    "pre_registered_spec": {
        "source_case": f"{src}（CZCE.SA701 2d 空，框 2026-06-29~07-07：小阴 → 阳线收到 MA5 1171 → 上影 76% 刺破 MA5 没到 MA10 1188 → 阴线收 1148 破框内前低 1150）",
        "draft_rule": [
            "均线全部顺势排列（MA5/10/20/35），相邻间距约 ≥ 0.7 ATR（参数）",
            "回踩段（1~3 根）逆势极点碰到或穿过 MA5，但没碰到 MA10（参数：允许深度）",
            "回踩段里有一根长影线被打回（开盘端/逆势端影线占整根 ≥ 50%，参数）",
            "触发 = 收盘越过框内前面的顺势极点（空 = 收破前低）；触发 K 不要求收在最远端",
        ],
        "ma_note": "试探到哪条线不固定是 ZPJ 的总体说法；本条是其中“到 MA5、不到 MA10”这一档，其他档（到 MA10 不到 MA20 等）另作对照版本",
        "to_test": "回测放开后：先只测 draft_rule 一版，按周期分开，同环境随机入场 + 同点反手 + 扣 1~2 tick；再逐个放宽参数",
    },
    "conclusion": f"样本描述（Run 95）：73 个多根样本里，回踩碰 MA5、没碰 MA10 的 {len(probe)} 个（列在 samples，另含来源 {src}；S-0353 因合约只有 98 根、MA60 没形成，未进主表）。胜率未测。",
    "samples": [src] + [x for x in probe if x != src],
}

d = json.loads(LEDGER.read_text())
ids = {h["id"] for h in d["hypotheses"]}
assert "H-19" not in ids and "H-20" not in ids, ids
d["hypotheses"] += [h19, h20]
d["updated_at"] = "2026-11-12"
LEDGER.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
print("appended H-19", len(single), "samples; H-20", len(h20["samples"]), "samples")
