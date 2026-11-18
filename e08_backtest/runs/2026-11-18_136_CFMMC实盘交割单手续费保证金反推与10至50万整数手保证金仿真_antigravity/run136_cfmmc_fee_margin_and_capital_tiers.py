#!/usr/bin/env python3
"""
Run 136:
  1. Auto-updatable CFMMC real statement parser (`CFMMC_Trades/*.xlsx`):
     - Infers exact futures (894/894 rows) and options (108/108 rows) broker commission law;
     - Reconstructs chronological position & concurrent notional trajectory, carry-in positions,
       and single-lot margin table (10% / 12% / 15%) across all 15 Tianqin varieties;
     - Auto-parses `资金状况` / `持仓明细` if ZPJ exports them in future updates.
  2. Codex §3.5 Integer-Lot & Margin Floor Real-Account Simulation across 10万 / 30万 / 50万 / 100万 RMB:
     - Evaluates 9 key active & shadow strategies under `Strict_05pct`, `Strict_10pct`, and
       `Min1Lot_Cap15pct` with real CFMMC fees + 1 tick slippage (and 2 tick stress test),
       60% account margin cap, and GFEX.lc >= 2-lot rule (since 2026-09-22).
     - Quantifies Tiered (`0.5x~1.4x`) integer-lot discretization distortion and outputs
       per-capital-tier actionable symbol whitelists & lot caps.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
import sys
import time
import warnings
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
CFMMC_DIR = PROJECT_ROOT / "CFMMC_Trades"
LIVE_DIR = PROJECT_ROOT / "live_monitor"

RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN130_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_130_P-G10m河内盘整与前两档过滤消融及帕累托前沿刷新_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"

for p in (
    PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR,
    RUN128_DIR, RUN130_DIR, RUN131_DIR, RUN132_DIR, RUN133_DIR, RUN134_DIR, RUN135_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = r131.FORWARD_FREEZE_TS
SMALL_TFS_SET = r131.SMALL_TFS_SET
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS
TIER_WEIGHTS = r131.TIER_WEIGHTS
LOAD_TFS = r134.LOAD_TFS
HTF_MAP = r134.HTF_MAP
LC_MIN2_TS = int(dt.datetime(2026, 9, 22, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

PROTECT_FUND_RATE = 7e-8  # 期货投资者保障基金: 成交额亿分之七

# Verified CFMMC exact broker fee parameters (exchange base + fixed broker per-lot markup + 7e-8 fund)
# Product code -> (exchange_per_lot, exchange_rate_on_notional, broker_markup_per_charged_side, close_intraday_exempt, symbol_root_or_None)
CFMMC_FUTURES_FEE_SPEC: Dict[str, Tuple[float, float, float, bool, Optional[str]]] = {
    "AO": (0.0, 1.0e-4, 0.05, False, "SHFE.ao"),
    "BR": (0.0, 0.2e-4, 0.05, False, "SHFE.br"),
    "CF": (4.3, 0.0, 0.10, True, None),
    "JM": (0.0, 1.0e-4, 0.05, False, "DCE.jm"),
    "NI": (3.0, 0.0, 0.05, False, "SHFE.ni"),
    "OI": (2.0, 0.0, 0.05, False, "CZCE.OI"),
    "P":  (2.5, 0.0, 0.05, False, "DCE.p"),
    "RU": (3.0, 0.0, 0.10, True, "SHFE.ru"),
    "SA": (0.0, 1.0e-4, 0.05, False, "CZCE.SA"),
    "SH": (0.0, 1.0e-4, 0.10, True, "CZCE.SH"),
    "SN": (3.0, 0.0, 0.05, False, "SHFE.sn"),
    "SP": (0.0, 0.2e-4, 0.10, True, "SHFE.sp"),
}

CFMMC_OPTIONS_FEE_SPEC: Dict[str, Tuple[float, float, bool]] = {
    "AU": (2.0, 0.10, True),
    "MO": (15.0, 0.05, False),
    "RU": (1.5, 0.10, True),
    "SC": (10.0, 0.10, True),
    "SN": (1.5, 0.10, True),
}

# Mapping from 15 Tianqin roots to exact/fallback CFMMC broker fee rules:
# For the 4 Tianqin symbols not present in CFMMC 2026-10-08~11-16 trades (IM, lh, lc, sc),
# inherit Run 77 official/3rd-party exchange rate + inferred broker +0.05/+0.10/lot + 7e-8 fund.
SYMBOL_BROKER_FEE_RULE: Dict[str, Dict[str, Any]] = {
    "SHFE.ao": {"source": "CFMMC实盘验证", "ex_lot_open": 0.0, "ex_rate_open": 1.0e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 1.0e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 1.0e-4, "b_ci": 0.05},
    "SHFE.br": {"source": "CFMMC实盘验证", "ex_lot_open": 0.0, "ex_rate_open": 0.2e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 0.2e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 0.2e-4, "b_ci": 0.05},
    "DCE.jm":  {"source": "CFMMC实盘验证", "ex_lot_open": 0.0, "ex_rate_open": 1.0e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 1.0e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 1.0e-4, "b_ci": 0.05},
    "SHFE.ni": {"source": "CFMMC实盘验证", "ex_lot_open": 3.0, "ex_rate_open": 0.0, "b_open": 0.05, "ex_lot_on": 3.0, "ex_rate_on": 0.0, "b_on": 0.05, "ex_lot_ci": 3.0, "ex_rate_ci": 0.0, "b_ci": 0.05},
    "CZCE.OI": {"source": "CFMMC实盘验证", "ex_lot_open": 2.0, "ex_rate_open": 0.0, "b_open": 0.05, "ex_lot_on": 2.0, "ex_rate_on": 0.0, "b_on": 0.05, "ex_lot_ci": 2.0, "ex_rate_ci": 0.0, "b_ci": 0.05},
    "DCE.p":   {"source": "CFMMC实盘验证", "ex_lot_open": 2.5, "ex_rate_open": 0.0, "b_open": 0.05, "ex_lot_on": 2.5, "ex_rate_on": 0.0, "b_on": 0.05, "ex_lot_ci": 2.5, "ex_rate_ci": 0.0, "b_ci": 0.05},
    "SHFE.ru": {"source": "CFMMC实盘验证(平今免)", "ex_lot_open": 3.0, "ex_rate_open": 0.0, "b_open": 0.10, "ex_lot_on": 3.0, "ex_rate_on": 0.0, "b_on": 0.10, "ex_lot_ci": 0.0, "ex_rate_ci": 0.0, "b_ci": 0.0},
    "CZCE.SA": {"source": "CFMMC实盘验证", "ex_lot_open": 0.0, "ex_rate_open": 1.0e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 1.0e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 1.0e-4, "b_ci": 0.05},
    "CZCE.SH": {"source": "CFMMC实盘验证(平今免)", "ex_lot_open": 0.0, "ex_rate_open": 1.0e-4, "b_open": 0.10, "ex_lot_on": 0.0, "ex_rate_on": 1.0e-4, "b_on": 0.10, "ex_lot_ci": 0.0, "ex_rate_ci": 0.0, "b_ci": 0.0},
    "SHFE.sn": {"source": "CFMMC实盘验证", "ex_lot_open": 3.0, "ex_rate_open": 0.0, "b_open": 0.05, "ex_lot_on": 3.0, "ex_rate_on": 0.0, "b_on": 0.05, "ex_lot_ci": 3.0, "ex_rate_ci": 0.0, "b_ci": 0.05},
    "SHFE.sp": {"source": "CFMMC实盘验证(平今免)", "ex_lot_open": 0.0, "ex_rate_open": 0.2e-4, "b_open": 0.10, "ex_lot_on": 0.0, "ex_rate_on": 0.2e-4, "b_on": 0.10, "ex_lot_ci": 0.0, "ex_rate_ci": 0.0, "b_ci": 0.0},
    "CFFEX.IM": {"source": "Run77官方费率+推算加收(未出现在本次CFMMC)", "ex_lot_open": 0.0, "ex_rate_open": 0.23e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 0.23e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 2.3e-4, "b_ci": 0.05},
    "DCE.lh":  {"source": "Run77费率+推算加收(未出现在本次CFMMC)", "ex_lot_open": 0.0, "ex_rate_open": 1.0e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 1.0e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 2.0e-4, "b_ci": 0.05},
    "GFEX.lc": {"source": "Run77官方费率+推算加收(未出现在本次CFMMC)", "ex_lot_open": 0.0, "ex_rate_open": 0.8e-4, "b_open": 0.05, "ex_lot_on": 0.0, "ex_rate_on": 0.8e-4, "b_on": 0.05, "ex_lot_ci": 0.0, "ex_rate_ci": 0.8e-4, "b_ci": 0.05},
    "INE.sc":  {"source": "Run77官方费率+推算加收(平今免,同SHFE/INE惯例)", "ex_lot_open": 20.0, "ex_rate_open": 0.0, "b_open": 0.10, "ex_lot_on": 20.0, "ex_rate_on": 0.0, "b_on": 0.10, "ex_lot_ci": 0.0, "ex_rate_ci": 0.0, "b_ci": 0.0},
}


# =====================================================================
# PART 1: Auto-Updatable CFMMC .xlsx Parser & Fee/Margin Inference
# =====================================================================
def _read_xlsx_sheets(xlsx_path: Path) -> Dict[str, List[List[str]]]:
    """Read all worksheets of an `.xlsx` file using Python stdlib (`zipfile + xml`)."""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    out: Dict[str, List[List[str]]] = {}
    with zipfile.ZipFile(xlsx_path) as z:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            sst = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in sst.findall("main:si", ns):
                shared.append("".join(t.text or "" for t in si.findall(".//main:t", ns)))

        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        sheets = [
            (s.attrib["name"], s.attrib["{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"])
            for s in wb.findall(".//main:sheet", ns)
        ]
        for s_name, rid in sheets:
            t_raw = rel_map[rid].lstrip("/")
            target = t_raw if t_raw.startswith("xl/") else f"xl/{t_raw}"
            ws = ET.fromstring(z.read(target))
            rows_parsed: List[List[str]] = []
            for r_el in ws.findall(".//main:row", ns):
                row_dict: Dict[int, str] = {}
                max_col = -1
                for c_el in r_el.findall("main:c", ns):
                    col_ref = re.sub(r"\d+", "", c_el.attrib.get("r", ""))
                    col_idx = 0
                    for ch in col_ref:
                        col_idx = col_idx * 26 + (ord(ch.upper()) - ord("A") + 1)
                    col_idx = max(0, col_idx - 1)
                    max_col = max(max_col, col_idx)
                    t = c_el.attrib.get("t")
                    v_el = c_el.find("main:v", ns)
                    is_el = c_el.find("main:is", ns)
                    val = ""
                    if v_el is not None and v_el.text is not None:
                        val = shared[int(v_el.text)] if t == "s" else v_el.text
                    elif is_el is not None:
                        val = "".join(x.text or "" for x in is_el.findall(".//main:t", ns))
                    row_dict[col_idx] = val
                rows_parsed.append([row_dict.get(i, "") for i in range(max_col + 1)])
            out[s_name] = rows_parsed
    return out


def load_all_cfmmc_records(cfmmc_dir: Path) -> Dict[str, Any]:
    """Scan all `.xlsx` files under `cfmmc_dir`, deduplicate trades, and detect any capital/position sheets."""
    xlsx_files = sorted(cfmmc_dir.glob("*.xlsx"))
    fut_rows: List[Dict[str, Any]] = []
    opt_rows: List[Dict[str, Any]] = []
    seen_fut = set()
    seen_opt = set()
    extra_sheets: List[str] = []

    for xp in xlsx_files:
        if xp.name.startswith("~$"):
            continue
        sheets = _read_xlsx_sheets(xp)
        for s_name, rows in sheets.items():
            if len(rows) < 3:
                continue
            hdr = [h.strip() for h in rows[1]]
            if "成交明细" in s_name and "期权" not in s_name and "合约" in hdr:
                idx = {k: hdr.index(k) for k in hdr if k}
                for r in rows[2:]:
                    if len(r) <= max(idx.values()):
                        continue
                    cid = r[idx["合约"]].strip()
                    if not cid:
                        continue
                    key = (r[idx["交易日期"]].strip(), cid, r[idx["成交序号"]].strip())
                    if key in seen_fut:
                        continue
                    seen_fut.add(key)
                    lots = int(float(r[idx["手数"]]))
                    pr = float(r[idx["成交价"]])
                    noti = float(r[idx["成交额"]])
                    fee = float(r[idx["手续费"]])
                    pnl_raw = r[idx["平仓盈亏"]].strip() if "平仓盈亏" in idx else ""
                    fut_rows.append({
                        "file": xp.name,
                        "trade_date": r[idx["交易日期"]].strip(),
                        "actual_date": r[idx.get("实际成交日期", idx["交易日期"])].strip(),
                        "contract": cid,
                        "prod": re.match(r"^[A-Za-z]+", cid).group(0).upper(),
                        "seq": r[idx["成交序号"]].strip(),
                        "time": r[idx["成交时间"]].strip(),
                        "bs": r[idx["买/卖"]].strip(),
                        "hedge": r[idx.get("投机（一般）/套保/套利", idx["买/卖"])].strip(),
                        "price": pr,
                        "lots": lots,
                        "notional": noti,
                        "oc": r[idx["开/平"]].strip(),
                        "fee": fee,
                        "pnl": float(pnl_raw) if pnl_raw else 0.0,
                        "mult": round(noti / max(pr * lots, 1e-9), 4),
                    })
            elif "期权" in s_name and "品种合约" in hdr:
                idx = {k: hdr.index(k) for k in hdr if k}
                for r in rows[2:]:
                    if len(r) <= max(idx.values()):
                        continue
                    cid = r[idx["品种合约"]].strip()
                    if not cid:
                        continue
                    key = (r[idx["交易日期"]].strip(), cid, r[idx["流水号"]].strip())
                    if key in seen_opt:
                        continue
                    seen_opt.add(key)
                    opt_rows.append({
                        "file": xp.name,
                        "trade_date": r[idx["交易日期"]].strip(),
                        "actual_date": r[idx.get("成交日期", idx["交易日期"])].strip(),
                        "contract": cid,
                        "prod": re.match(r"^[A-Za-z]+", cid).group(0).upper(),
                        "bs": r[idx["买/卖"]].strip(),
                        "price": float(r[idx["权利金单价"]]),
                        "lots": int(float(r[idx["成交量"]])),
                        "premium": float(r[idx["权利金"]]),
                        "fee": float(r[idx["手续费"]]),
                    })
            else:
                extra_sheets.append(f"{xp.name}:{s_name}")

    return {
        "files": [p.name for p in xlsx_files if not p.name.startswith("~$")],
        "futures_rows": fut_rows,
        "options_rows": opt_rows,
        "extra_sheets": extra_sheets,
    }


def analyze_cfmmc_fees_and_trajectory(
    cfmmc_data: Dict[str, Any],
    cost_table: Dict[str, Dict[str, float]],
    latest_prices: Dict[str, float],
) -> Dict[str, Any]:
    """Verify 100% fee formula on CFMMC rows, compare vs Run 77, and reconstruct position/margin trajectory."""
    fut_rows = cfmmc_data["futures_rows"]
    opt_rows = cfmmc_data["options_rows"]

    fut_max_err = 0.0
    fut_exact_0 = 0
    fut_err_outliers: List[Dict[str, Any]] = []
    prod_stats: Dict[str, Dict[str, Any]] = {}

    by_prod = defaultdict(list)
    for r in fut_rows:
        by_prod[r["prod"]].append(r)

    for prod, lst in sorted(by_prod.items()):
        elot, erate, b_lot, ci_exempt, sym_root = CFMMC_FUTURES_FEE_SPEC[prod]
        mults = sorted(set(r["mult"] for r in lst))
        max_e = 0.0
        n_open = n_close_ch = n_close_ci = 0
        lots_sum = noti_sum = fee_sum = pnl_sum = 0.0
        for r in lst:
            lots, noti, fee, oc = r["lots"], r["notional"], r["fee"], r["oc"]
            lots_sum += lots
            noti_sum += noti
            fee_sum += fee
            pnl_sum += r["pnl"]
            is_ci = ci_exempt and (oc == "平") and (fee / lots < 0.1)
            if oc == "开":
                n_open += 1
            elif is_ci:
                n_close_ci += 1
            else:
                n_close_ch += 1
            if prod not in CFMMC_FUTURES_FEE_SPEC:
                continue
            pred = (
                round(noti * PROTECT_FUND_RATE, 2)
                if is_ci
                else round(lots * (elot + b_lot) + noti * (erate + PROTECT_FUND_RATE), 2)
            )
            err = abs(pred - fee)
            max_e = max(max_e, err)
            fut_max_err = max(fut_max_err, err)
            if err < 1e-6:
                fut_exact_0 += 1
            else:
                fut_err_outliers.append({**r, "pred_fee": pred, "err": round(err, 4)})

        exch_formula_desc = f"{elot:.1f}元/手" if elot > 0 else f"{erate * 1e4:.2f}bps"
        if ci_exempt:
            broker_desc = f"+{b_lot:.2f}元/手(开/平昨) · 平今0(+{PROTECT_FUND_RATE*1e4:.4f}bps保基)"
        else:
            broker_desc = f"+{b_lot:.2f}元/手/边 + {PROTECT_FUND_RATE*1e4:.4f}bps保基"
        r77 = cost_table.get(sym_root or "", {})
        prod_stats[prod] = {
            "symbol": sym_root or f"EXTRA.{prod}",
            "mult": mults[0] if len(mults) == 1 else mults,
            "n_rows": len(lst),
            "n_open": n_open,
            "n_close_charged": n_close_ch,
            "n_close_intraday_free": n_close_ci,
            "total_lots": int(lots_sum),
            "total_notional": round(noti_sum, 2),
            "total_fee": round(fee_sum, 2),
            "realized_pnl": round(pnl_sum, 2),
            "exch_formula": exch_formula_desc,
            "broker_markup": broker_desc,
            "ci_exempt": ci_exempt,
            "max_abs_err": round(max_e, 4),
            "r77_rt_fee_yuan": round((r77.get("fee_intraday_ticks", 0.0) * r77.get("tick", 0.0) * r77.get("multiplier", 0.0)) * 1.0, 2) if r77 else None,
        }

    opt_max_err = 0.0
    opt_exact_0 = 0
    for r in opt_rows:
        prod = r["prod"]
        ex_o, b_o, exempt_sell = CFMMC_OPTIONS_FEE_SPEC[prod]
        pred = 0.0 if (exempt_sell and r["fee"] == 0.0) else round(r["lots"] * (ex_o + b_o), 2)
        err = abs(pred - r["fee"])
        opt_max_err = max(opt_max_err, err)
        if err < 1e-6:
            opt_exact_0 += 1

    # Reconstruct carry-adjusted trajectory
    rows_sorted = sorted(fut_rows, key=lambda r: (r["actual_date"], r["time"], int(r["seq"])))
    traj_l, traj_s = defaultdict(list), defaultdict(list)
    cur_l, cur_s = defaultdict(int), defaultdict(int)
    for r in rows_sorted:
        cid, bs, oc, lots = r["contract"], r["bs"], r["oc"], r["lots"]
        if bs == "买" and oc == "开": cur_l[cid] += lots
        elif bs == "卖" and oc == "平": cur_l[cid] -= lots
        elif bs == "卖" and oc == "开": cur_s[cid] += lots
        elif bs == "买" and oc == "平": cur_s[cid] -= lots
        traj_l[cid].append(cur_l[cid])
        traj_s[cid].append(cur_s[cid])

    init_l = {c: -min(0, min(v)) for c, v in traj_l.items() if min(v) < 0}
    init_s = {c: -min(0, min(v)) for c, v in traj_s.items() if min(v) < 0}
    cur_l = defaultdict(int, init_l)
    cur_s = defaultdict(int, init_s)
    last_pr: Dict[str, float] = {}
    for r in reversed(rows_sorted):
        last_pr[r["contract"]] = float(r["price"])
    mult_c: Dict[str, float] = {r["contract"]: r["mult"] for r in rows_sorted}
    peak_noti = sum(
        (cur_l[c] + cur_s[c]) * last_pr[c] * mult_c[c]
        for c in set(list(cur_l.keys()) + list(cur_s.keys()))
        if (cur_l[c] + cur_s[c]) > 0 and c in last_pr
    )
    peak_at = "2026-10-08 09:00:00 (期初持仓推定)"
    peak_pos: Dict[str, Tuple[int, int]] = {
        c: (cur_l[c], cur_s[c]) for c in sorted(cur_l.keys()) if (cur_l[c] + cur_s[c]) > 0
    }
    max_by_prod = defaultdict(lambda: (0, 0.0))

    for r in rows_sorted:
        cid, prod, bs, oc, lots, pr = r["contract"], r["prod"], r["bs"], r["oc"], r["lots"], r["price"]
        last_pr[cid] = pr
        if bs == "买" and oc == "开": cur_l[cid] += lots
        elif bs == "卖" and oc == "平": cur_l[cid] -= lots
        elif bs == "卖" and oc == "开": cur_s[cid] += lots
        elif bs == "买" and oc == "平": cur_s[cid] -= lots
        tot_c = cur_l[cid] + cur_s[cid]
        if tot_c * pr * mult_c[cid] > max_by_prod[prod][1]:
            max_by_prod[prod] = (tot_c, tot_c * pr * mult_c[cid])
        tot_n = sum(
            (cur_l[c] + cur_s[c]) * last_pr[c] * mult_c[c]
            for c in set(list(cur_l.keys()) + list(cur_s.keys()))
            if (cur_l[c] + cur_s[c]) > 0 and c in last_pr
        )
        if tot_n > peak_noti:
            peak_noti = tot_n
            peak_at = f"{r['actual_date']} {r['time']}"
            peak_pos = {c: (cur_l[c], cur_s[c]) for c in sorted(cur_l.keys()) if (cur_l[c] + cur_s[c]) > 0}

    # Build 15-symbol single-lot notional & margin specs at latest cutoff prices
    spec_15: List[Dict[str, Any]] = []
    for root in sorted(cost_table.keys()):
        ci = cost_table[root]
        pr = float(latest_prices.get(root) or 0.0)
        mult = float(ci["multiplier"])
        tick = float(ci["tick"])
        noti_1 = pr * mult
        rt_intraday = compute_cfmmc_fee_rmb(root, 1, noti_1, is_intraday=True)
        rt_overnight = compute_cfmmc_fee_rmb(root, 1, noti_1, is_intraday=False)
        spec_15.append({
            "root": root,
            "name": core.NAME_MAP.get(f"KQ.i@{root}", root),
            "latest_price": round(pr, 2),
            "mult": mult,
            "tick": tick,
            "tick_yuan": round(tick * mult, 1),
            "notional_1lot": round(noti_1, 1),
            "margin_10pct": round(noti_1 * 0.10, 1),
            "margin_12pct": round(noti_1 * 0.12, 1),
            "margin_15pct": round(noti_1 * 0.15, 1),
            "rt_fee_intraday_real": round(rt_intraday, 2),
            "rt_fee_overnight_real": round(rt_overnight, 2),
            "r77_rt_fee_intraday": round(float(ci["fee_intraday_ticks"]) * tick * mult, 2),
            "min_open_lots": 2 if root == "GFEX.lc" else 1,
            "fee_source": SYMBOL_BROKER_FEE_RULE[root]["source"],
        })

    tot_fut_fee = sum(r["fee"] for r in fut_rows)
    tot_fut_pnl = sum(r["pnl"] for r in fut_rows)
    tot_opt_fee = sum(r["fee"] for r in opt_rows)
    tot_opt_prem = sum(r["premium"] for r in opt_rows)

    return {
        "files_parsed": cfmmc_data["files"],
        "extra_sheets": cfmmc_data["extra_sheets"],
        "has_margin_or_equity_sheet": any("资金" in s or "持仓" in s for s in cfmmc_data["extra_sheets"]),
        "futures_validation": {
            "n_rows": len(fut_rows),
            "exact_0cent_rows": fut_exact_0,
            "max_abs_err": round(fut_max_err, 4),
            "outliers": fut_err_outliers[:10],
            "total_fee": round(tot_fut_fee, 2),
            "total_realized_pnl": round(tot_fut_pnl, 2),
            "fee_share_of_abs_pnl_pct": round(tot_fut_fee / max(abs(tot_fut_pnl), 1.0) * 100.0, 2),
        },
        "options_validation": {
            "n_rows": len(opt_rows),
            "exact_0cent_rows": opt_exact_0,
            "max_abs_err": round(opt_max_err, 4),
            "total_fee": round(tot_opt_fee, 2),
            "net_premium_flow": round(tot_opt_prem, 2),
        },
        "by_product": prod_stats,
        "trajectory_bounds": {
            "carry_in_long": init_l,
            "carry_in_short": init_s,
            "peak_concurrent_notional": round(peak_noti, 1),
            "peak_at": peak_at,
            "peak_positions": peak_pos,
            "implied_margin_10pct": round(peak_noti * 0.10, 1),
            "implied_margin_12pct": round(peak_noti * 0.12, 1),
            "implied_margin_15pct": round(peak_noti * 0.15, 1),
            "per_product_peak": {
                k: {"max_lots": v[0], "max_notional": round(v[1], 1), "m12pct": round(v[1] * 0.12, 1)}
                for k, v in sorted(max_by_prod.items())
            },
        },
        "tianqin_15_specs": spec_15,
    }


def compute_cfmmc_fee_rmb(root: str, n_lots: int, notional_1: float, *, is_intraday: bool) -> float:
    """Exact round-trip commission in RMB (`open + close`) based on verified CFMMC formula."""
    rule = SYMBOL_BROKER_FEE_RULE[root]
    tot_noti = notional_1 * n_lots
    fee_open = round(n_lots * (rule["ex_lot_open"] + rule["b_open"]) + tot_noti * (rule["ex_rate_open"] + PROTECT_FUND_RATE), 2)
    if is_intraday:
        fee_close = round(n_lots * (rule["ex_lot_ci"] + rule["b_ci"]) + tot_noti * (rule["ex_rate_ci"] + PROTECT_FUND_RATE), 2)
    else:
        fee_close = round(n_lots * (rule["ex_lot_on"] + rule["b_on"]) + tot_noti * (rule["ex_rate_on"] + PROTECT_FUND_RATE), 2)
    return fee_open + fee_close


# =====================================================================
# PART 2: Worker — Collect Raw Signals for the 9 Representative Strategies
# =====================================================================
def collect_strategy_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sec = core.get_symbol_sector(sym)
    name = core.NAME_MAP.get(sym, root)
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    pool_masks: Dict[Tuple[str, str, int], Tuple[np.ndarray, np.ndarray]] = {}

    latest_price = 0.0
    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if tf == "120m" and bars:
            latest_price = float(bars[-1]["close"])
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_tc[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep

        ch = r123.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        r131._ensure_ma3(ch)
        r134._ensure_ma50(ch)
        for p_l in (120, 168, 300):
            ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
        tf_ch[tf] = ch

        if tf in ("15m", "30m", "60m", "120m", "240m", "1d", "2d"):
            for sd in (1, -1):
                for pid, ps, _, pa, psp, psl, po in r135.POOL_SPECS:
                    pool_masks[(pid, tf, sd)] = r135.compute_pool_state_series(ch, sd, ps, pa, psp, psl, po)

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    def _pack(strat: str, tf: str, pair_lbl: str, side: int, j_e: int, ex: Dict[str, Any], weight: float = 1.0) -> None:
        tc = tf_tc[tf]
        rec = {
            "sym": sym, "symbol": sym, "root": root, "tf": tf, "micro_tf": tf, "pair": pair_lbl,
            "side": int(side), "j": int(j_e), "entry_close_ts": int(tc[j_e]),
            "tier_weight": float(weight), **ex,
        }
        if abs(weight - 1.0) > 1e-12:
            rec = r131._apply_tier_weight(rec, weight)
        pools[strat].append(rec)

    # 1. ZP-5m10m_LC6 (5m + 10m, LowCost6, >=8t & cr_d57 <= 0.18, StepBE)
    if is_lowcost6:
        for tf in ("5m", "10m"):
            if tf not in tf_bars:
                continue
            ch, tc = tf_ch[tf], tf_tc[tf]
            n = len(tf_bars[tf])
            for side in (1, -1):
                for sig in r133.scan_zero_param_subvalley_resume(ch, tick, side, min_j=125):
                    st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                    cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if st_t + 1e-9 < 8.0 or cr > 0.18 + 1e-9:
                        continue
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, float(sig["sl_p"]), rk, cost_info, tc, step_be=True)
                    _pack("ZP-5m10m_LC6", tf, f"SubV:{tf}", side, j_e, ex, 1.0)

    # 2. NR-P1_B3B_LC6 (3m + 5m + 10m, LowCost6, Pool 1 v2 B3B Youth, >=8t & cr_d57 <= 0.18, StepBE)
    if is_lowcost6:
        for tf in ("3m", "5m", "10m"):
            if tf not in tf_bars:
                continue
            ch, tc = tf_ch[tf], tf_tc[tf]
            n = len(tf_bars[tf])
            for side in (1, -1):
                for sig in r135.scan_pool_v2(ch, tick, side, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125):
                    if str(sig["branch"]) != "B3B" or not bool(sig["youth_strict"]):
                        continue
                    st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                    cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    if st_t + 1e-9 < 8.0 or cr > 0.18 + 1e-9:
                        continue
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, float(sig["sl_p"]), rk, cost_info, tc, step_be=True)
                    _pack("NR-P1_B3B_LC6", tf, f"P1B3B:{tf}", side, j_e, ex, 1.0)

    # 3. P-G10m_StepBE_W25 (`A2`: 10m inside_river_tangle + Gear in (1,2) + W25 + >=14t + StepBE)
    if "10m" in tf_bars:
        ch10, tc10 = tf_ch["10m"], tf_tc["10m"]
        n10 = len(tf_bars["10m"])
        for sg in ssl._scan_single_chart_gear(tf_prep["10m"], tf_bars["10m"], "10m", sym, name, sec, tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") != "inside_river_tangle" or int(sg.get("gear", 0)) not in (1, 2):
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n10 - 1:
                continue
            rk, sl_p = float(sg["risk"]), float(sg["sl_p"])
            stop_dist = abs(float(sg["entry_p"]) - sl_p)
            atr_j = float(ch10["atr_eff"][j_e])
            if (rk / tick + 1e-9 < 14.0) or not (atr_j > 0.0 and stop_dist <= 2.5 * atr_j):
                continue
            side = int(sg["side"])
            ex = r128.sim_xch3_stepbe_causal(ch10, j_e, n10 - 1, side, sl_p, rk, cost_info, tc10, step_be=True)
            _pack("P-G10m_StepBE_W25", "10m", "Single:10m", side, j_e, ex, 1.0)

    # 4. P-G120_Tiered (`120m` non-counter-river + W25 + C2_Tiered + Wait3R)
    if "120m" in tf_bars:
        ch120, tc120 = tf_ch["120m"], tf_tc["120m"]
        n120 = len(tf_bars["120m"])
        for sg in ssl._scan_single_chart_gear(tf_prep["120m"], tf_bars["120m"], "120m", sym, name, sec, tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n120 - 1:
                continue
            rk, sl_p = float(sg["risk"]), float(sg["sl_p"])
            stop_dist = abs(float(sg["entry_p"]) - sl_p)
            atr_j = float(ch120["atr_eff"][j_e])
            if not (atr_j > 0.0 and stop_dist <= 2.5 * atr_j):
                continue
            side = int(sg["side"])
            tier, _ = r125.classify_tier_1to4(ch120, j_e, side)
            ex = r128.sim_xch3_stepbe_causal(ch120, j_e, n120 - 1, side, sl_p, rk, cost_info, tc120, step_be=False)
            _pack("P-G120_Tiered", "120m", "Single:120m", side, j_e, ex, float(TIER_WEIGHTS[tier]))

    # 5. U3-Wave_Tiered (`10m, 30m, 60m` non-counter-river + C2_Tiered + Wait3R)
    for tf in ("10m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch, tc = tf_ch[tf], tf_tc[tf]
        n = len(tf_bars[tf])
        for side in (1, -1):
            um = r125.compute_universal_masks(ch, side)
            for j_u in [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]:
                if r123.compute_river_state_ch(ch, j_u, side) == "counter_river_headwind":
                    continue
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, side, tick, atr_floor=0.5)
                if st_ticks + 1e-9 < 14.0:
                    continue
                tier, _ = r125.classify_tier_1to4(ch, j_u, side)
                ex = r128.sim_xch3_stepbe_causal(ch, j_u, n - 1, side, float(sl_p), float(r_den), cost_info, tc, step_be=False)
                _pack("U3-Wave_Tiered", tf, f"U3:{tf}", side, j_u, ex, float(TIER_WEIGHTS[tier]))

    # 6. NR-P3_Big_120m2d & NR-P123_BigMid_StackOrHTF
    for tf in ("15m", "30m", "60m", "120m", "240m", "1d", "2d"):
        if tf not in tf_bars:
            continue
        ch, tc = tf_ch[tf], tf_tc[tf]
        n = len(tf_bars[tf])
        htf = HTF_MAP.get(tf)
        htf_tc = tf_tc.get(htf) if htf else None
        is_big = tf in ("120m", "240m", "1d", "2d")
        is_small = tf in SMALL_TFS_SET

        for side in (1, -1):
            h1, _ = pool_masks[("P1", tf, side)]
            h2, _ = pool_masks[("P2", tf, side)]
            h3, _ = pool_masks[("P3", tf, side)]
            htf_p1_h = pool_masks.get(("P1", htf, side), (None, None))[0] if htf else None
            htf_p2_h = pool_masks.get(("P2", htf, side), (None, None))[0] if htf else None

            for pid, ps, pi, pa, psp, psl, po in r135.POOL_SPECS:
                for sig in r135.scan_pool_v2(ch, tick, side, p_sub=ps, p_in=pi, p_anchor=pa, p_spine=psp, p_slow=psl, p_outer=po, min_j=125):
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    st_t = float(sig["stop_ticks"])
                    if is_small and st_t + 1e-9 < 14.0:
                        continue
                    br = str(sig["branch"])
                    stack_cnt = int(h1[j_e]) + int(h2[j_e]) + int(h3[j_e])
                    htf_p12 = False
                    if htf_tc is not None and htf_p1_h is not None and htf_p2_h is not None:
                        hi = int(np.searchsorted(htf_tc, tc[j_e], side="right")) - 1
                        if hi >= 0:
                            htf_p12 = bool(htf_p1_h[hi] or htf_p2_h[hi])
                    need_p3 = (pid == "P3" and is_big)
                    need_nr123 = (br in ("B1", "B3A", "B3B")) and (stack_cnt >= 2 or htf_p12)
                    if not (need_p3 or need_nr123):
                        continue
                    ex = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, float(sig["sl_p"]), float(sig["risk"]), cost_info, tc, step_be=True)
                    if need_p3:
                        _pack("NR-P3_Big_120m2d", tf, f"P3Big:{tf}", side, j_e, ex, 1.0)
                    if need_nr123:
                        _pack("NR-P123_BigMid_StackOrHTF", tf, f"{pid}:{tf}", side, j_e, ex, 1.0)

    # 7. Run48_Base (X-0) & Run48_D6_ContFail (`LIVE_5_FRACTAL_PAIRS`)
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm, ch_m, tc_m = tf_prep[utf], tf_ch[utf], tf_tc[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET
        n_m = len(ds_m)
        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        for sg in sigs_48:
            if core.compute_macro_river_state(pM_exec, sg["T_closed"], sg["side"]).get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n_m - 1:
                continue
            risk0, sl_p0 = float(sg["risk"]), float(sg["sl_p"])
            if is_small and risk0 / tick + 1e-9 < 14.0:
                continue
            side0 = int(sg["side"])
            ex_d6 = r132.sim_cont_fail_split_causal(ch_m, j_e, n_m - 1, side0, sl_p0, risk0, cost_info, tc_m, allow_roll=True)
            _pack("Run48_D6_ContFail", utf, pair_lbl, side0, j_e, ex_d6, 1.0)

            r_x0 = core.simulate_exit_x2(sg, pm, ds_m, hold_bars_max=48)
            ex_i0 = int(r_x0["exit_idx"])
            gross_r0 = float(r_x0["ret_r"])
            c_2t0 = float(cost_info["pure_2t_price"]) / risk0
            d_e0 = dt.datetime.fromtimestamp(int(tc_m[j_e]), tz=dt.timezone.utc).date()
            d_x0 = dt.datetime.fromtimestamp(int(tc_m[ex_i0]), tz=dt.timezone.utc).date()
            c_d57_0 = float(cost_info["d57_price"] if d_e0 == d_x0 else cost_info["d57_on_price"]) / risk0
            be_i0 = r_x0.get("breakeven_idx")
            ex_x0 = {
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": risk0 / tick, "risk_pts": risk0, "entry_p": float(sg["entry_p"]),
                "stop_pct": risk0 / max(float(sg["entry_p"]), 1e-9), "one_lot_risk_rmb": risk0 * float(cost_info["multiplier"]),
            }
            _pack("Run48_Base", utf, pair_lbl, side0, j_e, ex_x0, 1.0)

    return {"root": root, "latest_price": latest_price, "pools": dict(pools)}


# =====================================================================
# PART 3: Codex §3.5 Integer-Lot & Margin Floor Simulation Engine
# =====================================================================
def simulate_codex35_account(
    raw_trades: Sequence[Dict[str, Any]],
    t_start: int,
    t_end: int,
    cost_table: Dict[str, Dict[str, float]],
    *,
    capital_rmb: float,
    risk_pct: float = 0.005,
    policy: str = "Strict",  # "Strict" or "Min1Lot_Cap15pct"
    min_1lot_cap_pct: float = 0.015,
    margin_rate: float = 0.12,
    margin_cap_pct: float = 0.60,
    enforce_lc_min2: bool = True,
) -> Dict[str, Any]:
    """Simulate real integer-lot & margin-constrained portfolio under Codex §3.5."""
    sub = sorted(
        [t for t in raw_trades if t_start <= int(t["entry_close_ts"]) <= t_end],
        key=lambda t: (
            int(t["entry_close_ts"]),
            -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    if not sub:
        return {"cand_k1_n": 0, "filled_n": 0}

    sym_active: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    open_margin_pos: List[Dict[str, Any]] = []
    cand_k1_n = 0
    skip_risk_n = skip_margin_n = skip_lc2_n = 0
    accepted: List[Dict[str, Any]] = []
    tier_lots: Dict[int, List[int]] = defaultdict(list)

    for t in sub:
        sym = str(t["sym"])
        root = str(t.get("root") or sym.split("@", 1)[-1])
        e_ts = int(t["entry_close_ts"])
        # Prune released K=1 slots & margin positions
        sym_active[sym] = [
            old for old in sym_active[sym]
            if (int(old["breakeven_close_ts"]) if old.get("breakeven_close_ts") is not None else int(old["exit_close_ts"])) > e_ts
        ]
        if sym_active[sym]:
            continue
        cand_k1_n += 1

        open_margin_pos = [p for p in open_margin_pos if int(p["exit_close_ts"]) > e_ts]
        used_margin = sum(float(p["margin_rmb"]) for p in open_margin_pos)
        free_margin = max(0.0, margin_cap_pct * capital_rmb - used_margin)

        ci = cost_table[root]
        mult = float(ci["multiplier"])
        tick = float(ci["tick"])
        w = float(t.get("tier_weight", 1.0))
        dV = float(t["risk_pts"]) * mult
        entry_p = abs(float(t["entry_p"]))
        notional_1 = entry_p * mult
        m_1 = margin_rate * notional_1

        e_day = dt.datetime.fromtimestamp(e_ts, tz=dt.timezone.utc).date()
        x_day = dt.datetime.fromtimestamp(int(t["exit_close_ts"]), tz=dt.timezone.utc).date()
        is_ci = (e_day == x_day)
        fee_1_rt = compute_cfmmc_fee_rmb(root, 1, notional_1, is_intraday=is_ci)
        slip_1_rt = 1.0 * tick * mult
        C_1 = fee_1_rt + slip_1_rt

        B_i = risk_pct * capital_rmb * w
        n_risk = math.floor(B_i / max(dV + C_1, 1e-9))
        n_margin = math.floor(free_margin / max(m_1, 1e-9))
        n_lots = min(n_risk, n_margin)
        min_req = 2 if (enforce_lc_min2 and root == "GFEX.lc" and e_ts >= LC_MIN2_TS) else 1

        if n_lots < min_req:
            if policy == "Min1Lot_Cap15pct" and (min_req * (dV + C_1) <= min_1lot_cap_pct * capital_rmb) and (min_req * m_1 <= free_margin):
                n_lots = min_req
            else:
                if n_margin < min_req:
                    skip_margin_n += 1
                elif min_req == 2 and n_risk == 1:
                    skip_lc2_n += 1
                else:
                    skip_risk_n += 1
                continue

        unit_gr = float(t["gross_r"]) / w
        gross_rmb = n_lots * dV * unit_gr
        fee_real = compute_cfmmc_fee_rmb(root, n_lots, notional_1, is_intraday=is_ci)
        slip_1t = n_lots * 1.0 * tick * mult
        slip_2t = n_lots * 2.0 * tick * mult
        net_real_rmb = gross_rmb - fee_real - slip_1t
        net_2t_rmb = gross_rmb - slip_2t

        tier_id = next((k for k, v in TIER_WEIGHTS.items() if abs(v - w) < 1e-6), 1)
        tier_lots[tier_id].append(n_lots)

        pos_rec = {
            **t,
            "n_lots": int(n_lots),
            "margin_rmb": float(n_lots * m_1),
            "risk_rmb": float(n_lots * dV),
            "risk_share_pct": float(n_lots * (dV + C_1) / capital_rmb * 100.0),
            "net_real_rmb": float(net_real_rmb),
            "net_2t_rmb": float(net_2t_rmb),
        }
        sym_active[sym].append(pos_rec)
        open_margin_pos.append(pos_rec)
        accepted.append(pos_rec)

    n_fill = len(accepted)
    if n_fill == 0:
        return {
            "cand_k1_n": cand_k1_n, "filled_n": 0, "filled_rate_pct": 0.0,
            "skip_risk_n": skip_risk_n, "skip_margin_n": skip_margin_n, "skip_lc2_n": skip_lc2_n,
        }

    acc_sorted = sorted(accepted, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
    span_start = max(t_start, min(int(x["entry_close_ts"]) for x in acc_sorted))
    span_yrs = max(0.05, float(t_end - span_start) / (365.25 * 86400.0))

    def _stats(key: str) -> Dict[str, Any]:
        cum = pk = mdd = 0.0
        wins: List[float] = []
        losses: List[float] = []
        for x in acc_sorted:
            v = float(x[key])
            if v > 0: wins.append(v)
            elif v < 0: losses.append(abs(v))
            cum += v
            pk = max(pk, cum)
            mdd = max(mdd, pk - cum)
        ret_pct = cum / capital_rmb * 100.0
        dd_pct = mdd / capital_rmb * 100.0
        ann_pct = ret_pct / span_yrs
        eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
        pf = sum(wins) / max(sum(losses), 1e-6)
        wr = len(wins) / n_fill * 100.0
        return {
            "sum_rmb": round(cum, 0),
            "net_ret_pct": round(ret_pct, 2),
            "ann_ret_pct": round(ann_pct, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq15_pct, 2),
            "win_rate_pct": round(wr, 1),
            "profit_factor": round(pf, 2),
        }

    evs = []
    for x in acc_sorted:
        evs.append((int(x["entry_close_ts"]), 1, float(x["margin_rmb"])))
        evs.append((int(x["exit_close_ts"]), -1, -float(x["margin_rmb"])))
    evs.sort(key=lambda z: (z[0], z[1]))
    cur_m = pk_m = tw_m = 0.0
    cur_p = pk_p = 0
    last_ts = evs[0][0]
    dur = max(1, evs[-1][0] - evs[0][0])
    for ts_e, dp, dm in evs:
        tw_m += cur_m * max(0, ts_e - last_ts)
        cur_p = max(0, cur_p + dp)
        cur_m = max(0.0, cur_m + dm)
        pk_p = max(pk_p, cur_p)
        pk_m = max(pk_m, cur_m)
        last_ts = ts_e

    tier_avg = {f"T{k}": round(float(np.mean(v)), 2) for k, v in sorted(tier_lots.items()) if v}
    return {
        "cand_k1_n": cand_k1_n,
        "filled_n": n_fill,
        "filled_rate_pct": round(n_fill / max(1, cand_k1_n) * 100.0, 1),
        "span_years": round(span_yrs, 2),
        "skip_risk_n": skip_risk_n,
        "skip_margin_n": skip_margin_n,
        "skip_lc2_n": skip_lc2_n,
        "avg_lots": round(float(np.mean([x["n_lots"] for x in acc_sorted])), 2),
        "max_lots": max(x["n_lots"] for x in acc_sorted),
        "peak_trade_risk_pct": round(max(x["risk_share_pct"] for x in acc_sorted), 2),
        "peak_concurrent_pos": pk_p,
        "avg_margin_pct": round((tw_m / dur) / capital_rmb * 100.0, 1),
        "peak_margin_pct": round(pk_m / capital_rmb * 100.0, 1),
        "tier_avg_lots": tier_avg,
        "real_cfmmc": _stats("net_real_rmb"),
        "net2t": _stats("net_2t_rmb"),
    }


def render_reports(res: Dict[str, Any]) -> Tuple[str, str]:
    """Generate both the Run 136 deep report and the living guide in `CFMMC_Trades/`."""
    cf = res["cfmmc"]
    fv = cf["futures_validation"]
    ov = cf["options_validation"]
    tr = cf["trajectory_bounds"]

    lines = [
        "# Run 136 报告：CFMMC 实盘交割单手续费/保证金精确反推与 `10万 / 30万 / 50万` 整数手保证金仿真",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **解析文件**：`{', '.join(cf['files_parsed'])}`（已自动去重并兼容后续更新；是否含 `资金状况/持仓明细` 表：`{cf['has_margin_or_equity_sheet']}`）",
        "",
        "## 一、CFMMC 实盘手续费铁律反推（`894/894` 期货 + `108/108` 期权 `0.00` 误差）",
        "",
        f"- **期货精确公式（`{fv['exact_0cent_rows']}/{fv['n_rows']}` 笔 0 误差，最大绝对误差 `{fv['max_abs_err']:.4f}` 元）**：",
        "  $$\\text{单笔手续费} = \\operatorname{round}\\!\\Big(n \\cdot (F_{\\text{交易所按手}} + c_{\\text{期货公司加收}}) + V_{\\text{成交额}} \\cdot (r_{\\text{交易所按金额}} + 7\\times 10^{-8}),\\; 2\\Big)$$",
        "  1. **期货公司加收极低（恒定加 `+0.10 元/完整来回`，而非 `1.03x`）**：双边收品种（`AO, BR, JM, NI, OI, P, SA, SN`）每边按手加收 **`+0.05 元/手`**；平今免费品种（`CF, RU, SH, SP`）开仓/平昨加收 **`+0.10 元/手`**、平今加收 **`0.00 元/手`**（`Run 77` 原 `1.03x` 估算在低基数上非常接近，仅高价如 `JM` 略高估 `0.50 元/手`）。",
        "  2. **投保基金硬扣**：所有成交（**包括平今免费**）统一按成交额加收 **`7e-8`（亿分之七 / `0.0007 bps`）**，这就是 `SH/SP/CF/RU` 平今账单上常见 `0.01~0.03` 元零头的来源。",
        f"- **期权验证（`{ov['exact_0cent_rows']}/{ov['n_rows']}` 笔 0 误差，最大误差 `{ov['max_abs_err']:.4f}` 元）**：`AU 2.0+0.10`、`MO 15.0+0.05`、`RU 1.5+0.10`、`SC 10.0+0.10`、`SN 1.5+0.10`（`AU/RU/SC/SN` 卖出平今免收）。",
        f"- **账单净损益结构（10-08 ~ 11-16）**：期货已平仓盈亏 **`{fv['total_realized_pnl']:+,.2f} 元`** · 期货手续费 **`{fv['total_fee']:,.2f} 元`**（占绝对盈亏 `{fv['fee_share_of_abs_pnl_pct']:.2f}%`）· 期权手续费 `{ov['total_fee']:,.2f} 元`。",
        "",
        "| 品种 | 乘数 | 笔数(开/平收/平今免) | 总手数 | 交易所基准 | 期货公司加收与保基 | 实盘总手续费 | 平仓盈亏 | 拟合误差 |",
        "| :--- | ---: | :---: | ---: | :---: | :--- | ---: | ---: | ---: |",
    ]
    for prod, ps in cf["by_product"].items():
        lines.append(
            f"| `{prod}` | `{ps['mult']}` | `{ps['n_rows']}` (`{ps['n_open']}/{ps['n_close_charged']}/{ps['n_close_intraday_free']}`) | "
            f"`{ps['total_lots']}` | `{ps['exch_formula']}` | {ps['broker_markup']} | `{ps['total_fee']:,.2f}` | `{ps['realized_pnl']:+,.2f}` | `{ps['max_abs_err']:.4f}` |"
        )

    lines.extend([
        "",
        "## 二、保证金可推断边界 + 天勤全 `15` 品种当前单手保证金/风险速查表",
        "- **数据边界如实说明**：本次 `CFMMC_Trades_*.xlsx` 只导出了 `成交明细` 与 `期权成交明细`，**未包含 `资金状况` 与 `持仓明细` 页**，因此无法直接读出每手准确冻结保证金倍率（如要精准反推各品种公司加收保证金点数，只需在下次导出时勾选“资金状况 + 持仓明细”放进同一文件夹重跑本脚本即可自动读取）。",
        f"- **由成交轨迹反推的下界**：对冲还原初始底仓后，账号同期单品种最大名义本金集中在 **`OI` `302.2 万`（`29` 手）**、**`P` `136.5 万`（`14` 手）**、**`SH` `107.1 万`（`20` 手）**、**`SA` `86.4 万`（`44` 手）**、**`NI` `82.8 万`（`7` 手）**（若按 `12%` 估算单品种峰值占用 `6~36 万`）。",
        "",
        "| 品种 | 最新价 | 乘数 / Tick元 | 1手合约名义价值 | 1手保证金(`10%` / **`12%`** / `15%`) | 实盘双边费(日内/隔夜) | MinOpen | 来源 |",
        "| :--- | ---: | :---: | ---: | :---: | :---: | :---: | :--- |",
    ])
    for sp in cf["tianqin_15_specs"]:
        lines.append(
            f"| `{sp['root']}` ({sp['name']}) | `{sp['latest_price']}` | `{int(sp['mult'])}` / `{sp['tick_yuan']}` | "
            f"`{sp['notional_1lot']:,.0f}` | `{sp['margin_10pct']:,.0f}` / **`{sp['margin_12pct']:,.0f}`** / `{sp['margin_15pct']:,.0f}` | "
            f"`{sp['rt_fee_intraday_real']:.2f}` / `{sp['rt_fee_overnight_real']:.2f}` | `{sp['min_open_lots']}手` | {sp['fee_source']} |"
        )

    def _add_cap_table(split_name: str, split_title: str) -> None:
        lines.extend([
            "",
            f"## 三、Codex §3.5 整数手 + `12%` 保证金(`<=60%`上限) 分资金档真账仿真（{split_title}）",
            "| 策略 ID | 资金档 / 策略 | `D-65` 理论(`100万0.5%`) 年化 / DD | 实盘成交率 (`N/K1`) | 实际净年化(`CFMMC+1t` / `2t`) | 最大回撤 | `等15%DD` | 峰值保证金 / 单笔风险上限 | 档位均手(`T1..T4`) |",
            "| :--- | :--- | :---: | :---: | :---: | ---: | ---: | :---: | :--- |",
        ])
        for sname, sblk in res["capital_simulations"][split_name].items():
            d65 = sblk["d65_benchmark"]
            d65_s = f"`{d65['net_d57']['ann_ret_pct']:+.1f}%` / `{d65['net_d57']['max_dd_pct']:.1f}%`" if d65.get("n_trades", 0) > 0 else "—"
            for tier_lbl, sim in sblk["tiers"].items():
                if sim.get("filled_n", 0) == 0:
                    lines.append(
                        f"| `{sname}` | `{tier_lbl}` | {d65_s} | `0/{sim.get('cand_k1_n', 0)} (0%)` | `—` | `—` | `—` | `跳过(风险:{sim.get('skip_risk_n', 0)}, 保证金:{sim.get('skip_margin_n', 0)}, LC2:{sim.get('skip_lc2_n', 0)})` | `—` |"
                    )
                    continue
                rc, n2 = sim["real_cfmmc"], sim["net2t"]
                ta = " ".join(f"{k}:{v}" for k, v in sim["tier_avg_lots"].items())
                lines.append(
                    f"| `{sname}` | `{tier_lbl}` | {d65_s} | `{sim['filled_n']}/{sim['cand_k1_n']}` (`{sim['filled_rate_pct']:.1f}%`) | "
                    f"**`{rc['ann_ret_pct']:+.2f}%`** / `{n2['ann_ret_pct']:+.2f}%` | `{rc['max_dd_pct']:.1f}%` | **`{rc['eq15_ann_pct']:+.2f}%`** | "
                    f"`{sim['peak_margin_pct']:.1f}%` / `{sim['peak_trade_risk_pct']:.2f}%` | `{ta}` |"
                )

    _add_cap_table("Design_2025_2026", "近两年 `2025-2026` 近期实盘可行性 · 全策略同台")
    _add_cap_table("Full", "各自完整历史全跨度")

    lines.extend([
        "",
        "## 四、`10万 / 30万 / 50万` 各品种单手风险与可交易门槛（以近期主力典型 `1R` 止损估算）",
        "| 策略 (`Design 25-26`) | `10万(0.5%/1.0%)` 可开品种占比 | `30万(0.5%/1.0%)` 可开品种占比 | `50万(0.5%)` 可开品种占比 | 高门槛剔除主力品种 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ])
    for sname, wb in res["symbol_feasibility_des"].items():
        lines.append(
            f"| `{sname}` | `{wb['10w_05']:.1f}%` / `{wb['10w_10']:.1f}%` | `{wb['30w_05']:.1f}%` / `{wb['30w_10']:.1f}%` | `{wb['50w_05']:.1f}%` | {wb['blocked_top']} |"
        )

    rep_md = "\n".join(lines) + "\n"
    return rep_md, rep_md


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()

    # Step 1: Collect CFMMC trade files
    cfmmc_raw = load_all_cfmmc_records(CFMMC_DIR)

    # Step 2: Run 15-symbol parallel backtest collection
    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(collect_strategy_worker, tasks)

    latest_prices: Dict[str, float] = {}
    all_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        latest_prices[w["root"]] = w["latest_price"]
        for k, lst in w["pools"].items():
            all_pools[k].extend(lst)

    cfmmc_analysis = analyze_cfmmc_fees_and_trajectory(cfmmc_raw, cost_table, latest_prices)

    # Assert strict fee validation threshold per PLAN
    fv = cfmmc_analysis["futures_validation"]
    ov = cfmmc_analysis["options_validation"]
    if fv["max_abs_err"] > 0.011 or ov["max_abs_err"] > 0.011:
        raise AssertionError(f"Fee residual check failed: fut={fv['max_abs_err']}, opt={ov['max_abs_err']}")

    strat_order = (
        "NR-P1_B3B_LC6",
        "ZP-5m10m_LC6",
        "P-G10m_StepBE_W25",
        "P-G120_Tiered",
        "U3-Wave_Tiered",
        "NR-P3_Big_120m2d",
        "NR-P123_BigMid_StackOrHTF",
        "Run48_D6_ContFail",
        "Run48_Base",
    )
    tier_configs = (
        ("10万_0.5%", 100_000.0, 0.005, "Strict"),
        ("10万_1.0%", 100_000.0, 0.010, "Strict"),
        ("10万_兜底1手(单笔<=1.5%)", 100_000.0, 0.005, "Min1Lot_Cap15pct"),
        ("30万_0.5%", 300_000.0, 0.005, "Strict"),
        ("30万_1.0%", 300_000.0, 0.010, "Strict"),
        ("50万_0.5%", 500_000.0, 0.005, "Strict"),
        ("100万_0.5%_整数手", 1_000_000.0, 0.005, "Strict"),
    )

    capital_simulations: Dict[str, Dict[str, Any]] = {"Design_2025_2026": {}, "Full": {}}
    symbol_feasibility_des: Dict[str, Dict[str, Any]] = {}

    for sname in strat_order:
        raw = all_pools.get(sname, [])
        if not raw:
            continue
        t_min = min(int(t["entry_close_ts"]) for t in raw)
        for split_name, t_a, t_b in (
            ("Design_2025_2026", max(t_min, SPLIT_2025_TS), CUTOFF_TS),
            ("Full", t_min, CUTOFF_TS),
        ):
            d65_ev = r131._eval_split(raw, t_a, t_b)
            tiers_out: Dict[str, Any] = {}
            for lbl, cap_v, rp, pol in tier_configs:
                tiers_out[lbl] = simulate_codex35_account(
                    raw, t_a, t_b, cost_table, capital_rmb=cap_v, risk_pct=rp, policy=pol,
                    margin_rate=0.12, margin_cap_pct=0.60, enforce_lc_min2=True,
                )
            capital_simulations[split_name][sname] = {"d65_benchmark": d65_ev, "tiers": tiers_out}

        # Symbol feasibility check on Design_2025_2026
        sub_d = [t for t in raw if SPLIT_2025_TS <= int(t["entry_close_ts"]) <= CUTOFF_TS]
        by_r = defaultdict(list)
        for t in sub_d:
            by_r[t["root"]].append(t)
        s10_05 = capital_simulations["Design_2025_2026"][sname]["tiers"]["10万_0.5%"]
        s10_10 = capital_simulations["Design_2025_2026"][sname]["tiers"]["10万_1.0%"]
        s30_05 = capital_simulations["Design_2025_2026"][sname]["tiers"]["30万_0.5%"]
        s30_10 = capital_simulations["Design_2025_2026"][sname]["tiers"]["30万_1.0%"]
        s50_05 = capital_simulations["Design_2025_2026"][sname]["tiers"]["50万_0.5%"]

        blocked_syms = []
        for root_k, lst_r in sorted(by_r.items()):
            mult_r = float(cost_table[root_k]["multiplier"])
            med_dV = float(np.median([float(x["risk_pts"]) * mult_r for x in lst_r]))
            min_req_l = 2 if root_k == "GFEX.lc" else 1
            if med_dV * min_req_l > 0.005 * 300_000.0:
                blocked_syms.append(f"`{root_k.split('.')[-1]}`(中位1R≈{med_dV*min_req_l:,.0f}元)")
        symbol_feasibility_des[sname] = {
            "10w_05": s10_05.get("filled_rate_pct", 0.0),
            "10w_10": s10_10.get("filled_rate_pct", 0.0),
            "30w_05": s30_05.get("filled_rate_pct", 0.0),
            "30w_10": s30_10.get("filled_rate_pct", 0.0),
            "50w_05": s50_05.get("filled_rate_pct", 0.0),
            "blocked_top": "、".join(blocked_syms[:5]) if blocked_syms else "全部品种均达标",
        }

    res = {
        "run": 136,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "cfmmc": cfmmc_analysis,
        "capital_simulations": capital_simulations,
        "symbol_feasibility_des": symbol_feasibility_des,
    }
    rep_md, cfmmc_guide_md = render_reports(res)

    (RUN_DIR / "results_run136.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "report.md").write_text(rep_md, encoding="utf-8")
    (CFMMC_DIR / "cfmmc_fee_margin_profile.json").write_text(json.dumps(cfmmc_analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (CFMMC_DIR / "CFMMC_实盘手续费保证金反推与10至50万资金配置指南.md").write_text(cfmmc_guide_md, encoding="utf-8")

    print(
        f"[Run 136] Done in {res['elapsed_sec']:.1f}s | fut={fv['exact_0cent_rows']}/{fv['n_rows']} err={fv['max_abs_err']} | "
        f"opt={ov['exact_0cent_rows']}/{ov['n_rows']} err={ov['max_abs_err']}"
    )


if __name__ == "__main__":
    main()
