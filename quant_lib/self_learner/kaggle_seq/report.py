"""Generate report numbers from stored JSON; no hand-entered research metrics."""
import hashlib,json
from pathlib import Path
import numpy as np
from .pack import ROOT

def main():
    run=ROOT/'runs/kaggle_batch0_20261212'; m=json.loads((run/'package/manifest.json').read_text()); s=json.loads((run/'smoke/smoke.json').read_text()); a=json.loads((run/'source_audit.json').read_text())
    m['implementation_sha256']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')}
    m['index_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (run/'package').glob('*.windows.parquet')}
    (run/'package/manifest.json').write_text(json.dumps(m,indent=2))
    rows=sum(x['rows'] for x in m['files']); windows=sum(x['sampled_windows'] for x in m['files'])
    text=f'''# Batch 0 本地验收报告

状态：工程冒烟完成，研究晋升未批准。

- 导出序列：{len(m['files'])}；状态：{m['status']}；错误：{len(m['errors'])}。
- K 线（含 warmup）：{rows:,}；抽窗索引：{windows:,}（不等于独立事件）。
- Parquet（含窗口索引）：{m['total_bytes']:,} bytes。
- 序列化回溯窗口：{m['roundtrip_samples']:,}；所有导出文件均执行时间单调、OHLC 与零 2025+ 检查。
- 原始日线有 2016 前历史的品种：{sum(v['raw_daily_rows_before_2016']>0 for v in a.values())}/{len(a)}。缺少此前数据不能靠放大 warmup 参数补出。
- E1 显式 F1 调用候选数：{m['e1'].get('call_test_count','未完成')}（仅入口可调用性，不是策略验收）。
- CPU 冒烟：{s['samples']} 窗，{s['epochs']} epoch，{s['parameters']:,} 参数。
- 每 epoch 秒数：{s['epoch_seconds']}；loss：{s['loss']}；下降：{s['loss_decreased']}。
- CPU 进程峰值 RSS：{s['peak_process_rss_bytes']:,} bytes；GPU 显存：未测。
- 聚类分配：{s['clusters']}；只证实输出链路，不证明新形态或预测增量。

新增工程测试：8 项通过。公共 core_v1：17 项中 4 项失败，日志 `core-tests.log`；公共核心源码未修改，本批不能把该检查标成通过。

限制：2d/4d 与工作台相位未对齐；子线只有覆盖摘要、没有屏障精确仲裁；无 2025+ 评价，无正式回测；无云端上传；2022/2023 下游评价及 2024 终验未运行。完整 GPU 预算必须等 T4 冒烟再定。

唯一当前交接：`handoff/kaggle_batch0_20261212/README.md`。原始结果与数据包仅保存在本地 runs 目录。
'''
    (run/'REPORT.md').write_text(text)
    # Self-contained PCA cluster plot from actual embeddings, no external media.
    d=np.load(run/'smoke/embeddings.npz'); e=d['embedding']; labels=d['cluster']; u,sv,_=np.linalg.svd(e-e.mean(0),full_matrices=False); xy=u[:,:2]*sv[:2]; xy=(xy-xy.min(0))/(np.ptp(xy,axis=0)+1e-9)*540+30
    colors=['#2463eb','#e35b23','#159764','#9356ce']; dots=''.join(f'<circle cx="{pt[0]}" cy="{pt[1]}" r="4" fill="{colors[int(label)]}"><title>{i}: {s["provenance"][i]}</title></circle>' for i,(pt,label) in enumerate(zip(xy,labels)))
    (run/'smoke/clusters.html').write_text('<meta charset="utf-8"><style>body{font-family:"Microsoft YaHei",sans-serif;max-width:900px;margin:auto}</style><h1>工程冒烟：embedding 的 PCA 图</h1><p>颜色为 KMeans 簇。未验证形态质量、未来收益或独立性。</p><svg viewBox="0 0 600 600">'+dots+'</svg>')
    print(text)
if __name__=='__main__': main()
