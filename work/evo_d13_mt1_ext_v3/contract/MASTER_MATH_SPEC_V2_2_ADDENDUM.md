# D13-MT1-EXT-V3-01 (`V2.2`) 数学规范修订锁（在 `V2.1` 基础上经 ZPJ 签收定版）

- **工单代号与定版版本**：`D13-MT1-EXT-V3-01`（`V2.2`）
- **基线来源**：继承 `V2.1` 全部 `11+6` 项数学根治架构，保持 `Downloads` 原件只读不改，将以下 `4` 项终审修订冻结于本卡契约。

## 1. 传导状态机巡航回踩衔接与走弱时钟修正（修订 `R1`）
1. **走弱时钟严格下降沿更新**：$\tau^{(s)}_{\text{weak},p}$ 仅在迟滞锁存器下降沿 $L^{(s)}_{\text{act},p,t-1}=1 \to L^{(s)}_{\text{act},p,t}=0$ 时更新（取消未锁存态 $v_{p,t-1}>0 \to v_{p,t}\le 0$ 分支，避免盘整期被动扣抵毛刺篡改回踩起算时刻）。
2. **`B_cruise` 内部三态互斥完备且连续衔接**：
   - **`STEADY_CRUISE_AB`**：$(L^{(s)}_{\text{act},a,t} = 1) \land (\tau^{(s)}_{\text{act},a} \le \tau^{\text{joint}}_{a,b})$（拓扑等价于快线在 $[\tau^{\text{joint}}_{a,b}, t]$ 全程锁存未断）；
   - **`PULLBACK_IN_CRUISE_AB`**：$L^{(s)}_{\text{act},a,t} = 0$，回踩耗时比 $\omega_{\text{pb},t} = \frac{t - \max(\tau^{(s)}_{\text{weak},a}, \tau^{\text{joint}}_{a,b})}{p_a / 2} \ge 0$；
   - **`S_RELAY_AB`**：$(L^{(s)}_{\text{act},a,t} = 1) \land (\tau^{(s)}_{\text{act},a} > \tau^{\text{joint}}_{a,b})$，中继修复比 $\lambda_{\text{relay},t} = \frac{\tau^{(s)}_{\text{act},a} - \max(\tau^{(s)}_{\text{weak},a}, \tau^{\text{joint}}_{a,b})}{p_a / 2} > 0$（恒严格大于 `0` 且与上一棒 `PULLBACK_IN_CRUISE_AB` 连续衔接，杜绝直跳 `STEADY_CRUISE_AB`）。
3. **初波顺排态双侧左截断保护**：`ORDERED_AB` 下若快线或慢线任一处于 `laminar_from_ready` 左截断状态，`lag_ratio` 置 `None`。

## 2. 阶段 `2` 门禁 `S2-G2` 双口径随机游走齐次性（修订 `R2`）
- **单位增量方差口径**（$A_t = \sigma = 1$）：全部 `11` 条均线（`p = 3..600`）的 $\text{Std}(Z^{\text{curv}})$、$\text{Std}(Z^{c})$、$\text{Std}(Z^{\text{tw},(m_3)})$ 落在 `[0.85, 1.15]`；
- **含盘中波动 `ATR60` 实测分母口径**：全部 `11` 条均线（`p = 3..600`）跨周期标准差 $\max/\min \le 1.15$。

## 3. 轨道外侧逆向极值近轨布朗上界（修订 `R3`）
- 轨内相对刺穿深度保留 $\rho^{\text{adv}}_{a,b,t} = -d^{\text{adv}}_{a,t} / G_{a,b,t} \equiv 1 - d^{\text{adv}}_{b,t} / G_{a,b,t}$ 与慢轨守卫 $\rho^{\text{adv}}_{a,b,t} \le 1 - \beta$（等价 $d^{\text{adv}}_{b,t} \ge \beta G_{a,b,t} > 0$）；
- 取消窄轨外侧反比放大的 $\rho^{\text{adv}} \ge -\alpha$ 下界，改用与补丁 D 对称的布朗归一化逆向极值偏离上界：
  $$Z^{\text{adv}}_{a,t}(s) = \frac{d^{\text{adv}}_{a,t}(s)}{\sqrt{\Psi(a)}} \le z_{\text{adv},\max}$$
  当 K 线刺入轨内（$d^{\text{adv}}_{a,t} \le 0$）时 $Z^{\text{adv}}_{a,t} \le 0$ 自动通过；$z_{\text{adv},\max} = 0$ 时退化为严格要求刺破快轨。

## 4. 独立验证脚本完备覆盖（修订 `R4`）
配套独立验证脚本 `tests/verify_v2_2_math_identities.py` 补全全部 `5` 类缺失反例与蒙特卡洛双口径核验。
