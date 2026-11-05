"""Five fixed dual-engine modes over all 15 Tianqin indexes and eight levels.

Run with Python -B; this module also suppresses bytecode before read-only imports.
No network/collector/service/cache writes. Only new experiment outputs here.
"""
from __future__ import annotations

import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import sys
sys.dont_write_bytecode=True
import argparse
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from dual_engine import (ROOT, TIMEFRAMES, HTF_MAP, ENGINE_VERSION, data_adapter,
                         load_dataset,load_resources,detect_frame,mtf_context,epoch)
from dual_simulation import simulate,summarize,EXIT_MODE

MODES=("Baseline_A_SweetScorer","Baseline_B_e08_Adaptive","Combo_1_Union_Priority",
       "Combo_2_MTF_Highway_Filter","Combo_3_MTF_Plus_DoubleEngine")
COSTS=(0,2,5,10)
EXPECTED_SYMBOLS=("KQ.i@CFFEX.IM","KQ.i@CZCE.OI","KQ.i@CZCE.SA","KQ.i@CZCE.SH",
                  "KQ.i@DCE.jm","KQ.i@DCE.lh","KQ.i@DCE.p","KQ.i@GFEX.lc",
                  "KQ.i@INE.sc","KQ.i@SHFE.ao","KQ.i@SHFE.br","KQ.i@SHFE.ni",
                  "KQ.i@SHFE.ru","KQ.i@SHFE.sp","SSE.000852")


def selected_signals(frame,htf,mode):
    out=[]
    for (t,s),e in sorted(frame["events"].items()):
        a,b=e["a_action"],e["b_action"]
        ctx=mtf_context(frame,htf,t,s)
        small=frame["dataset"]["timeframe"] in HTF_MAP
        if mode==MODES[0]:ok=a
        elif mode==MODES[1]:ok=b
        elif mode==MODES[2]:ok=a or b
        elif mode==MODES[3]:ok=(a or b) and ctx["htf_aligned"]
        elif mode==MODES[4]:ok=(b or a and (not small or e["a_score"]>=0.90)) and ctx["htf_aligned"]
        else:raise ValueError(mode)
        if ok:out.append({**e,"mtf_context":ctx})
    return out


def run_symbol(symbol,max_bars=0,resources=None):
    r=resources if resources is not None else load_resources();frames={};coverage=[];errors=[]
    for tf in TIMEFRAMES:
        t0=time.monotonic()
        try:
            ds=load_dataset(ROOT,symbol,tf)
            if not ds["bars"]:raise ValueError("empty dataset")
            if max_bars:ds["bars"]=ds["bars"][-max_bars:]
            f=detect_frame(ds,r,include_watch=True);frames[tf]=f
            cov={"symbol":symbol,"timeframe":tf,"status":"completed",
                 "dataset_id":ds.get("dataset_id"),"source_paths":[str(Path(p).relative_to(ROOT)) for p in ds.get("source_paths",[])],
                 "source_metadata":ds.get("source_metadata"),"source_status":ds.get("status"),
                 "review_flags":ds.get("review_flags"),"admission":ds.get("research_admission"),
                 "clock_audit":dict(Counter(x["bar_close_method"] for x in ds["bars"])),
                 "first_open_utc":ds["bars"][0]["bar_open_time"],"last_close_utc":ds["bars"][-1]["bar_close_time"],
                 "first_source_time":ds["bars"][0].get("source_time"),"last_source_time":ds["bars"][-1].get("source_time"),
                 **f["stats"],"events_by_source_tier":dict(Counter(e["engine_source"]+"/"+e["tier"] for e in f["events"].values())),
                 "elapsed_seconds":round(time.monotonic()-t0,2)}
            coverage.append(cov)
            print(f"dataset {symbol} {tf}: {f['stats']['bars']} bars, {len(f['events'])} events ({cov['elapsed_seconds']}s)",flush=True)
        except Exception as exc:
            errors.append({"symbol":symbol,"timeframe":tf,"error":repr(exc)})
            coverage.append({"symbol":symbol,"timeframe":tf,"status":"error","error":repr(exc)})
    per_tf={}
    for tf,f in frames.items():
        per_tf[tf]={}
        for mode in MODES:
            sigs=selected_signals(f,frames.get(HTF_MAP.get(tf)),mode)
            sim=simulate(f,sigs)
            per_tf[tf][mode]={**sim,"signal_count":len(sigs),
                             "signal_sources":dict(Counter(e["engine_source"] for e in sigs))}
    data_adapter.clear_caches()
    return {"symbol":symbol,"coverage":coverage,"errors":errors,"by_timeframe":per_tf}


def all_trades(results,mode,*,symbol=None,tf=None):
    return [tr for r in results if symbol is None or r["symbol"]==symbol
            for timeframe,vm in r["by_timeframe"].items() if tf is None or tf==timeframe
            for tr in vm[mode]["trades"]]


def table(rows):
    lines=["| 模式 | 笔数 | 胜率 | 单笔均益 | 逐笔收益相加 | PF | 盈亏比 |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for label,st in rows:
        fmt=lambda v:"—" if v is None else f"{v:.2f}"
        lines.append(f"| {label} | {st['count']} | {st['win_rate']*100:.1f}% | {st['avg_ret_pct']*100:.3f}% | {st['sum_ret_pct']*100:.2f}% | {fmt(st['profit_factor'])} | {fmt(st['payoff_ratio'])} |")
    return "\n".join(lines)


def report(payload):
    primary=payload['summary'];cost5=payload['cost_sensitivity']['5'];cost10=payload['cost_sensitivity']['10']
    fmt_pf=lambda st:'—' if st['profit_factor'] is None else f"{st['profit_factor']:.3f}"
    result_text=(f"**实际结果：A {primary[MODES[0]]['count']}笔/PF {fmt_pf(primary[MODES[0]])}，"
                 f"B {primary[MODES[1]]['count']}笔/PF {fmt_pf(primary[MODES[1]])}，"
                 f"并集 {primary[MODES[2]]['count']}笔/PF {fmt_pf(primary[MODES[2]])}，"
                 f"MTF并集 {primary[MODES[3]]['count']}笔/PF {fmt_pf(primary[MODES[3]])}，"
                 f"MTF分工 {primary[MODES[4]]['count']}笔/PF {fmt_pf(primary[MODES[4]])}。** "
                 "并集扩大了交易数量；本轮MTF过滤没有在总表毛PF上超过B基线或简单并集。该比较没有统计显著性检验，不能将排序解释为未来优势。")
    cost_text=("往返5bps假设下，五模式PF依次为 "+" / ".join(fmt_pf(cost5[m]) for m in MODES)+
               "；10bps下依次为 "+" / ".join(fmt_pf(cost10[m]) for m in MODES)+
               "。结果对交易成本敏感。60m及以上三组合交易完全相同，不能用含大周期的整体PF证明小周期MTF有效。")
    out=["# 双引擎与多周期联立回测：事后冻结模型探索实验", "",
         f"生成时间：{payload['generated_at']}。覆盖 {payload['completed_datasets']}/{payload['expected_datasets']} 数据集，共 {payload['total_bars']:,} 根 K 线。",
         "", "## 可作出的结论与限制", "",result_text,"",cost_text,"",
         "本轮完成了五种固定模式的同口径比较。结果属于事后模型与参数的历史探索，不能证明策略有效、独立样本外盈利、真实账户收益或可执行成交。成本表是归一价格收益的假设敏感性。加权指数不可直接成交；中证1000现货指数也不可直接交易。",
         "模型训练于 `"+str(payload['resources']['trained_at'])+"`。所有之前的历史行情均使用这份事后冻结模型，K 模板同样来自当前标注；生产匹配器仅排除同品种覆盖区间重叠，未排除未来创建的其他模板。没有将±5根标签排除等同于时间样本外检验。没有重训、改标签或搜索阈值。",
         "", "## 固定口径", "",
         "- A：V5 修正得分 ≥0.85，同时通过 S存在、距离[0,0.8]ATR、回调1~3、同色少于3根、顺势实体≥0.30ATR且实体占比≥0.45。替换V4已标准化的甜区坐标后再施加硬logit惩罚。",
         "- B：只读调用 `run_p_fixed_comparison.compute_fixed_variants` 的真实 `6_adaptive_depth_sync`，保留episode latch。旧6号深分支是原五线转向数量增加≥2并守MA20，并未额外强制MA5与MA10同时转向；不会将文案近似当作新算法。",
         "- 并集：A≥0.85或B，同柱同方向合并；同柱双向冲突整柱跳过。同周期持仓期间信号忽略，不同周期、品种独立模拟。没有共用组合资金约束。",
         "- Combo2：并集加严格同方向跑道。5m/10m→60m，15m/30m→240m；60m及以上不加跑道。最近8根已完成HTF内同向V5最高观察分≥0.80（不附加行动级护栏）并MA20三柱斜率同向，或当前结构trend_count≥3、order≥0.80且收盘在MA20顺向侧。结构采用固定MA10作为S参考，按生产features定义统计更长均线。双向同时成立视为歧义并拦截。未准入或父数据过期的HTF不得作背景。",
         "- Combo3：与Combo2相同，但小周期补充A须≥0.90，大周期A仍≥0.85。",
         "- 时间：保留源绘图 `time`；所有join均使用UTC秒，显式bar_end优先。原生分钟周期以start+duration保守确认，240m可能跨休市延迟，绝不提前套入包含当前时点的HTF。日线以trading_date上海15:00确认。源历史交易时段未独立核验，仍review_required。日线供应商午夜标签不是实际夜盘开盘；本轮日线次柱open采用供应商价格及其名义标签，仅作日线研究，不宣称精确可执行夜盘成交。",
         "- 执行：只在判断时钟之后、bar_open_time≥signal_close_time的后续有效open成交，跳过提前的名义相邻open。等待入场遇到缺口/非法柱则取消该入场，不跨越后补成交；未持仓时之后的新信号仍可在指标重新预热后使用。持仓遇到缺口/非法柱则该品种周期冻结至本段结束，记未决暴露，不假设恢复；其他品种周期独立继续。末端无后续open则pending；不按末bar close强平。开盘离场记录精确open时钟；盘内止损只记录所属bar区间，不虚构具体秒。",
         "- 离场：继承default_plus_ma3x5的-5%硬止损、达到2%后保留50%最高浮盈、MA3反穿MA5下一可执行open。进入柱的止损只用之前完整柱的最高浮盈；当柱更新后收盘触发的回撤在下一open执行。恰好2%时与旧引擎一致，保留1%浮盈；不改成另一种保本解释。",
         "- 主表零手续费/滑点，与前置报告的毛收益口径对应。额外报告往返2/5/10bps假设；没有合约乘数、保证金、资金曲线、汇总复利或组合最大回撤。PF=盈利归一收益之和/亏损归一收益绝对和；无亏损时JSON为null并明确状态，未使用99.9。盈亏比=平均正收益/平均负收益绝对值；零收益不算亏损。",
         "", "## 15品种八周期总表（毛收益）", "",
         table([(m,payload['summary'][m]) for m in MODES]), "", "## 棕榈油八周期总表（毛收益）", "",
         table([(m,payload['palm_summary'][m]) for m in MODES]), "", "## 往返成本敏感性（15品种）", ""]
    if payload.get('execution_buckets'):
        out.extend(["### 小周期与大周期分开核对",""])
        for bucket,summary in payload['execution_buckets'].items():
            out.extend([f"#### {bucket}","",table([(m,summary[m]) for m in MODES]),""])
    for c in COSTS:
        out.extend([f"### {c} bps", "", table([(m,payload['cost_sensitivity'][str(c)][m]) for m in MODES]),""])
    out.extend(["## 按周期（15品种，毛收益）",""])
    for tf in TIMEFRAMES:
        out.extend([f"### {tf}","",table([(m,payload['by_timeframe'][tf][m]) for m in MODES]),""])
    out.extend(["## 按品种（八周期，毛收益）",""])
    for symbol,summary in payload['by_symbol'].items():
        out.extend([f"### {symbol}","",table([(m,summary[m]) for m in MODES]),""])
    out.extend(["## 未决持仓、pending及数据覆盖", "", "| 模式 | 未平仓/缺口未决 | 末端pending入场 | 缺口/无效取消入场 | 双向冲突柱 |", "|---|---:|---:|---:|---:|"])
    for m in MODES:
        st=payload['execution_audit'][m];out.append(f"| {m} | {st['unresolved_positions']} | {st['pending_entries']} | {st['cancelled_entries']} | {st['direction_conflicts_skipped']} |")
    out.extend(["", "| 品种 | 周期 | K线数 | 完成状态 |", "|---|---|---:|---|"])
    for c in payload['coverage']:out.append(f"| {c['symbol']} | {c['timeframe']} | {c.get('bars',0)} | {c['status']} |")
    out.extend(["", "完整逐笔交易、HTF时间与来源、120数据集版本/路径、模型身份和错误明细见 `dual_engine_mtf_results.json`。", "",
                "复现：`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -B e08_backtest/run_dual_engine_mtf_backtest.py --workers 2`。", "",
                "后续须冻结模型及模板，再从其可用时间之后收集前向样本；审核原始历史时段，并用可交易合约、真实费用及滑点重做验证。"])
    return "\n".join(out)+"\n"


def main():
    ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=2)
    ap.add_argument("--symbols",nargs="*");ap.add_argument("--max-bars",type=int,default=0)
    ap.add_argument("--output-stem",default="dual_engine_mtf")
    args=ap.parse_args()
    if (args.symbols or args.max_bars) and args.output_stem=='dual_engine_mtf':
        ap.error('partial runs must set --output-stem to a separate filename')
    start=time.monotonic();resources=load_resources()
    actual={c["symbol"] for c in data_adapter.contracts(ROOT) if c["source"]=="Tianqin" and (c["symbol"].startswith("KQ.i@") or c["symbol"].startswith("SSE."))}
    symbols=args.symbols or list(EXPECTED_SYMBOLS)
    # Explicit fixed universe: absent products are errors, never silently skip.
    results=[]
    with ProcessPoolExecutor(max_workers=max(1,min(args.workers,3))) as ex:
        futures={ex.submit(run_symbol,s,args.max_bars,resources):s for s in symbols}
        for f in as_completed(futures):
            result=f.result();results.append(result)
            print(f"complete {result['symbol']} ({len(results)}/{len(symbols)})",flush=True)
    results.sort(key=lambda x:x["symbol"])
    coverage=[c for r in results for c in r["coverage"]];errors=[e for r in results for e in r["errors"]]
    errors += [{"symbol":s,"error":"symbol_not_in_current_catalog"} for s in symbols if s not in actual]
    payload={"schema":"dual-engine-mtf-results/v1","engine_version":ENGINE_VERSION,
             "generated_at":datetime.now(timezone.utc).isoformat(),"research_only":True,
             "evaluation_kind":"retrospective_frozen_current_model_not_temporal_oos",
             "timeframes":list(TIMEFRAMES),"symbols":symbols,"expected_datasets":len(symbols)*8,
             "completed_datasets":sum(c["status"]=="completed" for c in coverage),
             "total_bars":sum(c.get("bars",0) for c in coverage),"elapsed_seconds":time.monotonic()-start,
             "resources":{"model_path":resources['model_path'],"model_sha256":resources['model_sha256'],
                          "trained_at":resources['model'].get('trained_at'),"model_revision":resources['model'].get('model_revision'),
                          "k_template_version":resources['k_bundle'].get('version'),"k_template_count":len(resources['k_bundle'].get('templates',[]))},
             "exit_mode":EXIT_MODE,"coverage":coverage,"errors":errors,
             "summary":{m:summarize(all_trades(results,m)) for m in MODES},
             "palm_summary":{m:summarize(all_trades(results,m,symbol="KQ.i@DCE.p")) for m in MODES},
             "by_timeframe":{tf:{m:summarize(all_trades(results,m,tf=tf)) for m in MODES} for tf in TIMEFRAMES},
             "by_symbol":{s:{m:summarize(all_trades(results,m,symbol=s)) for m in MODES} for s in symbols},
             "cost_sensitivity":{str(c):{m:summarize(all_trades(results,m),c) for m in MODES} for c in COSTS},
             "execution_audit":{},"datasets":results}
    for m in MODES:
        payload['execution_audit'][m]={k:sum(len(vm[m][k]) if isinstance(vm[m][k],list) else vm[m][k]
                                    for r in results for vm in r['by_timeframe'].values())
                                    for k in ('unresolved_positions','pending_entries','cancelled_entries','direction_conflicts_skipped','signals_ignored_during_position')}
    out=Path(__file__).resolve().parent;stem=args.output_stem
    if errors:stem+='_failed'
    if Path(stem).name!=stem:raise ValueError('output-stem must be a filename stem')
    jsonpath=out/(stem+'_results.json')
    mdpath=out/('README_回测报告_双引擎与多周期联立.md' if stem=='dual_engine_mtf' else stem+'_report.md')
    jsonpath.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    mdpath.write_text(report(payload),encoding='utf-8')
    # Read back outputs: serialization and coverage must be independently sane.
    checked=json.loads(jsonpath.read_text(encoding='utf-8'))
    assert checked['completed_datasets']+len([c for c in coverage if c['status']=='error'])==len(symbols)*8
    print(json.dumps({'files':[str(jsonpath.relative_to(ROOT)),str(mdpath.relative_to(ROOT))],
                      'completed':payload['completed_datasets'],'errors':errors,'summary':payload['summary']},ensure_ascii=False),flush=True)
    if errors:raise SystemExit(2)


if __name__=='__main__':main()
