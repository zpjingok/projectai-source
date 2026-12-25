# Batch1 r4零ATR合同与首臂停靠独立复验
结论 PASS（停靠正确，扩量需新批准；串行投影超12h复核点，配对投影在12h内）
1 r4冻结 PASS: PROTOCOL sha256 9d3ef0b3..与FREEZE一致，DIFF仅version/execution/adapter/batch1_r4，parent r3 e97138d6。
2 无效域 PASS: 279源聚合复算3096/226、≤2019 2349/143（preflight汇总），熔断maxfrac0.350%/longest79/全包0.0559%未触发；合同测试mask恒等/transition双棒/分母排除PASS。
3 尺度修正 PASS: 原失败1.03137e-5证据保留(r4_preflight_v2_failure)，修正后max scale 2.38e-7 mirror/prefix 0；端点643020/632777/178聚合复算一致。
4 包与脚本 PASS: 指纹27e126ff、远端private ready 280文件867065199字节、version1脚本与冻结脚本cmp逐字节一致、4096秩样本、init/训练后逐张量PASS_BOTH_CHECKPOINTS，changed tensors 22。
5 审计1-7 PASS: rank54.463≥45，anchor7.15e-6≤1e-5，scale1.43e-6，future/mirror0，4798/4800更新 AMP跳2(0.0417%)，空目标步0%（空窗口144/1228800=0.0117%），178补充指标同指纹，第8 N/A。
6 配额预算 PASS: 6440.532-246.57=6193.962s=1.7205h；串行9次15.48h(+25%19.36h)超12h复核点逼近20h上限，理想配对8.60h(+25%10.75h)；trial346-357双账逐行一致，停靠PASS_STOPPED，未启动其余候选/微调。
扩量建议: 审计与合同无阻塞；扩量前须定双卡配对并发实测或接受串行超复核点，投影超20h按M1→M0裁剪保种子。
