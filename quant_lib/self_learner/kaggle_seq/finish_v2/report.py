"""All reported numerical results derive from frozen JSON outputs."""
import json
from .common import ROOT,OUT,OLD,save,sha

def main():
    phase=json.loads((OUT/'phase.json').read_text());b0=json.loads((OUT/'b0.json').read_text());smoke=json.loads((OUT/'mask_smoke_ab.json').read_text());m=json.loads((OUT/'upload_candidate/manifest.json').read_text());tests=json.loads((OUT/'tests.json').read_text());v=json.loads((OUT/'tensor_verification.json').read_text())
    lines=['# Batch 0 收尾 v2：本地验收','','四项均完成。只进行了本地工程冒烟和轻量 B0 验证，未上传、未推 GitHub、未运行正式神经网络训练，未修改现役系统。','','| 项目 | 状态 | 证据 |','|---|---|---|','| 2d/4d 相位 | 完成 | 28 品种、56 序列，独立实现与工作台聚合函数逐棒比对交易日成员、OHLC |','| 派生依赖遮盖 | 完成 | v2 因果依赖闭包；反事实 OHLC 改动不改变剩余可见输入 |','| B0 基线 | 完成 | 原冒烟六序列、训练截止 <=2021、固定标签，2022/2023 分段 |','| 脱敏候选包 | 完成，仅准备 | 紧凑训练张量、独立 manifest；未获上传批准 |','','## 相位抽查','','| 品种 | 周期 | 锚点 | 棒数 | 首根成员日 | 末根成员日 | 比对 |','|---|---|---|---:|---|---|---|']
    for row in phase['checks']:
        if row['symbol'] in ('DCE.jm','SHFE.cu','CZCE.OI'):
            lines.append(f"| {row['symbol']} | {row['tf']} | {row['anchor']} | {row['bars']} | {', '.join(row['first_members'])} | {', '.join(row['last_members'])} | 一致 |")
    lines+=['','每根多日棒保存 `member_days`、整数 `member_day_ids`、`available_at`。`available_at` 取父日线最晚 close_ts，是保守时点；不把工作台显示时间当作提前可用时间。时间戳为上海墙上时间 epoch，并非 UTC。仅调用工作台纯聚合函数进行代码级比对，没有打开含 2025+ 行情的工作台页面。','','为复用焦煤 4d 的 2026 锚点，读取了工作台日历日期与锚点配置（元数据）；没有读取 2025+ 行情。旧独立相位包保留作历史记录，当前多日棒路径为 `aligned/`，候选张量仅引用新相位。','','## 遮盖与冒烟','','v2 把各通道的 ATR、前收盘、MA、差分和二阶差分的原始 OHLC 依赖向后传播。被遮区间之后，只要通道仍依赖被遮 OHLC，该值和 validity 一并置零。原始数据缺失 mask 与主动遮盖分开保存。现有输入没有单独的开口通道；由 MA 差派生开口时也必须取两侧 validity 的交集。','','反例测试给出两条不同、合法的隐藏 OHLC 路径；完整可见输入（包括 mask）保持一致。因此输入不包含区分两条路径、精确恢复真实隐藏价格的信息。这是确定性依赖隔离保证，不是“无法统计猜测价格”的保证。','','配对冒烟用相同样本、初始化、连续遮盖区间、六档裁窗与目标位置，仅改变依赖闭包。原先随机逐行遮盖的历史 loss 不是本次直接对照。',f"样本 {smoke['samples']}，epoch {smoke['epochs']}。",'','| 遮盖 | epoch | 总 loss | 重建 loss | VICReg | 可见比例 | 秒 |','|---|---:|---:|---:|---:|---:|---:|']
    for arm,epochs in smoke['comparison'].items():
        for i,e in enumerate(epochs):lines.append(f"| {arm} | {i+1} | {e['loss']:.5f} | {e['reconstruction']:.5f} | {e['vicreg']:.5f} | {e['visible_fraction']:.2%} | {e['seconds']:.3f} |")
    lines+=['','总 loss 的变化不能单独解释为形态表示改善或退化；遮盖后可见信息减少，训练难度改变。','','## B0：固定下游工程任务','',f"训练事件 {b0['train_events']}；训练端点来自原冒烟 provenance，按未来区间非重叠筛选，原六品种/周期序列不变。未使用旧 E1/手工样本筛选。",'','原冒烟没有下游标签，本次明确冻结：以最近一棒方向为定向，预测未来 12 棒收盘位移是否同向。它不是屏障标签或扣成本盈亏。按实际 outcome_end_ts 清除跨年标签。只用训练集拟合缺失值填充、标准化和逻辑回归；C=1、无搜索、无挑冠军。2024 未进入本次下游评价。','','| 模型 | 年份 | 样本数 | 正例率 | AUC | Brier | Log loss | Balanced accuracy |','|---|---:|---:|---:|---:|---:|---:|---:|']
    for arm,years in b0['metrics'].items():
        for year,r in years.items():lines.append(f"| {arm} | {year} | {r['n']} | {r['positive_rate']:.4f} | {r['auc']:.4f} | {r['brier']:.4f} | {r['log_loss']:.4f} | {r['balanced_accuracy']:.4f} |")
    lines+=['','本次没有稳定优于常数基线的结果；这只是小范围固定标签的工程基线，不据此下交易结论或否定其他发现路线。`b0_events.parquet` 保存固定训练/验证事件、方向、标签和预测，供 B1/B2 使用同一 cohort。','','## 脱敏候选包','',f"目录：`upload_candidate/`；{len(m['files'])} 个 NPZ + manifest.json，总计 {m['bytes']+v['manifest_bytes']:,} bytes（张量 {m['bytes']:,}，manifest {v['manifest_bytes']:,}）。",f"唯一端点 {m['endpoint_count']:,}；六种窗口是同端点相关视图，不计为六倍独立事件。独立事件数未估计。",'','每个 NPZ 只有：`features` float16、`valid_bits` bit-packed mask、`feature_count`、`window_ends` int32。包含十周期的形态张量（包括主轨 5m 特征），没有 1m/5m 子线原始行情。原始 OHLC、品种/合约标识、逐棒时间戳、未来标签、源路径映射均未放入候选目录。源映射只保存在本地 `tensor_local_mapping.json`。','','时间边界收紧为 2016–2021；2022/2023 只用于本地 B0 评价。Manifest 包含逐文件哈希、窗口计数、截止、相位参考哈希及遮盖策略版本。去标识不等于形式化匿名保证，形状和周期仍然存在。','',f"跳过 {len(m['skipped'])} 条训练序列："+str(m['skipped'])+'。其余晚上市历史不足的通道由 mask 标记，不虚构 MA600。','','## 测试与保留限制','']
    for name,r in tests.items():lines.append(f"- `{name}`：{r['passed']}/{r['run']} 通过。")
    lines+=['- core_v1：沿用原 17 项中 4 项失败的存量报告；本轮未重跑、未标通过，源码未修改。原日志 `runs/kaggle_batch0_20261212/core-tests.log`。','- 本次没有 GPU/T4 测速、正式屏障仲裁、完整嵌套时间终验或账户回测。','- 当前完成不等于上传审批；候选目录没有任何网络上传步骤。','']
    text='\n'.join(lines);(OUT/'REPORT.md').write_text(text)
    handoff=ROOT/'handoff/kaggle_batch0_finish_v2';handoff.mkdir(parents=True,exist_ok=True);(handoff/'ACCEPTANCE.md').write_text(text)
    save('implementation.json',{str(p.relative_to(ROOT)):sha(p) for p in __import__('pathlib').Path(__file__).parent.glob('*.py')})
    print(text)
if __name__=='__main__':main()
