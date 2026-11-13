# 2026-11-12 · 现役策略拆零件（只读代码）

- ZPJ：看现役策略有哪些子策略，能不能拆成权重子策略；网上的"策略池"（满足一个进一个池）像信号复盘里打标签，能不能拆开再组合测。fans 策略他交给 antigravity 研究。
- Claude 读了 Run 48 `run.py`、`live_monitor/shadow_strategy_ledger.py`、`config.json`，整理成 `knowledge/STRATEGY_COMPONENTS.md`。
- 要点：现役策略本身就是"背景池 → 位置池 → 触发池"三段 AND；代码已给每笔打了 `branch` 标签。现成可拆的：Run 48 三个触发分支（L0_Base / Min3_5MA / M35_Unlock），齿轮 6 个（G1~G3 × Sync / Min3）；P-H05 本来就是从 Run 48 Min3 拆出来的（d 放宽到 1.75~2.50）。齿轮的"档"= 哪层线回调、哪层托底，正好是 ZPJ 说的托底系统。
- 建议：① 先把已有交易按 branch 分开看（不跑新东西）；② 背景零件改成加分（D-60）；③ 以后建"信号标签表"统一重组测试（是回测，D-59 期间先不做）。
- ZPJ 提：策略分三类 现役 / 预备役 / 退役。Claude 整理成 `knowledge/STRATEGY_ROSTER.md`：现役 = Run 48、P-G120、P-H05 + D-56 组合层；预备役分三档（2A 影子观察：P-DRL、P-G10m、X-M20；2B 有正面结果未上影子：Run 51 风险预算 / +3R 锁利、Run 60 宽止损；2C 研究中：Run 93 / Run 89 S trend、D-60 托底与接力、短段账户、H-17、好 K H-19~21）；退役 = 老引擎和 falsified 假说。发现 hypotheses.json 里 H-02/05/09 仍写 candidate（已现役）、H-08 写 candidate（已判不过），没改。
- ZPJ"你改"：hypotheses.json H-02 → merged（逆大河硬剔除 11-09 起在实盘配置）、H-05 / H-09 → validated（主组合影子账本），加 status_notes，conclusion 不动，缩进保持 1 格；改前备份在 scratchpad `hypotheses_before_20261112.json`。H-08 查实是"方向正、z 1.22 未过、留作观察"，不改，名册里从退役挪到预备役 2B。test_model_review 仍是老失败（H-17/18 的 tested_pending_review 不在允许状态里）。
- ZPJ 要每个策略 / 子策略都用齿轮那样的大白话讲：写成 `knowledge/STRATEGY_PLAIN_GUIDE.md`（Run 48 背景 / 位置 / 三个触发、P-H05、齿轮 6 个、P-DRL、X-0 / X-CH3 / X-M20、组合层、预备役一句话），按代码原数翻译。
