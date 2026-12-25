# Kaggle pipeline smoke 独立复验报告 — 2026-12-13

复验对象：`runs/kaggle_smoke_20261213/`（PIPELINE_PILOT_NOT_CANDIDATE）。只读核验 + 自有脚本重算（`review_smoke.py`、`summary.json` 在本目录）；未重跑 GPU/kernel、未上传、未改权重/门禁/协议、未读 2025/2026、未读 token。

## 分别判断

| 对象 | 结论 |
|---|---|
| 管线试点 | **PASS**：私有 kernel 一次推送、双 T4、挂载/指纹/cutoff、下载与哈希全链路成立 |
| 审计真拦截 | **PASS（真 FAIL）**：两臂原审计 exit 1、整体 FAIL，秩与种子数两项硬失败，未被改写为通过 |
| 预算边界 | **CONDITIONAL PASS**：算术复现，边界披露充分；但只是 5/33ch 旧包代理外推，不是正式 89ch 预算 |
| 正式训练残余条件 | **未满足**：M1–M4/89ch 数据契约、各外折训练包边界、ZPJ 预算批准均待定；smoke 成功 ≠ 候选可开跑 |

## 逐项核验

1. **来源与 wrapper**：原 `wo04/train_kernel.py` 实际 SHA256 与 pilot_manifest 一致（1f8e2209…）；上传脚本哈希一致（21ef32c1…）。8 个保护对象（EncoderWO04、horizons、mirror_transform、vicreg、TensorStore、masked_view、save_weights、train_one）AST 逐一独立比对全等。wrapper 扫描无品种代码（SHFE./DCE./CZCE./CFFEX./INE. 均为 0）、无 token/api-key/labels 引用。kernel metadata（本地与远端回读一致）：is_private=true、enable_internet=false、dataset_sources 仅 `pjingz/pattern-tensors-2016-2021-v3`、machine_shape NvidiaTeslaT4、docker digest 固定。
2. **挂载与输出**：mount_verification 279 NPZ、352,013,828 bytes、指纹 cbbd4ed1…、manifest 53a0bea3…、cutoff 1640995200、2×Tesla T4（各 15,636,037,632 bytes）；completion COMPLETE、formal_candidate=false、wall 78.926s；status_history RUNNING→COMPLETE 一次完成无重推。下载清单 14 文件逐个哈希复核全对，总量重算 3,268,189 bytes，两份 safetensors 合计 890,440 bytes，与报告一致。旧测试 notebook status 404 已如实披露，未冒称核实。
3. **环境与速度**：两卡 environment.json 一致：Python 3.13.16、torch 2.11.0+cu130、numpy 2.1.3、cuDNN 92700。从 training_metrics 原始 JSON 重算：5ch 冷 7.509s/稳态 3.052s（0.101731 s/step、2516.43 样本/s、worker 22.170s、峰值 allocated 1,034,933,760）；33ch 冷 22.534s/稳态 17.516s（0.583852 s/step、438.47 样本/s、worker 51.529s、1,154,763,776）。与报告逐数一致。30 步短跑、混合窗、5ch 先结束的边界报告已声明。
4. **审计真拦截**：独立解析 safetensors 头并逐张量比对 PT payload：两臂各 22 张量、0 不一致，无损桥接成立。audit_gpu_*.exit 均为 1；gate_status FAIL；失败项仅第 7 项有效秩（12.4383 / 21.7021 < 45）与第 8 项种子数（1 < 3）；其余 6 项（cutoff/manifest、未来与后缀扰动 0、镜像 0、尺度 0、锚点差 2.38e-06/2.62e-06、全遮盖有限）通过。整体未被标 PASS，下游指标未用于选择。
5. **预算核算**：按稳态速度 ×4800 步重算：5ch 单次 8.14 min、180 次 worker 24.42h、90 次 B2 理想双卡 6.10h、+25% 7.63h；33ch 单次 46.71 min、180 次 140.12h、90 次 B2 理想双卡 35.03h、+25% 43.79h。与 SUMMARY/REPORT 一致。180 毛预算、90 B2 优化、理想双卡、五外折 ×5 四个口径分开披露；25% 预留声明为计划预留非置信区间；两个 33ch 并发未测、双卡计量接近 session wall 的观察与"未来须复核"均已声明。quota：before 155.176s → after 246.570s，差 91.394s（0.025387h）重算一致，reserved=0，剩余约 29.93h。
6. **5457 行门禁耗时**：local_gate_benchmark.json：5457 行、90 比较、20000 draws、61 列、有效 draw 20000，矩阵 1.272s + 引擎 95.946s = 97.218s，合成概率、真实事件元信息、无晋升/选择声明齐全；脚本含 synthetic 构造。未重跑计时（机器负载差异无判读价值），口径核验通过。
7. **记账例外**：foundation_r3/v2 ledger.py 确认硬编码 source_run（kaggle_foundation_r3/v2）与候选语义，pilot 无法安全调用属实。全局账本末条 trial_id 345（2026-12-13T09:25Z，早于 smoke 10:31Z），无 smoke 伪造条目、无候选 ID 占用。例外披露成立。
8. **交付完整性**：VERIFICATION.json 14/14，note 明示"artifact assertions, not new unit tests; audit gates intentionally FAIL"；历史 49 项/core_v1 未重跑如实标注；新增单元测试 0。

## 问题分级

- P1/P2：无。
- P3（边界，非缺陷）：预算为 5/33ch 旧包代理，89ch 正式负载速度、两 33ch 并发吞吐、双卡配额计量规则均未实测；正式预算批准前若直接引用 35.03h/43.79h 会低估。报告已声明，引用时须带边界。
- P3：门禁耗时 97.218s 为单机单次测量，未做重复/负载控制；作工程量级参考足够，不作精确预算。

## 残余条件（正式训练前）

1. M1–M4（38/68/83/89ch）数据契约：现包为旧 33ch，M1 布局亦不同；云端现算还是新包上传须先定方案并复验，不得默认现包可精确重建全部通道。
2. 五外折各自训练截止/训练包边界方案（≤2021 包不能套全部外折）。
3. ZPJ 批准正式预算与分批子集（预注册固定子集，缺失比较 p=1、家族仍 90）。
4. 89ch 正式负载测速（可在首批正式臂内嵌计时，不必单独 smoke，但预算须预留不确定性）。

结论：管线试点成功、审计真拦截、预算边界披露合格；正式候选仍暂停，等待数据契约方案与 ZPJ 预算批准。本复验不构成训练或上传批准。
