# 2026-11-12 · 看图页面整理（review_pages）

- ZPJ：两个 agent 每次生成 HTML 都开一个 run 文件夹，太乱；HTML 看完、策略进化后就没用，可以删。ZPJ 说 go，并让 Claude 一起整理 antigravity 的。
- 定下的规则（写进 `AGENTS.md` 合作一节，第 59 行）：看图页面一律放 `review_pages/`，命名 `YYYY-MM-DD_<agent>_<内容>.html`，不为它单开 run；标注另存成文件后页面随时可删（ZPJ 授权，只限该文件夹）。细则在 `review_pages/README.md`。
- 第一次整理：runs 里 22 个 HTML → 留 3 个搬到 `review_pages/`（Run 93 round7、Run 94 p/sh gallery、Run 91 S-0388/S-0391 参照页）；15 个（11.6 MB，标注或反馈都已存在别处）搬进 `review_pages/_to_delete/` 等 ZPJ 点头；4 个是生成脚本读的模板（Run 24 三个、Run 29 一个），留在原处。
- round4 / round5 没有逐图标注，ZPJ 的整体反馈在 RUN_REGISTRY 第 90、91 行和 NOW.md。
- folds.html 其实已标完（`fold_marks.txt`），NOW.md 里"等 ZPJ 标"那句已改。
- NOW.md 里的页面链接已改到新路径；FINDINGS / DECISIONS / 旧 log 里的旧路径按 README 对照表找。
- 注意：antigravity 现有的生成脚本仍写到自己的 run 文件夹，重跑后要手动挪；以后新脚本直接写到 `review_pages/`。
- ZPJ 已自己删掉 `_to_delete/` 的 15 个页面并提交 git；README、NOW.md 已改成"已删"。
