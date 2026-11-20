# 2026-11-16 · antigravity · 实时交易 Telegram 手机推送上线与 iOS 锁屏弹窗排查

- **最终结论**：已将 `实盘·Run48`、**全部独立影子策略（`P-G120 / P-H05 / P-DRL / P-G10m` 及 Run 123 新增的 `S-E2_2L3L / S-B1_Intra / M-Fan_Onset / M-Chan_Turn`，后续再增策略也自动涵盖）** 以及主组合 `组合·Cap7_XCH3` 动态接入 `live_monitor/monitor_daemon.py` 并重启守护进程（`PID: 31851`）；iPhone 锁屏无弹窗问题已通过修改 `/Users/zpjing/Downloads/speed20261027-v6-youtube-tuned(1).conf`（`bypass-system = false` + 顶置 Telegram 全段与 `IP-ASN` + Apple APNs 走 `PROXY`）在「配置（Config）」分流模式下验证彻底解决（`message_id=27, 28` 正常锁屏弹出）。

---

## 一、 核心决策与架构
1. **推送通道选择**：确定「macOS 本地生成双周期图 $\to$ Telegram Bot（`@S_Monitor123_bot`）$\to$ iPhone 接收」。本机 macOS 开启 FlClash TUN 模式，Python 标准库直连 Telegram API（实测传 ~300 KB PNG 耗时 ~14.85s，`send_telegram_photo` 超时设 `30.0s` 并加 3 次网络退避重试）。
2. **零外部依赖渲染方案**：`.venv` 与 `runtime/venvs/collectors/` 均无 `matplotlib`/`Pillow`；采用**纯 Python 生成 1080×1440 矢量 SVG + macOS 原生 `/usr/bin/sips` 转 PNG**（fallback `qlmanage`），确保在两套环境均零依赖运行。
3. **图面与配色定稿**：
   - **白底研究台风格**：画布 `#f6f7f9`、面板 `#ffffff`，阳线白底空心红框（`#d64b4b`）、阴线实心黑柱（`#171b22`）。
   - **全套 9 条均线**（对齐 `research-ui/data_adapter.py`）：`MA3` (`#6D7C95`)、`MA5` (`#3699B5`)、`MA10` (`#000000`)、`MA20` (`#E52DB7`)、`MA35` (`#FF5400`)、`MA50` (`#C9DDC5`)、`MA60` (`#2D871B`)、`MA120` (`#D2D2F4`)、`MA168` (`#5252EA`)。
   - **左上角徽章 & 左侧竖条（多红空绿 · 开深平浅）**：
     - 多单开仓：深红 `#d64b4b` 白字；多单平仓：浅红 `#f8b4b4` + `#d64b4b` 边框 + `#7f1d1d` 字（配文 `🔴`/`📕`）。
     - 空单开仓：深绿 `#1b8a5a` 白字；空单平仓：浅绿 `#a7e3c5` + `#1b8a5a` 边框 + `#0f5132` 字（配文 `🟢`/`📗`）。
   - **双周期上下布局**：上图大周期背景（锚定信号时点前 75 根，平仓往后带最多 10 根）；下图小周期信号 + 入场/止损/`+1R`/`+2R`（或离场连线与净盈亏 R）价格标尺胶囊。
4. **防炸群与扩展性**：
   - `notify_strategy_events(strategy_label, open_positions, closed_positions, state_dir, max_age_minutes=20.0)` 按 `f"{strategy_label}|{signal_id}"` 去重并落盘 `notified_state.json`；仅推送距收盘 `≤ 20 分钟` 的新事件；`--replay-local` 回放不推送。
   - 后续接入影子策略（如 `P-G120`、`S-trend`）只需在对应账本更新后传入新的 `strategy_label` 调用同一函数。

---

## 二、 改动文件与验证记录
- **新增**：`live_monitor/telegram_notifier.py`（sha256: `37b7d99ed70a`；兼容 Run 48 与 `shadow_strategy_ledgers.json` 全策略与组合单结构，`still_open`/`open_live_tail` 状态识别、单图大周期自动配对 `1d→2d` / `120m→1d` / `60m→240m` / `30m→120m` / `10m→60m`，并在图面标题与配文首行标明 `[策略标签]`；`alert_images/` 自动清理 7 天前旧图）
- **修改**：`live_monitor/monitor_daemon.py`（sha256: `db0d1d346745`，`_dispatch_telegram_alerts` 动态遍历 `standalone_strategies.forward_since_2026_11_09` 全部策略 + `实盘·Run48` + `组合·Cap7_XCH3`）
- **更新**：`NOW.md`（更新顶部及实盘前向状态）
- **本地状态（`.gitignore` 已忽略 `/live_monitor/state/`）**：
  - `live_monitor/state/telegram_secret.json`（保存 `bot_token`、`chat_id=7010562359`、`@S_Monitor123_bot`；Token 不入代码仓库）
  - `live_monitor/state/notified_state.json`（已预写入 40 笔历史在途 + 1959 笔历史平仓，重启不重发旧单）
  - `live_monitor/state/alert_images/`（自动清理 7 天前旧 `.png`）
- **验证通过**：
  - 11-17 新增策略验证：`影子·S-B1_Intra` 沪镍 `B1:30m(10/20)` 做空实推至手机成功（`errors: []`），`影子·M-Chan_Turn` 棕榈油 `1d→2d` 本地渲染图面核查清晰。
  - `.venv/bin/python -m unittest live_monitor/test_live_monitor.py`：12/12 通过（`OK`）。
  - `./live-monitor-service.sh stop && ./live-monitor-service.sh start && ./live-monitor-service.sh status`：已重启并由 `runtime/venvs/collectors/bin/python` 运行中（`PID: 31851`）。

---

## 三、 iPhone 锁屏不弹窗排查记录与「Config」分流最终修复
- **排查过程**：确认代码显式传 `disable_notification: false`；关闭 Mac 端 Telegram 客户端及「iPhone 镜像」、开启 iOS 通知三勾与关闭专注模式后，原小火箭「配置（Config）」分流模式下锁屏不弹（`message_id=19~26`），而切为全局「代理（Proxy）」立即弹出（`message_id=17, 18`）。
- **最终根因与已在 `/Users/zpjing/Downloads/speed20261027-v6-youtube-tuned(1).conf` 落地的修复**：
  1. `[General]` 将 `bypass-system = true` 改为 `bypass-system = false`（防止 iOS 锁屏后台扩展脱离 VPN 隧道）。
  2. `[Rule]` 顶部补全并置顶 Telegram 完整域名、`IP-CIDR`（含 `91.105.192.0/23`、`91.108.4.0/22`、`91.108.8.0/22`、`91.108.12.0/22`、`91.108.16.0/22`、`91.108.20.0/22`、`91.108.56.0/22`、`95.161.64.0/20`、`109.239.140.0/24`、`149.154.160.0/20`、`185.76.151.0/24`、IPv6 及 5 个官方 `IP-ASN` `62041, 62014, 59930, 44907, 211157`，均带 `no-resolve`）。
  3. `[Rule]` 顶部（排在后文 `DOMAIN-SUFFIX,apple.com,DIRECT` 之前）新增 Apple APNs 推送通道走 `PROXY`：`push.apple.com`、`push-apple.com.akadns.net`、`17.249.0.0/16`、`17.57.144.0/22`、`17.188.128.0/18`（均带 `no-resolve`）。
- **终验通过**：导入该 `.conf` 并切回「配置（Config）」分流模式后，锁屏发送 `message_id=27, 28` 实测正常弹出通知。

---

## 四、 2026-11-17 · 信号推送策略白名单过滤（仅推送 `A2 ★ P-G10m_StepBE_W25`）
- **需求**：用户指令“以后 只发我 A2 ★ P-G10m_StepBE_W25 这个策略的信号”。
- **实施改动**：
  1. `live_monitor/config.json`：新增配置项 `"telegram_alert_strategies": ["P-G10m_StepBE_W25"]`（便于后续扩展与随时维护）。
  2. `live_monitor/monitor_daemon.py`：`_dispatch_telegram_alerts` 增加 `config` 参数与策略白名单过滤逻辑，默认仅匹配 `P-G10m_StepBE_W25`，推送标签格式为 `A2 ★ P-G10m_StepBE_W25`；屏蔽实盘 Run 48、其余 13 个影子策略及 Cap-7 组合推送。
  3. `live_monitor/telegram_notifier.py`：去重增加别名 cross-check（`影子·P-G10m_StepBE_W25|*` 与 `A2 ★ P-G10m_StepBE_W25|*` 双向互斥），历史开平仓信号完全对齐，避免重命名标签引起的偶发重复推送。
  4. `live_monitor/state/notified_state.json`：同步更新已有历史开仓（4 笔）与平仓（49 笔）去重集合。
  5. **服务验证**：重启 `./live-monitor-service.sh`（新 PID: `76072`），首轮巡检 176.08s 无报错运行完毕，通过 12/12 单元测试。

---

## 五、 2026-11-17 · 增补 5 个策略/组合信号通知（共 6 个策略）
- **需求**：用户指令“增加 PORT_Core3_XCH3_Uncapped,PORT_R48_G120_XCH3_Cap7,P-G120_Tiered,Run48_Base,P-G120 的信号通知”。
- **实施改动**：
  1. `live_monitor/config.json`：更新 `"telegram_alert_strategies"` 列表为：
     - `P-G10m_StepBE_W25`（保留原选项，标签：`A2 ★ P-G10m_StepBE_W25`）
     - `PORT_Core3_XCH3_Uncapped`（组合层，标签：`组合·PORT_Core3_XCH3_Uncapped`）
     - `PORT_R48_G120_XCH3_Cap7`（组合层，标签：`组合·PORT_R48_G120_XCH3_Cap7`）
     - `P-G120_Tiered`（换装升级席位，标签：`影子·P-G120_Tiered`）
     - `Run48_Base`（现役基线，关联 `实盘·Run48` 实盘信号通道，标签：`实盘·Run48`）
     - `P-G120`（原版 120m 齿轮，标签：`影子·P-G120`）
  2. `live_monitor/monitor_daemon.py`：扩展 `portfolio_ledgers` 动态遍历逻辑，支持精准过滤匹配上述指定的组合账本与独立策略。
  3. `live_monitor/state/notified_state.json`：预录入两套新增组合账本全部历史已开平仓位（15 笔平仓 + 5 笔在途），杜绝重启后偶发性补发旧信号。
  4. **服务验证**：
     - 12/12 单元测试通过（`OK`）。
     - 重启 `./live-monitor-service.sh`，运行中（`PID: 80525`）。

---

## 六、 2026-11-18 · 推送文案首行格式、品种简称 `#` 标签化与 Emoji 终稿
- **需求**：
  - 多头平仓 `❌`、空头平仓 `❎` 新图标保持确认。
  - 多头开仓换回原图标 `🔴`、空头开仓换回原图标 `🟢`。
  - 品种名称剔除 "加权指数" / "股指指数" / "指数" 后缀。
  - 品种简称前面统一增加 `#`（在 Telegram 自动成为可聚合过滤的 hashtag）。
  - 首行格式固定为：`{icon} 平仓/开仓·做多/空 #{品种简称} {交易周期} [{策略名}]`
- **实施改动**：
  1. `live_monitor/telegram_notifier.py`：
     - `format_position_caption` 与 `render_position_chart_png`：
       ```python
       raw_name = norm["name"]
       clean_name = raw_name.replace("加权指数", "").replace("股指指数", "").replace("指数", "").strip()
       name_display = html.escape(f"#{clean_name}")

       if direction == "long":
           icon = "🔴" if not is_closed else "❌"
       else:
           icon = "🟢" if not is_closed else "❎"

       clean_pair = html.escape(pair_display.split(":")[-1] if ":" in pair_display else pair_display).replace("-&gt;", "→").replace("->", "→")
       action_cn = "平仓" if is_closed else "开仓"
       title_line = f"{icon} <b>{action_cn}·{dir_cn} {name_display} {clean_pair} [{strat}]</b>"
       ```
  2. **验证**：
     - 测试实机推送（空头平仓、空头开仓、多头平仓、多头开仓）已送达手机。
     - 12/12 单元测试通过（`OK`）。
     - 重启后台服务 `./live-monitor-service.sh`，运行中（新 PID: `35518`）。

---

## 七、 2026-11-18 · 增补 NR-P1_B3B_LC6、ZP-5m10m_LC6、P-G10m_Char1v2_R2 实时提醒
- **需求**：用户确认将 `NR-P1_B3B_LC6`、`ZP-5m10m_LC6`、`P-G10m_Char1v2_R2` 加入 Telegram 提醒。
- **实施改动**：
  1. `live_monitor/config.json`：`telegram_alert_strategies` 扩充至 9 个策略（追加 `NR-P1_B3B_LC6`、`ZP-5m10m_LC6`、`P-G10m_Char1v2_R2`）。
  2. `live_monitor/state/notified_state.json`：预写入该 3 个策略历史 10 笔在途持仓与 222 笔前向已平仓单据，彻底杜绝重启后历史信号补发。
  3. **服务验证**：
     - 12/12 项单元测试通过（`OK`）。
     - 重启 `./live-monitor-service.sh`，守护进程平稳运行中（新 PID: `58736`）。

---

## 八、 2026-11-18 · 空开图标优化为 🈳
- **需求**：用户指令将空头开仓（空开）图标由 `🟢` 修改为 `🈳`。
- **实施改动**：
  1. `live_monitor/telegram_notifier.py`：
     - 调整 `format_position_caption` 的图标映射：
       ```python
       if direction == "long":
           icon = "🔴" if not is_closed else "❌"
       else:
           icon = "🈳" if not is_closed else "❎"
       ```
  2. **验证**：
     - 模拟真实持仓测试推送（空开 `🈳` 与 空平 `❎`）实测发送 Telegram 成功。
     - 12/12 单元测试通过（`OK`）。
     - 重启后台服务 `./live-monitor-service.sh`（新 PID: `60544`）。

---

## 九、 2026-11-19 · 接入 WTA-Onset_ZC3T_Slope 提醒与 17:32 后无推送排查
- **需求**：
  1. 接入 `WTA-Onset_ZC3T_Slope`（第 #24 席起爆 A/B 影子账本）的 Telegram 实时提醒。
  2. 排查今天 17:32（美西时间 PST，即北京时间 09:32）之后为何没有收到提醒。
- **实施改动**：
  1. `live_monitor/config.json`：`telegram_alert_strategies` 扩充至 10 个策略（追加 `"WTA-Onset_ZC3T_Slope"`）。
  2. `live_monitor/state/notified_state.json`：预填 `影子·WTA-Onset_ZC3T_Slope` 历史持仓（4 笔当前持仓 + 118 笔历史平仓），杜绝重启补发骚扰。
  3. **17:32 之后无推送原因定位**：
     - **时区与交易时段对应**：美西 PST 17:32 为北京时间 09:32（早盘开盘刚过半小时）。当时最后一条推送为 `SHFE.sn` 10m 空开。
     - **守护进程中断与超时防骚扰拦截**：后台服务进程因重启/中断，于北京时间 16:40（PST 00:40）重新拉起。由于日盘交易已于 15:00（PST 23:00）收盘，日盘白天产生的所有新信号均已过去 1.5~6 小时，被 `telegram_notifier.py` 中的 `_event_age_minutes > 20.0` 严格拦截（历史积压不补发）。
     - **休市无新行情**：国内期货 15:00~21:00（北京时间）全市场收盘休市，无任何新 Bar 生成。夜盘于北京时间 21:00 开市后恢复实时推送。
  4. **验证**：
     - 12/12 单元测试通过（`OK`）。
     - 重启 `./live-monitor-service.sh`，当前运行中（PID: `87306`）。

---

## 十、 2026-11-19 · 平仓提醒增加盈亏双图标（🎯盈利 / 💥亏损）
- **需求**：平仓标题在第一个图标后根据平仓盈亏追加 emoji：盈利使用 `🎯`，亏损使用 `💥`。开仓保持原样。
  - 多头开仓：`🔴 开仓·做多 #品种 周期 [策略]`
  - 空头开仓：`🈳 开仓·做空 #品种 周期 [策略]`
  - 多头平仓（盈利）：`❌  🎯 平仓·做多 #品种 周期 [策略]`
  - 多头平仓（亏损）：`❌  💥 平仓·做多 #品种 周期 [策略]`
  - 空头平仓（盈利）：`❎  🎯 平仓·做空 #品种 周期 [策略]`
  - 空头平仓（亏损）：`❎  💥 平仓·做空 #品种 周期 [策略]`
- **实施改动**：
  1. `live_monitor/telegram_notifier.py`：
     - 在 `format_position_caption` 的平仓分支计算 `is_profit = net_r > 0 or (net_r == 0 and float(pos.get("pnl") or pos.get("ret_r") or 0.0) > 0)`。
     - 标题格式更新为：`title_line = f"{icon}  {pnl_emoji} <b>{action_cn}·{dir_cn} {name_display} {clean_pair} [{strat}]</b>"`。
  2. **加固与验证**：
     - 模拟平仓盈利（`🎯`）与平仓亏损（`💥`）实测发送 Telegram 成功送达。
     - 12/12 单元测试通过（`OK`）。
     - 重启后台服务 `./live-monitor-service.sh`（新 PID: `46968`）。

---

## 十一、 2026-11-19 · 增补 S-B1_StepBE_W25 实时提醒
- **需求**：将独立影子策略 `S-B1_StepBE_W25` 纳入 Telegram 实时提醒白名单。
- **实施改动**：
  1. `live_monitor/config.json`：`telegram_alert_strategies` 扩充至 11 个策略（追加 `"S-B1_StepBE_W25"`）。
  2. `live_monitor/state/notified_state.json`：预写入 `影子·S-B1_StepBE_W25` 全部历史持仓（11 笔在途持仓 + 87 笔前向平仓单据），防止重启补发历史单刷屏。
  3. **服务验证**：
     - 12/12 项单元测试通过（`OK`）。
     - 重启 `./live-monitor-service.sh`，当前平稳运行中（新 PID: `17679`）。
