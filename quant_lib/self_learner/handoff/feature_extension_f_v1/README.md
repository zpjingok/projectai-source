# 块 F 离线研究 v1

块 F 给出当前收盘已知的 SMA 退窗门槛。离线回放用于区分两个问题：给定未来均价时，机械推演是否精确，以及这些门槛在 S 候选时刻是否为屏障模型提供额外信息。看盘接口返回用户指定情景下的均线值、方向化斜率和排列。情景是假设，屏障研究使用指数路径。

- [参数与复现](PARAMETERS.md)
- [v1 输入指纹核对](panel_match_v1.json)
- [固定梯队及三线对照的完整扫参](f_ladder_sweep_v1.json)
- [动态角色链完整扫参](f_rolechain_sweep_v1.json)
- [逐刻度验收](f_acceptance.md)
- [扫参曲线](f_sweep_curves.html)

代码基线为上一轮 GitHub 复验提交 `ec400291e82d36ed4b79be3db7c56391f2e27fb6`。本轮独立交付仅增加块 F 的纯计算、条件审计和合成单测。正式 18D、84D、Atlas、生产 Stage 1 和 A–E 冻结证据沿用该基线。暂停中的 S-0161 核图与本轮无关。

研究入口用 Parquet 收盘时间谓词与 OHLC 投影读取国内期货指数 60m。输入、机械真值和屏障到期均受 2024 年底截点限制。公共核心原回归夹具未执行。结果用于离线研究，最终参数由 ZPJ 审查稳定平台后决定。

看盘调用为 `project_key_mas_scenarios(cache, t, side)`。如需纯计算查看任意有序梯队，可用 `project_key_ma_group`，概率所需的因果价格波动由 `estimate_f_sigma_price(cache, t)` 给出。函数返回的绝对均价门槛可直接与看盘报价对照。
