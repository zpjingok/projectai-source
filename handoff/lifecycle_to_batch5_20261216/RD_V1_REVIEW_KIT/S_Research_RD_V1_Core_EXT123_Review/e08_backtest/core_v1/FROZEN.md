# core_v1 冻结清单（core_v1.0.0）

- 冻结日期：2026-11-10（ZPJ 指示 Claude 冻结）。冻结后本文件夹任何文件都不再修改；要改新建 `e08_backtest/core_v2/`。
- 验收：Run 58（antigravity 施工与 Run 48 逐笔对齐）→ Run 59（Claude 独立验收：新截点对账 4,577/4,577、与实盘程序 75/75、锚定截断入场 300 / 离场 300 全一致；4 处测试与工具补齐，三轮复核）。
- 冻结时测试：17/17 通过。
- 用法：每个基于 core_v1 的结果 JSON 都要带 `build_core_manifest()` 生成的 manifest（版本号 + 各文件 sha256 + data_adapter sha256 + 数据截点）。
- 核对是否被改过：`cd e08_backtest/core_v1 && shasum -a 256 -c FROZEN.sha256`（应全部 OK）。

| 文件 | sha256 |
|---|---|
| `README.md` | `f1d3f2bf9e7b48b3d5e8ec33218746af9c8f3b8bed78df5a027a5c7e771f68cf` |
| `__init__.py` | `6841054e96d54210dfc01d26ea92ffdf51cc8c73850986fe48de45dc69127434` |
| `baselines.py` | `f093621b609695ce982c9e8199e0cdc92234c134888cd4f7aff34470c24ba7a8` |
| `data.py` | `c94209a73d19e88ea0f29118f0377a22a89b864cf7e81a9c6c9c007072db4241` |
| `features.py` | `cfed0c0662bec2f387ee870376d1f98e38b886ed7b8583c888d4d4209dc77e61` |
| `portfolio.py` | `2a36cfa7fdba6f640435c4e65f315ef5f22c895ccc14c02e94fe7441c83f863e` |
| `report.py` | `73a71a2cdda895f87dff934167d2e75f8cff0e7bb6869706903e853b9e53042d` |
| `sim.py` | `3f14436bfb279290cc683a5c435bfd5f610cbb7b6f0cdfcd05ce1ce77e31461d` |
| `tests/__init__.py` | `f8f4d24b1886ee48256af08b2bb295d23446183ba85d6652fae9088e16c3ffff` |
| `tests/test_core_v1.py` | `0a80af54272fec0cd0f92759c240fd0a42a709cf0163b2fa3cc5d77b0abfb904` |
| `timeline.py` | `10ebfef0647d82477d13fa120c4ebca4ac8efb4cb889bc4175804e4635d3a42a` |
