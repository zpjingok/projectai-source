"""Run 96 (Claude, 2026-11-15; ZPJ ok): append H-22 / H-23 / H-24 to hypotheses.json (append-only).
Numbers and sample lists come from route_entry.json / route_exit.json."""
import json
from pathlib import Path

H = Path(__file__).resolve().parent
LEDGER = H.parents[2] / "strategy-research-v2" / "MR-模型复盘" / "hypotheses.json"
RUN = "e08_backtest/runs/2026-11-15_96_k_tag_routes_claude"
EN, EX = (json.loads((H / n).read_text()) for n in ("route_entry.json", "route_exit.json"))
EC, XC = EN["classes"], EX["classes"]
xn = list(XC)
P = lambda x: f"{100 * x:.0f}%"


def rule(res):
    cv = res["left_one_underlying_out"]
    return {"conditions_mirrored_long": [f"{p['cond'][0]} {p['cond'][1]} {p['cond'][2]:g}" for p in res["path"]],
            "sample_vs_same_size": f"{P(res['path'][-1]['sample'])} vs {P(res['path'][-1]['ctrl'])}",
            "left_one_underlying_out": f"{P(cv['sample'])} vs {P(cv['ctrl'])}", "n_samples": res["n"], "n_events": res["events"]}


COMMON = ("镜像成多（空单把高低、均线取反）；斜率 / 间距 = 3 根变化、单位 ATR(14)；对照 = 同图 ±600 根、同框长、最后一根同方向且实体/ATR ±25%；"
          "按事件平均；阈值来自样本内归纳，回测时当参数扫（ZPJ：规律不是铁律）")
TEST = "回测放开后（D-61）：每个条件单独一层，按周期分开，同环境随机入场 + 同点反手 + 扣 1~2 tick；先核对识别器能认出样本、每千根触发几次"
ids = lambda recs, sel: sorted(r["full_id"] for r in recs if sel(r))
new = [
    {"id": "H-22", "title": "单根入场 K：收盘端影线很小 + 中期均线顺势（MA20 斜率 / MA10 在 MA20 顺势侧拉开）",
     "status": "candidate", "status_cn": "🟡 候选（Run 96 识别检查，没有回测）", "run": "Run 96", "run_link": f"{RUN}/report.md",
     "merged_to_live": False, "last_reviewed_at": "2026-11-15",
     "keywords": ["H-22", "好K", "单根", "K1", "收盘端影线", "MA20 斜率", "MA10-MA20 间距", "STR-V2-0010"],
     "pre_registered_spec": {"definitions": COMMON, "E1_all_single": rule(EC["K1 全部"]),
                             "E1b_single_after_pullback": rule(EC["K1 · 无结构标签（回踩后）"]),
                             "feature_names": "t_R4 = 最后一根收盘端影线 / 振幅；slope20 = MA20 3 根斜率；gap1020 = (MA10−MA20)/ATR",
                             "relation": "H-19（开盘端长影线 + 收盘端一点点影线）的形状仍是参数：归纳里收盘端影线排第一，开盘端影线排第二；顺势K 单根（16 个）留出品种后不稳，不单独立",
                             "to_test": TEST},
     "conclusion": "识别检查（Run 96）：见 pre_registered_spec 里的两条；胜率未测。",
     "samples": ids(EN["records"], lambda r: r["n"] == 1)},
    {"id": "H-23", "title": "多根入场 K：回踩刚结束的第一、二根顺势 K（到最后一根为止连续顺势 K ≤2 根）+ MA20 顺势",
     "status": "candidate", "status_cn": "🟡 候选（Run 96 识别检查，没有回测）", "run": "Run 96", "run_link": f"{RUN}/report.md",
     "merged_to_live": False, "last_reviewed_at": "2026-11-15",
     "keywords": ["H-23", "好K", "多根", "K3", "K>3", "回踩结束", "顶分型", "底分型", "MA20 斜率", "STR-V2-0010"],
     "pre_registered_spec": {"definitions": COMMON, "E2_all_multi": rule(EC["K≥2 全部"]),
                             "E2a_fractal_inside_box_param_only": rule(EC["K≥3 · 顶/底分型"]),
                             "feature_names": "up_run = 到最后一根为止连续顺势 K 根数；slope20 / slope10 = MA20 / MA10 3 根斜率；b_R1 = 整框当一根看的开盘端影线 / 振幅；t_share = 最后一根振幅 / 框振幅",
                             "note": "E2a 留出品种后掉得多（样本只有十几个事件），只当参数；「最后一根最大实体 / 突破框内极点」在同大小对照下不区分（Run 95 kgroup_report.md）",
                             "to_test": TEST},
     "conclusion": "识别检查（Run 96）：见 pre_registered_spec；胜率未测。",
     "samples": ids(EN["records"], lambda r: r["n"] >= 2)},
    {"id": "H-24", "title": "离场（危险K）：一段连续顺势 K 已走 ≥ 约 2 ATR、离 MA5 拉开、MA5 在加速，之后的第一根逆向 K 就走（不等破 MA5）",
     "status": "candidate", "status_cn": "🟡 候选（Run 96 识别检查，没有回测；样本全是事后画的成功离场，没有反例）", "run": "Run 96",
     "run_link": f"{RUN}/report.md", "merged_to_live": False, "last_reviewed_at": "2026-11-15",
     "keywords": ["H-24", "危险K", "离场", "加速", "第一根逆向K", "离 MA5", "MA5 加速", "STR-V2-0013"],
     "pre_registered_spec": {"definitions": COMMON + "；这里镜像方向 = 持仓方向，逆向 K = 阴线",
                             "X1_all": rule(XC[xn[0]]), "X2_boxes_over_3_bars": rule(XC[xn[2]]),
                             "X2t_vs_in_trend_counter_bars_only": rule(XC[xn[3]]),
                             "feature_names": "leg_gain = 逆向 K 之前连续顺势 K 的起点到最高点 / ATR；ext5 = 逆向 K 前一根收盘离 MA5 / ATR；acc5 = MA5 斜率的变化（加快为正）",
                             "not_covered": "「一根逆势大 K 后 3~4 根才走回去」那种危险区只有 STR-V2-0013/S-0340、S-0342 两个，单列，不在本条里",
                             "to_test": TEST + "；比离场时入场固定、逐笔配对；先从机器命中里找「满足条件但行情继续」的图给 ZPJ 看"},
     "conclusion": "识别检查（Run 96）：见 pre_registered_spec；离场后行情怎么走、比现役离场好不好都未测。",
     "samples": ids(EX["records"], lambda r: True)},
]
d = json.loads(LEDGER.read_text())
before = json.dumps(d["hypotheses"], ensure_ascii=False, sort_keys=True)
have = {h["id"] for h in d["hypotheses"]}
assert not have & {h["id"] for h in new}
d["hypotheses"] += new
d["updated_at"] = "2026-11-15"
LEDGER.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
d2 = json.loads(LEDGER.read_text())
assert json.dumps(d2["hypotheses"][:-3], ensure_ascii=False, sort_keys=True) == before
print("appended", [h["id"] for h in new], [len(h["samples"]) for h in new])
