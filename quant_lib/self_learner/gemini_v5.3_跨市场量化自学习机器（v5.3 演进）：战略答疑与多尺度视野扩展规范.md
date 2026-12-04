1. # 跨市场量化自学习机器（v5.3 演进完整版）：破除教条约束与全视野多尺度架构规范

   > **文档定位**：本文档直接面向本地研发 Agent，完整给出：
   > 1. **废除死板预热禁令**：解除 `data_guard.py` 中“连指标预热都不准读取 2024 年末 K 线”的过度洁癖死锁，改为标准**只读预热前缀（Read-Only Warmup Prefix）**，全周期恢复完整 `MA600` 与宏观视野；
   > 2. **多维外部样本弹药库协议**：利用海量未触碰标的（**国内未入池期货如苹果、大豆、棉糖、黑链等 + 国际 `XAUUSD`、`OilUSD`、加密货币、外盘股指外汇**）构建零样本证伪矩阵；
   > 3. **彻底根治“行情近视眼”的 `Family E` 全套数学规范（`E1 ~ E6` 共 15 组公式 / 20 个特征列）**：不仅包含滚动合成高级别单棒与宏观高低墙，更补齐人眼看大格局最核心的 **纯价格筹码停留重心（TPO / POC 脱离与阻力墙硬度，`E5`）** 与 **连续 $K$ 根合成大棒波段台阶序列与喇叭口绞肉过滤（HTF Swing Stepping，`E6`）**，全部满足 **100% 严格无前视 + 对数域误差 `< 1e-12` 精确多空镜像对称**；
   > 4. **离线大模型协作边界、二期 L2/持仓量挂载规范，以及保对称截面动量（Cross-Sectional Momentum）工程规范**。

   ---

   ## 〇、 首要松绑令：废除 `data_guard.py`“禁止借 2024 年末 K 线做指标预热”的死板约束

   ### 1. 为什么要废除这条教条死锁？
   在 `data_guard.py`（`L11–12, L47–53, L246–284`）中，原设计立了一条过度死板的物理禁令：*“哪怕为了计算均线初值，也严禁读取 `2025-01-01` 之前的任何一根 K 线”*，并因此被迫把 `30m / 60m` 的均线池阉割封顶在 `168`。
   * **工程副作用极大**：在无夜盘品种的 `60m` 上，一年仅约 `970` 根 K 线；不准借预热意味着每年 Q1 前几百根全部变成 `NaN` 报废，既浪费了宝贵的 2025 训练样本，又人为砍掉了 `30m / 60m` 上的 `MA300 / MA600` 与宏观大窗口特征。
   * **统计上完全多余**：
     1. 在 `2025-01-02` 计算 `MA600` 时往回读取 2024 年 11~12 月早已定格的历史收盘价，属于 **100% 物理因果（零前视）**；只要 **标签打标、样本采样、分位数统计与损失函数严格限制在 `open_ts >= 2025-01-01`**，借几百根历史 K 线垫底预热根本不构成验证泄露。
     2. 更重要的是，我们的样本外防线极其充裕——除了时间轴上的 `2026` 终考与 `2016–2024` 历史库外，横向上还有**大批完全未纳入当前 15 品种池的国内期货品种（如苹果 `CZCE.AP`、大豆/豆粕 `DCE.a / DCE.m`、棉花 `CZCE.CF`、白糖 `CZCE.SR`、黑色系螺纹热卷铁矿等）**以及**国际市场（`XAUUSD`、`OilUSD`、加密货币等）**作为纯洁的跨品种/跨市场闭卷考场，根本不需要靠“牺牲 2025 年初几百根预热 K 线”来死守洁癖！

   ### 2. 给本地 Agent 的 `data_guard.py` 具体修改指令

   1. **恢复全周期完整均线池（`data_guard.py:47–53`）**：
      取消 `30m / 60m` 砍到 `168` 的限制，所有周期（`5m / 10m / 15m / 30m / 60m`）统一支持完整均线池 `(3, 5, 10, 20, 35, 60, 120, 168, 300, 600)`（*注：均线最长到 `600` 即可，不宜再往 `1200+` 拉长，否则不复权主连会吃进多次主力换月升贴水跳空伪影*）。
   2. **将硬截断改为“只读预热前缀缓冲区（Read-Only Warmup Prefix）”（`data_guard.py:234–294`）**：
      * 在 `OHLCVSeries` 数据类中新增布尔掩码字段 `eval_window_mask: np.ndarray`（标记 `open_ts >= DESIGN_2025_START_TS` 的正式评估区间）。
      * 在 `load_guarded_series(..., warmup_bars: int = 700)` 中：允许从 `DESIGN_2025_START_TS` 之前紧邻截取最多 `warmup_bars`（默认 `700` 根，足够覆盖 `MA600` + 斜率回看 + 宏观 `480` 窗口）的历史 K 线一并载入计算特征；
      * **唯一保留的硬红线**：在 `features.py` 输出的 `valid_mask` 以及 `labels.py` / `pipeline.py` 的训练与验证样本掩码中，强制与 `series.eval_window_mask` 取交集（`valid_mask &= series.eval_window_mask`）——即 **2024 年末的 `700` 根前缀仅做只读特征递推垫脚石，绝不生成任何一笔训练样本、绝不计算标签收益、绝不进入预处理器分位数拟合**。
   3. **同步修正循环平移接缝掩码长度（`data_guard.py:170`）**：
      * 原 `get_permutation_mask_len(tf)` 返回 `max(MA_pool) = 600` 是概念误用：因为 `stats_gate.py:203` 的 `synchronized_circular_shift_test` 平移的是**已经计算完毕的信号序列 `sig`**，根本没有跨越首尾接缝重算均线！因此接缝处只需掩码掉最大持仓评估跨度 `seam_mask_bars = 2 * max_horizon`（如 `24` 根）即可，彻底释放 `30m / 60m` 的有效检验样本量。

   ---

   ## 一、 海量未测试数据（国内未入池农产品/工业品 + 国际油金汇币股）怎么科学用起来？

   ### 1. 核心原则：严禁“异构大锅烩联合训练”，构建“四级跨品种 / 跨市场零样本证伪漏斗”

   既然手头有国内未入池品种（苹果、大豆、棉糖、玉米、黑链等）以及国际 `XAUUSD`、`OilUSD`、加密货币、外汇与各国股票，解决“单年自由度不足”最强大的武器不是把所有市场乱炖进同一个 `fit()`，而是**用同构品种扩充验证广度、用外部市场做“零自由度损耗”的零样本（Zero-Shot）照妖镜**：

   | 数据池层级 | 覆盖标的池 | 允许权限 | 核心量化定位与过关准则 |
   | :--- | :--- | :---: | :--- |
   | **Tier 1：核心开发训练池** | 现有国内 15 个高流动性主连（`2025` Walk-Forward） | 训练 + 选特征 + 校准门限 | 保持 `D-57` 实费跳数与交易微观机制一致，训练并冻结模型参数与特征子集。 |
   | **Tier 2A：国内同构未触碰盲测池（强烈推荐优先接通！）** | 国内尚未纳入的活跃期货主连：**苹果 `AP`、豆一 `a`、豆粕 `m`、白糖 `SR`、棉花 `CF`、玉米 `c`、螺纹 `rb`、铁矿 `i`、玻璃 `FG`** 等 | **零样本只读大考（不重训、不调参）** | 撮合制度、涨跌停、节假日与 Tier 1 **100% 同构**，但基本面驱动（天气/种植周期 vs 地产基建）与原 15 品种高度独立！直接把冻结模型跑在这些未见过的国内品种上（2025 或 2024），是最硬核的样本外检验。 |
   | **Tier 2B：国际趋势型零样本考场（Zero-Shot OOM Gate）** | **`XAUUSD`（国际黄金）、`OilUSD`（美油/布油）、`BTCUSDT`、`ETHUSDT`** | **零样本只读推理** | 同样具备“压缩后动量爆发 + 肥尾趋势”基因，但属于全球 `24h / 7x24` 撮合。凡是在 Tier 1 过关、且在 Tier 2A 与 Tier 2B 上预测分五分位单调性依然显著为正的特征，才是**真正跨市场通用的纯价格物理规律**！ |
   | **Tier 3：均值回归异构压力池** | 主流直盘外汇（`EURUSD`、`USDJPY` 等）、各国个股/宽基指数 | **只读边界探针** | 5~30m 微观结构偏均值回归（与商品动量相反，**严禁与 Tier 1 混池训练**，否则正负动量抵消）。专门用来检验对称双门限（`tau_abs` + `tau_diff`）能否在震荡均值回归市场自动降低出手率，避免高频反指亏钱。 |

   ---

   ## 二、 盲态特征提名与对抗单测生成：完全无需挂载在线 API，网页端离线协作更优

   **结论：100% 不需要在 Python 自学习代码里接任何大模型 API。**
   * **架构零污染**：保持 `quant_lib/self_learner/` 纯本地 `numpy / scipy / scikit-learn` 确定性运行，无网络波动、无随机输出漂移。
   * **防自适应过拟合**：杜绝脚本根据验证集夏普自动调大模型改公式的作弊闭环。
   * **标准离线用法**：① 本地脚本导出一份纯无监督的训练集特征 Spearman 聚类树文本，发到网页端大模型检查是否有几何视野遗漏；② 把改好的核心 `.py` 发到网页端大模型，让它扮演“找茬黑客”生成极端合成行情 `pytest` 用例（如零漂移随机游走多空对称校验、连续一字板封死跳空、早盘休市边界），拷回 `tests/` 永久运行即可。

   ---

   ## 三、 彻底根治“行情近视眼”：`Family E` 全景多尺度因果特征族（`E1 ~ E6` 完整数学规范）

   ### 1. 为什么单纯“聚合 1 根大 K 线”还治不好近视眼？
   现有 `features.py`（v5.2）中除均线外的所有形态/区间/能量窗口均停留在 `3 ~ 60` 根（`5m` 上不足半天）。但即便把过去 48 根 `5m` 聚合成 **1 根** `4h` 合成 K 线，它依然把内部演化过程“拍扁”成了一个方块，漏掉了老手交易员把 K 线缩小或切换大周期时肉眼真正识别的 **四大宏观结构信息**：
   1. **头顶/脚下水平墙净空（Room-to-Wall）**：距离过去几天的大箱体顶底还有多少 $\sigma$ 的推进空间？
   2. **筹码停留重心（TPO / POC）与阻力墙硬度**：那个前高究竟是**“1 根乌龙指插出来的孤立针尖（上面全是真空）”**，还是**“反复顶了 4 次、横盘 90 根密集成交筑成的钢筋水泥套牢顶”**？当前价格是正陷在成交最密集的泥潭中心，还是刚刚撕开密集成交区边缘进入筹码真空带？
   3. **高级别 K 线序列的波段台阶拓扑（Swing Stepping vs 喇叭口绞肉）**：切到大周期看一排 K 线时，究竟是**“高点抬高 + 低点抬高”的健康台阶推进**，还是**“高点更高、低点也更低”的宽幅喇叭口扫损绞肉机**？
   4. **高级别单棒压制与大小周期效率共振**：大周期当前棒是否收出长上影假突破针尖？大小周期推进方向是否同频？

   ---

   ### 2. `Family E` 六大子族（15 组公式 / 共 20 个特征列）严格无前视 + `< 1e-12` 对数镜像对称规范

   #### 【前置公共定义（放开 `warmup_bars=700` 后全周期统一参数）】
   * 设对数价格序列为 $(o_t, h_t, l_t, c_t)$，慢变稳健对数波幅为 $\sigma_t$（60 根对数真实波幅中位数），极小保护常数为 $\epsilon = 10^{-12}$。
   * 对数价格反射算子 $\mathcal{R}$：$o'_t = -o_t,\; h'_t = -l_t,\; l'_t = -h_t,\; c'_t = -c_t,\; \sigma'_t = \sigma_t$。
   * **多尺度参数配置（因已放开 `warmup_bars = 700`，无需再阉割 `30m/60m`）**：
     * 合成单棒倍率：$M \in \{12, 48\}$（在 `5m` 上对应滚动 `1h` 与 `4h`；在 `15m` 上对应 `3h` 与 `12h`；在 `60m` 上对应 `3日` 与 `12日`）。
     * 宏观箱体与筹码窗口：$W \in \{160, 480\}$（全部 $\le 600$，完全落在 `warmup_bars = 700` 覆盖范围内）。
     * 高级别波段序列参数：取连续 $K = 12$ 根不重叠因果合成大棒，单棒聚合粒度 $M_{\text{seq}} = 12$（总回看 $K \times M_{\text{seq}} = 144$ 根基础棒，极快且零前视）。

   ---

   #### 子族 `E1`：宏观水平墙净空与破位接力（6 个特征：$W \in \{160, 480\}$）
   取**严格不包含当前棒 $t$** 的前序 $W$ 根宏观极值墙：
   $$H^{\text{wall}}_{t,W} = \max_{1 \le j \le W} h_{t-j}, \qquad L^{\text{wall}}_{t,W} = \min_{1 \le j \le W} l_{t-j}, \qquad S^{\text{wall}}_{t,W} = H^{\text{wall}}_{t,W} - L^{\text{wall}}_{t,W}$$
   记向上净空 $R^+_{t,W} = \text{clip}\!\left(\frac{H^{\text{wall}}_{t,W} - c_t}{\sigma_t}, 0, 30\right)$，向下净空 $R^-_{t,W} = \text{clip}\!\left(\frac{c_t - L^{\text{wall}}_{t,W}}{\sigma_t}, 0, 30\right)$（反射下 $R^+ \leftrightarrow R^-$）：

   1. `macro_box_pos_{W}`（**ODD, `parity = -1`**）：宏观箱体相对位置
      $$\text{macro\_box\_pos}_{W} = \text{clip}\!\left(\frac{2(c_t - L^{\text{wall}}_{t,W})}{\max(S^{\text{wall}}_{t,W}, \epsilon)} - 1, \; -1.5, \; 1.5\right)$$
   2. `macro_room_asym_{W}`（**ODD, `parity = -1`**）：宏观顺逆向撞墙净空不对称度 $\in [-1, +1]$（贴近箱顶做多时接近 $-1$ 报警撞墙，箱底刚启动时接近 $+1$）
      $$\text{macro\_room\_asym}_{W} = \frac{R^+_{t,W} - R^-_{t,W}}{R^+_{t,W} + R^-_{t,W} + \epsilon}$$
   3. `macro_breakout_excess_{W}`（**ODD, `parity = -1`**）：真突破越过宏观墙后的净超额强度
      $$\text{macro\_breakout\_excess}_{W} = \text{clip}\!\left(\frac{c_t - H^{\text{wall}}_{t,W}}{\sigma_t}, 0, 5\right) - \text{clip}\!\left(\frac{L^{\text{wall}}_{t,W} - c_t}{\sigma_t}, 0, 5\right)$$

   ---

   #### 子族 `E2`：滚动因果合成高级别单棒几何（4 个特征：$M \in \{12, 48\}$）
   将 $[t-M+1, \dots, t]$ 实时聚合成无前视等效大棒：$O^{(M)}_t = o_{t-M+1},\; H^{(M)}_t = \max_{0\le j<M} h_{t-j},\; L^{(M)}_t = \min_{0\le j<M} l_{t-j},\; C^{(M)}_t = c_t$，$\Delta^{(M)}_t = H^{(M)}_t - L^{(M)}_t$：

   4. `htf_body_{M}`（**ODD, `parity = -1`**）：合成大棒无量纲有向实体
      $$\text{htf\_body}_{M} = \text{clip}\!\left(\frac{C^{(M)}_t - O^{(M)}_t}{\sigma_t \sqrt{M}}, \; -6.0, \; 6.0\right)$$
   5. `htf_wick_balance_{M}`（**ODD, `parity = -1`**）：合成大棒上下影线净支撑/压制比 $\in [-1, +1]$（识别大周期长上影假突破针尖）
      $$\text{htf\_wick\_balance}_{M} = \frac{\big(\min(O^{(M)}_t, C^{(M)}_t) - L^{(M)}_t\big) - \big(H^{(M)}_t - \max(O^{(M)}_t, C^{(M)}_t)\big)}{\max(\Delta^{(M)}_t, \epsilon)}$$

   ---

   #### 子族 `E3` & `E4`：大小周期效率共振与宏观箱体压缩（3 个特征，固定 $W_1 = 160$）
   记宏观效率比 $\text{ER}_{160, t} = \frac{c_t - c_{t-160}}{\sum_{j=0}^{159} |c_{t-j} - c_{t-j-1}| + \epsilon}$：

   6. `macro_kaufman_er_160`（**ODD, `parity = -1`**）：$\text{ER}_{160, t} \in [-1, +1]$。
   7. `multiscale_er_align`（**EVEN, `parity = +1`**）：大小周期同向推进共振积 $\text{ER}_{10, t} \times \text{ER}_{160, t} \in [-1, +1]$。
   8. `macro_span_compression_160`（**EVEN, `parity = +1`**）：宏观箱体总宽与随机游走扩散尺度之比 $\text{clip}\!\left(\frac{S^{\text{wall}}_{t, 160}}{\sigma_t \sqrt{160}}, 0.0, 6.0\right)$（越小代表大级别横盘蓄势越紧）。

   ---

   #### 子族 `E5`（核心新增）：纯价格宏观筹码停留重心（TPO / POC）与边界墙硬度（4 个特征，取宏观窗口 $W_{\text{poc}} = 240$）

   > **实现红线（防对称破缺陷阱！）**：严禁使用普通分箱直方图 `np.argmax(hist)` 求筹码峰！因为当两个价格分箱停留次数并列最大时，`argmax` 固定取下标较小者，在价格反射 $p \mapsto -p$ 下高低分箱翻转，会直接破坏 `< 1e-12` 对称性！必须采用下列**对称网格幂次软重心（Symmetric Grid Soft-Mode POC）**，既平滑无跳变，又保证逐比特级精确奇偶对称！

   在时刻 $t$，考察严格前序窗口 $s \in \{t - W_{\text{poc}}, \dots, t - 1\}$（记 $W = 240$），其价格上下界为 $[L^{\text{wall}}_{t,W}, H^{\text{wall}}_{t,W}]$，中点 $M^{\text{mid}}_t = \frac{1}{2}(H^{\text{wall}}_{t,W} + L^{\text{wall}}_{t,W})$，跨度 $S_t = H^{\text{wall}}_{t,W} - L^{\text{wall}}_{t,W}$。
   取奇数个对称归一化网格点 $G = 21$：$u_m = \frac{2m}{G - 1} - 1 \in [-1, +1]$（$m = 0, \dots, 20$，显然 $u_{G-1-m} = -u_m$），对应对数价格网格 $g_m = M^{\text{mid}}_t + \frac{1}{2} S_t u_m$。
   计算前序每根 K 线 $[l_s, h_s]$ 对网格点 $g_m$ 的核覆盖停留密度：
   $$d_{s,m} = \max(0, g_m - h_s) + \max(0, l_s - g_m), \qquad \tau_m = \frac{1}{W} \sum_{s=t-W}^{t-1} \exp\!\left(-\frac{d_{s,m}}{0.5 \sigma_t}\right) \in (0, 1]$$
   以高集中度 6 次幂权重 $w_m = \frac{\tau_m^6}{\sum_{r=0}^{G-1} \tau_r^6 + \epsilon}$ 提取**筹码停留最密集重心价（Soft-Mode POC）**（采用首尾配对求和彻底消除浮点累加顺序误差）：
   $$P^{\text{POC}}_t = M^{\text{mid}}_t + \frac{S_t}{2} \sum_{m=0}^{(G-1)//2 - 1} (w_{G-1-m} - w_m) |u_m|$$
   *(代数对称证明：在 $\mathcal{R}$ 下，$\tau'_{G-1-m} = \tau_m \implies w'_{G-1-m} = w_m$，且 $M'^{\text{mid}}_t = -M^{\text{mid}}_t$，故 $P'^{\text{POC}}_t = -P^{\text{POC}}_t$ 达到机器精度 `< 1e-15` 精确变换！)*

   由此构造以下 4 个直击“脱离成本泥潭 vs 撞上钢筋铁墙”的高阶结构特征：

   9. `tpo_poc_dist_240`（**ODD, `parity = -1`**）：当前价格相对宏观筹码密集重心（POC）的无量纲脱离距离
      $$\text{tpo\_poc\_dist}_{240} = \text{clip}\!\left(\frac{c_t - P^{\text{POC}}_t}{\sigma_t}, \; -15.0, \; 15.0\right)$$
      *(物理含义：接近 $0$ 说明正处在过去 240 根成交摩擦最密集的泥潭中心；绝对值适度张开说明已挣脱核心成本区。)*
   10. `tpo_poc_escape_vel_240`（**ODD, `parity = -1`**）：近 5 根脱离宏观筹码重心的加速度
       $$\text{tpo\_poc\_escape\_vel}_{240} = \text{tpo\_poc\_dist}_{240, t} - \text{tpo\_poc\_dist}_{240, t-5}$$
       *(物理含义：直接捕捉“刚刚从 240 根横盘筹码峰边缘暴力点火拔起”的那一瞬间！)*
   11. `tpo_vacuum_density_240`（**EVEN, `parity = +1`**）：当前价格 $c_t$ 所在价位的前序驻留粘滞度（**真空区探针**）
       $$\text{tpo\_vacuum\_density}_{240} = \frac{1}{W} \sum_{s=t-W}^{t-1} \exp\!\left(-\frac{\max(0, c_t - h_s) + \max(0, l_s - c_t)}{0.5 \sigma_t}\right) \in [0, 1]$$
       *(物理含义：若该值 $> 0.45$，说明当前价位在过去 240 根被反复拉锯穿过上百次，属于重度绞肉带；若该值 $< 0.05$，说明当前价格已经冲入前序几乎无 K 线驻留的**筹码真空带（Low-Time Node）**，上方/下方毫无历史套牢盘羁绊，最易出现连续 5~12 根顺畅急推！)*
   12. `macro_wall_hardness_asym_240`（**ODD, `parity = -1`**）：脚下支撑墙硬度减头顶阻力墙硬度（**区分“单针乌龙孤顶” vs “多次冲高不破铁顶”**）
       统计前序 $W$ 根触及上沿墙 $1\sigma_t$ 带内的密度 $D^{\text{top}}_t = \frac{1}{W}\sum_{s=t-W}^{t-1} \mathbb{I}(h_s \ge H^{\text{wall}}_{t,W} - \sigma_t)$，与触及下沿墙 $1\sigma_t$ 带内的密度 $D^{\text{bot}}_t = \frac{1}{W}\sum_{s=t-W}^{t-1} \mathbb{I}(l_s \le L^{\text{wall}}_{t,W} + \sigma_t)$：
       $$\text{macro\_wall\_hardness\_asym}_{240} = \frac{D^{\text{bot}}_t - D^{\text{top}}_t}{D^{\text{bot}}_t + D^{\text{top}}_t + \epsilon} \in [-1, +1]$$
       *(物理含义：脚下是夯实 5 次的铁底而头顶仅是 1 根插针虚顶时接近 $+1$；头顶是久攻不下的密集铁顶时接近 $-1$。)*

   ---

   #### 子族 `E6`（核心新增）：连续 $K=12$ 根因果合成大棒序列——波段台阶递进与喇叭口过滤（3 个特征，粒度 $M_{\text{seq}} = 12$）

   模拟交易员真正切到大周期图表上看**连续一排 12 根高级别 K 线序列**的波段结构！
   在任意时刻 $t$，往回切出严格不重叠的连续 $K = 12$ 根 $M = 12$ 合成大棒序列（共回看 $144$ 根基础棒，按时间从旧到新编号 $q = 0, 1, \dots, 11$，其中第 $q=11$ 根恰好在当前时刻 $t$ 收盘）：
   $$H^{(12)}_{t,q} = \max_{0 \le j < 12} h_{t - (11-q)\cdot 12 - j}, \quad L^{(12)}_{t,q} = \min_{0 \le j < 12} l_{t - (11-q)\cdot 12 - j}, \quad C^{(12)}_{t,q} = c_{t - (11-q)\cdot 12}$$
   记相邻合成大棒的高点递进符号 $\Delta H_q = \operatorname{sign}\!\big(H^{(12)}_{t,q} - H^{(12)}_{t,q-1}\big) \in \{-1, 0, +1\}$，低点递进符号 $\Delta L_q = \operatorname{sign}\!\big(L^{(12)}_{t,q} - L^{(12)}_{t,q-1}\big) \in \{-1, 0, +1\}$（$q = 1, \dots, 11$，注意浮点比较加 `1e-12` 容差防噪音）：

   13. `htf_swing_step_12x12`（**ODD, `parity = -1`**）：高级别“高点抬高 + 低点抬高”波段台阶净得分 $\in [-1, +1]$
       $$\text{htf\_swing\_step}_{12\times 12} = \frac{1}{2(K - 1)} \sum_{q=1}^{K-1} \big(\Delta H_q + \Delta L_q\big)$$
       *(代数对称与几何美感：在反射 $\mathcal{R}$ 下，$\Delta H'_q = -\Delta L_q$ 且 $\Delta L'_q = -\Delta H_q$，故和式精确变号！在稳健台阶上涨中 $\Delta H_q=+1,\Delta L_q=+1$ 得分趋近 $+1$；而在上下双向扫损的喇叭口或收敛三角中 $\Delta H_q + \Delta L_q = 0$，得分自动归零！)*
   14. `htf_megaphone_chop_12x12`（**EVEN, `parity = +1`**）：高级别“高低点反向撕裂 / 喇叭口扫损度” $\in [0, 1]$
       $$\text{htf\_megaphone\_chop}_{12\times 12} = \frac{1}{K - 1} \sum_{q=1}^{K-1} \mathbb{I}\big(\Delta H_q \cdot \Delta L_q < 0\big)$$
       *(反射下 $\Delta H'_q \cdot \Delta L'_q = \Delta H_q \cdot \Delta L_q$，严格 EVEN！专门识别大级别外包扩张或反复吞没的宽幅洗盘绞肉机，防止小级别假突破追在喇叭口边缘。)*
   15. `htf_channel_linearity_12x12`（**ODD, `parity = -1`**）：连续 12 根合成大棒收盘价 $C^{(12)}_{t,0 \dots 11}$ 对时间序号 $0 \dots 11$ 的皮尔逊线性相关系数 $r \in [-1, +1]$
       *(衡量大周期趋势是沿笔直斜率通道推进 $|r| \to 1$，还是无序深 V 乱抽 $|r| \to 0$。)*

   > *(向量化性能提示：`E5` 与 `E6` 均可利用 `np.lib.stride_tricks.sliding_window_view` 纯矩阵向量化实现，单品种 5 万根 `5m` K 线耗时 `< 0.15 秒`，严禁写慢速纯 Python 双重循环！)*

   ---

   ## 四、 成交量、持仓量（$\Delta \text{OI}$）与 L2 盘口逐笔数据的演进定位

   **架构纪律：一期（v5.3）坚持 100% 纯价格底座以打通国内外全品种零样本检验；二期（Phase 2）将 OI 与 L2 作为独立正交元特征层挂载。**
   * 二期接入时，在每根 K 线闭合处将 Tick / L2 递归压缩为 4 个无量纲状态量并显式标注奇偶性：
     1. `oi_vol_efficiency`（EVEN, `+1`）：$\Delta \text{OI}_t / \max(\text{Vol}_t, 1)$（双开真增仓 vs 双平假反抽）；
     2. `signed_oi_impulse`（ODD, `-1`）：$\operatorname{sign}(c_t - o_t) \cdot \Delta \text{OI}_t / \operatorname{RollingMedian}_{60}(\text{Vol})$；
     3. `l2_ofi_ratio`（ODD, `-1`）：主动买吃单减主动卖吃单占总成交量比 $\in [-1, +1]$；
     4. `large_lot_conc`（EVEN, `+1`）：前 5% 大单切片成交占比。

   ---

   ## 五、 截面动量（Cross-Sectional Momentum）通俗定义与严格保对称接入规范

   ### 1. 本质区别
   * **时序动量（纵向自己比自己）**：看单品种自身均线与突破，但分不清是**“大盘普涨时排名倒数的弱跟风假突破”**，还是**“全市场领涨龙头 + 同板块共振点火”**。
   * **截面动量（横向同行比同行）**：在同一收盘时刻 $T$，将当前正在交易的所有活跃品种按过去 $k \in \{8, 24\}$ 根的无量纲动量 $z_{j,T}^{(k)} = (c_{j,T} - c_{j,T-k}) / \sigma_{j,T}$ 横向对比。

   ### 2. 三条硬工程铁律（防前视、防失真、保 100% 镜像对称）
   1. **严格按 `close_ts == T` 对齐**：绝不能按 `open_ts` 对齐；若当前时刻活跃在交易品种数 $|\mathcal{U}_T| < 5$（如凌晨仅剩原油交易），截面特征统一填中性值 `0.0`。
   2. **严格采用居中奇对称公式（严禁用 `[0, 1]` 普通分位排名）**：
      * `cs_rel_strength_{k}`（**ODD, `-1`**）：$z_{i,T}^{(k)} - \operatorname{median}_{j \in \mathcal{U}_T}(z_{j,T}^{(k)})$；
      * `cs_sym_rank_{k}`（**ODD, `-1`**）：$\frac{\sum_{j \in \mathcal{U}_T} \mathbb{I}(z_j < z_i) - \sum_{j \in \mathcal{U}_T} \mathbb{I}(z_j > z_i)}{\max(|\mathcal{U}_T| - 1, 1)} \in [-1, +1]$；
      * `cs_sector_peer_mean_{k}`（**ODD, `-1`**）：同板块**除自身外**其他活跃品种的 $z_{j,T}^{(k)}$ 均值。
   3. **接口解耦**：`compute_feature_frame(series)` 保持单品种纯函数不变；截面特征封装为独立可选层 `compute_cross_sectional_features(...)`，通过配置开关独立消融测试。

   ---

   ## 六、 转交本地 Agent 的分步执行清单（直接按此派单）

   1. **Step 0（松绑预热锁 + 修完 v5.2 十大底层 Bug）**：
      * 按本文**第〇节**修改 `data_guard.py`：引入 `warmup_bars: int = 700` 只读预热前缀 + `eval_window_mask`，恢复全周期 `MA(3..600)`，将 `get_permutation_mask_len` 修正为 `2 * max_horizon`；
      * 按《`self_learner_v5_2_code_audit.md`》逐条修完 `models.py`（删掉 `/ k_i` 除权）、`labels.py`（全面切换对数域精确对称障碍）、`pipeline.py`（重写完整冻结序列化与 Step B 真推理）、`data_guard.py`（早盘 `10:15` 休市扣减与涨跌停幅度判定）、`forward_xray.py` 与 `stats_gate.py` 的全部硬伤，跑通对称性与随机游走零均值单测。
   2. **Step 1（实装 `Family E` 全景多尺度特征族 `E1 ~ E6`）**：
      * 在 `features.py` 中用纯向量化 `sliding_window_view` 实现本文**第三节**全部 **20 个多尺度大视野特征**（支持按 `'E1'..'E6'` 细粒度开关），并加入反射对称单测断言：`max |f(P') - parity * f(P)| < 1e-12`！
      * 在 2025 Walk-Forward（Step A）中做严格消融对比：`Base(A~D)` vs `+ E1~E4（合成大棒与高低墙）` vs `+ E5~E6（TPO 筹码重心与大周期台阶序列）`，只保留带来净边际提升的子族。
   3. **Step 2（启动未触碰品种与国际市场 Zero-Shot 大考）**：
      * 将冻结后的模型零样本跑在**国内未入池期货（苹果、大豆、棉糖、螺纹等 Tier 2A）**与**国际趋势市场（`XAUUSD`、`OilUSD`、`BTC` Tier 2B）**上，筛出真正跨品种、跨市场不倒的纯价格硬核信号，最后再启封 `2026` 终考。