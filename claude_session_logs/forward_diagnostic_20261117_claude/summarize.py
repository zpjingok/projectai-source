#!/usr/bin/env python3
"""Summarize the preserved paper-ledger snapshot; no market data or backtest."""
import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
snapshot = json.loads((ROOT / 'snapshot.json').read_text())
portfolio = snapshot['portfolio_ledgers']['forward_since_2026_11_09']
standalone = snapshot['standalone_strategies']['forward_since_2026_11_09']
x0 = portfolio['PORT_Core3_X0_Cap7']
xch3 = portfolio['PORT_Core3_XCH3_Cap7']

def stats(rows):
    vals = [r['net_2t_r'] for r in rows]
    losses = [r for r in rows if r['net_2t_r'] < 0]
    mfe = [r['best_fav_r'] for r in losses if r.get('best_fav_r') is not None]
    return {'n': len(rows), 'wins': sum(v > 0 for v in vals), 'losses': len(losses),
            'flat': sum(v == 0 for v in vals), 'net2t_sum_r': round(sum(vals), 4),
            'loss_mfe_available': len(mfe), 'loss_mfe_ge_1r': sum(v >= 1 for v in mfe),
            'loss_mfe_median_r': statistics.median(mfe) if mfe else None}

def grouped(rows, field):
    groups = defaultdict(list)
    for row in rows:
        groups[str(row.get(field) or 'unknown')].append(row)
    return {k: stats(v) for k, v in sorted(groups.items())}

def detail(rows):
    return {'total': stats(rows), 'direction': grouped(rows, 'direction'),
            'river_state': grouped(rows, 'river_state'), 'period_pair': grouped(rows, 'pair')}

rows = x0['closed_positions']
strategies = sorted({r['strategy_id'] for r in rows})
summary = {'snapshot_updated_at': snapshot['updated_at'], 'forward_freeze_date': snapshot['forward_freeze_date'],
           'x0_portfolio': {'ledger': 'PORT_Core3_X0_Cap7', 'total': stats(rows),
                            'by_strategy': {s: detail([r for r in rows if r['strategy_id'] == s]) for s in strategies}},
           'standalone_all': {name: detail(ledger['closed_positions']) for name, ledger in standalone.items()},
           'pg10m_standalone': detail(standalone['P-G10m']['closed_positions']),
           'xch3_ledger_summary_only': {'ledger': 'PORT_Core3_XCH3_Cap7',
               'closed_count': xch3['closed_count'], 'net2t_sum_r': xch3['net2t_sum_r'],
               'win_rate_net2t_pct': xch3['win_rate_net2t_pct']}}
(ROOT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
# Report data is read back from the saved JSON, never computed from source trades here.
s = json.loads((ROOT / 'summary.json').read_text())
def fmt(v):
    m = v['loss_mfe_median_r']
    m = f'{m:.4f}' if m is not None else '—'
    return f"{v['n']} / {v['wins']} / {v['losses']} / {v['flat']} / {v['net2t_sum_r']:+.4f} / {v['loss_mfe_ge_1r']}/{v['loss_mfe_available']} / {m}"
lines = ['# 11 月 9 日以来纸面账本结构诊断', '',
         f"快照更新时间：{s['snapshot_updated_at']}；账本冻结日期字段：{s['forward_freeze_date']}。",
         '已平仓按扣 2 tick 的单笔 R 判胜负，净 R 为账本中逐笔数值相加，含四舍五入误差；不含未平仓。2 tick 为压力口径，不代表真实全部成本。',
         '各行格式：已平 / 胜 / 负 / 平 / 净 2 tick R / 亏单 MFE≥1R 数及有值数 / 亏单 MFE 中位数。', '',
         '## 全部独立策略总表', '',
         '| 策略 | 已平 | 胜 | 负 | 平 | 净 2 tick R | 亏单 MFE≥1R / 有值数 | 亏单 MFE 中位数 R |',
         '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
for name, item in s['standalone_all'].items():
    v = item['total']
    median = f"{v['loss_mfe_median_r']:.4f}" if v['loss_mfe_median_r'] is not None else '—'
    lines.append(f"| {name} | {v['n']} | {v['wins']} | {v['losses']} | {v['flat']} | {v['net2t_sum_r']:+.4f} | {v['loss_mfe_ge_1r']}/{v['loss_mfe_available']} | {median} |")
lines += ['', '各策略的方向、河流状态及周期组合明细保存在 summary.json；以下保留主要账本详细分组。', '',
          '## Core3 X0 Cap7 组合', '', fmt(s['x0_portfolio']['total']), '']
for name, item in s['x0_portfolio']['by_strategy'].items():
    lines += [f'### {name}', '', fmt(item['total']), '']
    for label, key in [('方向', 'direction'), ('河流状态', 'river_state'), ('周期组合', 'period_pair')]:
        lines += [f'**{label}**', '']
        lines += [f'- {k}：{fmt(v)}' for k, v in item[key].items()]
        lines += ['']
lines += ['## P-G10m 独立账本', '', fmt(s['pg10m_standalone']['total']), '']
for label,key in [('方向','direction'),('河流状态','river_state'),('周期组合','period_pair')]:
    lines += [f'**{label}**', ''] + [f'- {k}：{fmt(v)}' for k,v in s['pg10m_standalone'][key].items()] + ['']
c=s['xch3_ledger_summary_only']
lines += ['## XCH3 账本摘要', '', f"{c['ledger']}：已平 {c['closed_count']} 笔，胜率 {c['win_rate_net2t_pct']}%，净 2 tick {c['net2t_sum_r']}R。与 X0 平仓笔数不同，不能据此作配对归因。", '',
          '## 解释边界', '',
          '- MFE（最大有利浮动）采用账本 best_fav_r 字段，是路径上的浮动幅度，不是可实现收益；盘中价格先后及执行约束不能由此证明。',
          '- 这是 11 月 9 日以来的纸面账本描述，不统一称为独立前向。Run48 X0 有 11 月 9 日冻结记录；P-G10m 的 Run69/71 于 11 月 11 日才候选或复验，版本生效前部分为回算。Run130 11 月 17 日改版使用了 11 月 9 日后的数据选择 A2，因此这一期间不是该改版的独立前向验证。',
          '- 样本少、交易可能相关；分组差异和空头尾部尚未得到独立证实。本轮未跑回测，未核查过去几个月趋势。未修改策略或实盘配置。', '']
(ROOT / 'report.md').write_text('\n'.join(lines))
