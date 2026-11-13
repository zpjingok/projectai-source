"""Run 95 (Claude): append H-21 (source STR-V2-0010/S-0354) to hypotheses.json, append-only."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
LEDGER = H.parents[2] / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
RUN = "e08_backtest/runs/2026-11-12_95_goodk_sample_anatomy_claude"

h21 = {
    "id": "H-21",
    "title": "趋势中贴着 MA5 下行：每次反弹影线顶到 MA5 就被压回、碰不到 MA10，3 根后续跌（来源 STR-V2-0010/S-0354）",
    "status": "candidate",
    "status_cn": "🟡 候选（ZPJ 11-12 认为是趋势中的高胜率入场；只做了样本描述，没有回测）",
    "run": "Run 95",
    "run_link": f"{RUN}/report.md",
    "merged_to_live": False,
    "last_reviewed_at": "2026-11-12",
    "keywords": ["H-21", "好K", "三根", "MA5 压制", "二次试探", "不碰 MA10", "S-0354", "S-0353", "STR-V2-0010"],
    "pre_registered_spec": {
        "source_case": ("STR-V2-0010/S-0354（CZCE.SA701 2d 空，框 2026-07-07~07-13，紧接 S-0353 那一笔）："
                        "① 07-07 阴线收 1148 破前低、收在 MA5 1161 下；② 07-09 小阳十字（实体 +0.14、下影 54%），"
                        "最高 1161 刚碰 MA5 1159 收回 1152；③ 07-13 阴线收 1135，上影顶到 1158（MA5 1154）被压回。"
                        "MA10 1166~1181 一直没碰到；之后 07-15 阴线 −0.90 ATR"),
        "draft_rule": [
            "均线全部顺势排列（MA5/10/20/35），MA5 顺势斜率",
            "连续 2~3 根，每根的逆势端影线尖在 MA5 附近（碰到或差 ≤ 约 0.3 ATR，参数），收盘都在 MA5 顺势一侧",
            "都碰不到 MA10",
            "触发 = 最后一根顺势 K 收盘在 MA5 顺势侧、逆势端有影线；不要求收在最远端，也不要求收破前低（S-0354 收 1135 没破前根低 1133，参数）",
        ],
        "relation": "和 H-20 同一笔行情：H-20 = 回踩到 MA5 + 长影线拒绝 + 破前低；H-21 = 之后 MA5 第二、三次压住的续跌。两条单独记账，不合并报功劳",
        "to_test": "回测放开后单独一版，按周期分开，同环境随机入场 + 同点反手 + 扣 1~2 tick；“影线离 MA5 多近”和“是否要求破前低”逐个放开",
    },
    "conclusion": "样本描述（Run 95）：只有来源 1 例（另一个相关样本 S-0353 是同一笔行情，不算独立证据）。胜率未测。",
    "samples": ["STR-V2-0010/S-0354", "STR-V2-0010/S-0353"],
}

d = json.loads(LEDGER.read_text())
assert "H-21" not in {h["id"] for h in d["hypotheses"]}
d["hypotheses"].append(h21)
d["updated_at"] = "2026-11-12"
LEDGER.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
print("appended H-21")
