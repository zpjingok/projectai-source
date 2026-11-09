# 2026-11-08 — 研究台保存失败 `invalid ma_segments[4].period`

## 现象
- STR-V2-0012 点「保存当前标注 (s)」→ `400 Bad Request: invalid ma_segments[4].period`。

## 原因（已查清）
- 第 5 条均线高亮笔（index 4）用的是 MA300 或 MA600。
- commit d46a9df（11-07）只在前端加了 MA300/600；之后 `research-ui/schema.py` 的 `FOCUS_MA_PERIODS` 也补上了 300、600（11-07 07:58 改的，还没提交）。
- 磁盘上的代码已经接受 300/600（已用 `.venv` 验证）。但 8780 上正在跑的服务（pid 51797）是改之前启动的，内存里还是旧的周期表，所以拒绝了。

## 处理
- 不用改代码，重启研究台就行。
- ⚠️ 坑（第二次查才发现）：旧服务 pid 51797 是**后台脱离终端**跑的（stdout/stderr → `/dev/null`，可能是 agent 用 nohup 起的）。关终端窗口杀不掉它；再双击启动，新服务会因为 8780 端口被占直接退出，浏览器还连着旧服务 → 报错照旧。
- 正确做法：先 `kill <pid>`（用 `lsof -iTCP:8780 -sTCP:LISTEN` 查 pid），再双击 `启动研究台.command`，最后确认 pid 变了。
- 重启前：没保存的草稿会丢。可以先删掉那条 MA300/600 高亮笔，保存其余内容，重启后再画回来。

## 规则（已经写在 research-ui/CLAUDE.md §4.3）
- 新增图表均线要改三处：`app.js` 的 `MAS`、`app.js` 的 `MA_SEGMENT_PERIODS`、`schema.py` 的 `FOCUS_MA_PERIODS`；改了后端必须重启服务。

## 下一步
- kill 旧进程 + 重新启动后，再保存 0012（p2701，3m）。如果还报同样的错，把那条高亮笔的周期告诉 Claude。
