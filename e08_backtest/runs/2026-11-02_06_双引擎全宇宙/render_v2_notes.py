"""Final wording/limitations only; never edits frozen calculators or results."""
from __future__ import annotations
import sys
sys.dont_write_bytecode=True
import hashlib
import json
from pathlib import Path
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    job=HERE/'runs/full-universe-v2'
    result_path=job/'results.json';report=job/'REPORT_职责分工与MA顺序跑道.md'
    result_hash=sha(result_path);r=json.loads(result_path.read_text(encoding='utf-8'))
    manifest=json.loads((job/'input_manifest.json').read_text(encoding='utf-8'))
    for rel,identity in manifest['calculation_sources'].items():assert sha(ROOT/rel)==identity
    source=report.read_text(encoding='utf-8');before=sha(report)
    history=job/'render-history';history.mkdir(exist_ok=True)
    core=history/'REPORT.core-render.md'
    if not core.exists():core.write_text(source,encoding='utf-8')
    text=source.replace('宣传数字独立复算','引用数字独立复核').replace('宣传配方参考','小B大并集对照').replace('1993笔配方','1993笔引用组合')
    marker='\n## 本轮主结果与验证范围\n'
    text=text.split(marker)[0]
    scope=r['universes']['indices_15']['scopes']['production_6tf']
    current=scope['role_ma_order__causal'];old=scope['old_v2_strict__causal'];no=scope['role_no_htf__causal']
    fmt=lambda x:'未定义' if x is None else f'{x:.4f}'
    text+=marker+'\n'
    text+=(f"主模式（15指数、生产六周期）{current['gross']['count']}笔，毛胜率{current['gross']['win_rate']*100:.2f}%，单笔毛均益{current['gross']['avg_ret_pct']*100:.4f}%，毛PF {fmt(current['gross']['profit_factor'])}；"
           f"往返5bps PF {fmt(current['cost_5bps']['profit_factor'])}，10bps PF {fmt(current['cost_10bps']['profit_factor'])}。同范围旧V2 {old['gross']['count']}笔/PF {fmt(old['gross']['profit_factor'])}；"
           f"职责分工但不加HTF {no['gross']['count']}笔/PF {fmt(no['gross']['profit_factor'])}。该排序没有统计显著性或时间样本外证据。\n\n")
    text+='全部检测基于完整历史前缀，没有重建SDK有限1800柱窗口、实际轮询/网络延迟、cursor或故障。共用policy与冻结模型，不等于逐次真实在线历史复刻。\n\n'
    text+='保护核对只证明本轮开始后e08零变化。旧v1保护基线与本轮开始前已存在dual_engine.cpython-312.pyc及其目录mtime差异；已原样保留，不删除pyc、不恢复mtime、不覆盖旧基线。本轮独立快照与v1运行产物保护均核对通过。\n\n'
    text+='本次仅对报告做中性措辞与限制说明补充；原计算渲染保存在render-history，结果JSON及全部冻结计算源码未变。\n'
    report.write_text(text,encoding='utf-8')
    assert sha(result_path)==result_hash
    revision={'kind':'wording_and_limitations_only','rendered_at':datetime.now(timezone.utc).isoformat(),
              'report_sha256_before':before,'report_sha256_after':sha(report),'result_sha256_unchanged':result_hash,
              'calculator_and_policy_hashes_verified':True,'original_core_report':'render-history/REPORT.core-render.md'}
    (job/'render_revision.json').write_text(json.dumps(revision,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'results_unchanged':True,'calculators_unchanged':True,'report':str(report.relative_to(ROOT))},ensure_ascii=False))


if __name__=='__main__':main()
