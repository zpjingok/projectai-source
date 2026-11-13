# 中国期货15品种交易成本：官方原文核验报告（部分数据待补）

查询截止：2026-11-11 07:51:25 PST（美国太平洋标准时间）；对应北京时间 2026-11-11 23:51:25。行情统一优先采用2026-11-11日终官方结算价。

## 完整度与先读结论
- 本报告不是15品种全量完成：可完整计算IM、sc、ao、br、ni、ru、sn、sp；SA/SH可算保证金但手续费单位原文未明确，因此费额/折合tick不算；OI仅能计算固定往返费，LC缺官方行情；jm、lh、p因大商所原文持续无法访问而全部数值保留“未查到”。
- OI最新版规格PDF404/504，因此乘数、tick不从第三方补数。SA规格仅取得2019官方合约，发布/生效日期未查到（仅有审议日），详见限制。
- LC已核对2026-09-18手续费公告、2026-09-21国庆风控公告及2026版业务细则；但没有本日官方逐合约参数或行情，不能确认主力，更不计算金额。
- 所有品种“日盘通常买卖价差”均未找到符合要求的公开统计；不以某一刻盘口、主观经验或做市义务代替。
- 需要浏览器补查：DCE全部、GFEX日参数/日行情、OI新版规格；CFFEX CSV建议补核GBK编码。INE入口curl受人机识别影响，但官方静态JSON已经成功取得。

## 计算口径
- 手续费率单位“成交额万分之”表示value/10000。CZCE的SA/SH原表仅写“比例值1”，未在已取得原文中定义万分比单位；本报告只保留原始值，不猜换算单位，也不计算这两个品种的费额及折合tick。
- 上期所与能源中心日度结算数据优先于旧版收费总表；纸浆当前为万分之0.2，不使用旧总表万分之0.5。
- 所有计算以同一官方结算价同时代入开仓和平今两腿，不代表实际成交价；没有估算行情。
- 仅包含投机一般交易手续费；套保优惠另述。
- 价差、滑点、期货公司佣金、申报费未纳入一开一平成交手续费。
- 一手保证金是静态占用，不是交易损失上限，也不是账户可安全交易所需全部资金。

## 总表
表内结算价、主力及持仓以2026-11-11为数据交易日；手续费/保证金日期见各行来源及后续逐品种明细。乘数和tick按各品种规则日期，不把查询日当规则生效日。
|品种|主力；结算价|乘数|最小价位；每手tick元|开仓/平昨/平今|投机保证金|一手保证金元|平今往返费元；tick|来源|
|---|---|---|---|---|---|---|---|---|
|IM 中证1000股指|IM2612；6628.4|200 元/指数点/手|0.2；40|0.23（成交额万分之）/0.23（成交额万分之）/2.3（成交额万分之）|12%|159081.6|335.39704；8.384926|[CP](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv) [CQ](http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv) [CR](http://www.cffex.com.cn/cn/ssxz/20220718/43093.html) [CF](http://www.cffex.com.cn/cn/jystz/20230317/31868.html)|
|OI 菜油|OI701；9844|未查到|未查到；未查到|2元/手/2元/手/2元/手|7%|未查到|4；未查到|[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt) [CZQ](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)|
|SA 纯碱|SA701；968|20 吨/手|1；20|未查到/未查到/未查到|8%|1548.8|未查到；未查到|[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt) [CZQ](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)|
|SH 烧碱|SH701；1556|30 干吨/手|1；30|未查到/未查到/0元/手|8%|3734.4|未查到；未查到|[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt) [CZQ](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)|
|jm 焦煤|未查到；未查到|未查到|未查到；未查到|未查到/未查到/未查到|未查到|未查到|未查到；未查到|未取得官方原文|
|lh 生猪|未查到；未查到|未查到|未查到；未查到|未查到/未查到/未查到|未查到|未查到|未查到；未查到|未取得官方原文|
|p 棕榈油|未查到；未查到|未查到|未查到；未查到|未查到/未查到/未查到|未查到|未查到|未查到；未查到|未取得官方原文|
|lc 碳酸锂|未查到；未查到|1 吨/手|20；20|0.8（成交额万分之）/0.8（成交额万分之）/0.8（成交额万分之）|15%（公告常态，日度待核）|未查到|未查到；未查到|[GR](http://www.gfex.com.cn/gfex/pzxz/202307/1691b8534c2a489ebc84dba2215ca3de.shtml) [GF](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml) [GM](http://www.gfex.com.cn/gfex/tzts/202609/2d78882977d04b86a7837fb07c16f9cf.shtml)|
|sc 原油|sc2701；584.1|1000 桶/手|0.1；100|20元/手/20元/手/0元/手|20%|116820|20；0.2|[IQ](https://www.ine.cn/data/tradedata/future/dailydata/kx20261111.dat) [IS](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat) [IR](https://www.shfe.com.cn/regulation/ineregulation/businessmethods/others/201706/t20170616_792421.html)|
|ao 氧化铝|ao2701；2643|20 吨/手|1；20|1（成交额万分之）/1（成交额万分之）/1（成交额万分之）|11%|5814.6|10.572；0.5286|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rao](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829969.html)|
|br 丁二烯橡胶|br2701；15185|5 吨/手|5；25|0.2（成交额万分之）/0.2（成交额万分之）/0.2（成交额万分之）|12%|9111|3.037；0.12148|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rbr](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829967.html)|
|ni 镍|ni2701；121970|1 吨/手|10；10|3元/手/3元/手/3元/手|12%|14636.4|6；0.6|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rni](https://www.shfe.com.cn/regulation/exchangerules/productrules/202603/t20260327_830916.html)|
|ru 橡胶|ru2701；19195|10 吨/手|5；50|3元/手/3元/手/0元/手|9%|17275.5|3；0.06|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rru](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829973.html)|
|sn 锡|sn2612；349060|1 吨/手|10；10|3元/手/3元/手/3元/手|14%|48868.4|6；0.6|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rsn](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829959.html)|
|sp 纸浆|sp2701；4692|10 吨/手|2；20|0.2（成交额万分之）/0.2（成交额万分之）/0（成交额万分之）|7%|3284.4|0.9384；0.04692|[SQ](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat) [SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat) [Rsp](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829972.html)|

## 逐品种明细与计算（每个数值带出处/日期）

### IM 中证1000股指（中金所）
- **合约乘数**：200 元/指数点/手。[中国金融期货交易所中证1000股指期货合约交易细则](http://www.cffex.com.cn/cn/ssxz/20220718/43093.html)；2022-07-18（发布）
- **最小变动价位**：0.2 指数点。[中国金融期货交易所中证1000股指期货合约交易细则](http://www.cffex.com.cn/cn/ssxz/20220718/43093.html)；2022-07-18（发布）
- **每手每tick元**：40 元/手/tick。计算；输入链接：<http://www.cffex.com.cn/cn/ssxz/20220718/43093.html>；2026-11-11
  - 算式：`200×0.2=40.0`。
- **主力合约**：IM2612 合约。[中金所2026-11-11日行情CSV](http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv)；2026-11-11（数据交易日）
- **主力日终持仓**：290211 手。[中金所2026-11-11日行情CSV](http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv)；2026-11-11（数据交易日）
- **官方价格**：6628.4 指数点（当日结算价）。[中金所2026-11-11日行情CSV](http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv)；2026-11-11（数据交易日）
- **投机保证金**：12 %。[中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）
- **套保保证金**：12 %。[中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）
- **手续费开仓**：0.23（成交额万分之）。[中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）
- **手续费平昨**：0.23（成交额万分之）。[中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）
- **手续费平今**：2.3（成交额万分之）。[关于调整股指期货手续费标准的通知](http://www.cffex.com.cn/cn/jystz/20230317/31868.html)；2023-03-17（发布）
- **主力/非主力手续费**：最新已刊参数对IM2611、IM2612、IM2703、IM2706一般交易费均万分之0.23，平今收取率均1000%；未区分主力/非主力。[中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：159081.6 元/手。
  - 算式：`6628.4×200×12%=1325680.0×0.12=159081.6`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：335.39704 元/手。
  - 算式：`6628.4×200×0.23/10000 + 6628.4×200×2.3/10000 = 30.49064+304.9064=335.39704`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：8.384926 tick。
  - 算式：`(30.49064+304.9064)÷40.0=8.384926`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- 股指期货另有申报费，未纳入本题的一开一平成交手续费；主力按日终持仓而非日内交易量判定。CSV中文乱码已用中文公告交叉核验，建议浏览器补核表头。

### OI 菜油（郑商所）
- **合约乘数**：未查到。未查到
- **最小变动价位**：未查到。未查到
- **每手每tick元**：未查到。未查到
- **主力合约**：OI701 合约。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **主力日终持仓**：269072 手。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **官方价格**：9844 元/吨（当日结算价）。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **投机保证金**：7 %。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **套保保证金**：未查到。未查到
- **手续费开仓**：2元/手。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **手续费平昨**：2元/手。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **手续费平今**：2元/手。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；本品种所有上市合约一般交易费和平今费分别相同。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：未查到。
- **开仓+平今总手续费**：4 元/手。
  - 算式：`2.0+2.0=4.0`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)，2026-11-11数据交易日）：OI611 20%；OI701 7%；OI703 7%；OI705 7%；OI707 7%；OI709 7%。
- 日度表未写起止区间，不据此断言永久/临时。交割月合约高于普通月份，见逐合约表。
- 官网2026版菜油业务细则PDF下载失败（404/504）；未用搜索摘要或第三方转载填合约乘数与tick。因此一手保证金、折合tick未计算；固定手续费往返可以计算。

### SA 纯碱（郑商所）
- **合约乘数**：20 吨/手。[郑州商品交易所纯碱期货合约（附件1）](https://www.czce.com.cn/cn/rootfiles/2019/12/02/1572879259813464-1572879259856278.pdf)；2019-11-21（审议通过（原文未列发布/生效日））
- **最小变动价位**：1 元/吨。[郑州商品交易所纯碱期货合约（附件1）](https://www.czce.com.cn/cn/rootfiles/2019/12/02/1572879259813464-1572879259856278.pdf)；2019-11-21（审议通过（原文未列发布/生效日））
- **每手每tick元**：20 元/手/tick。计算；输入链接：<https://www.czce.com.cn/cn/rootfiles/2019/12/02/1572879259813464-1572879259856278.pdf>；2026-11-11
  - 算式：`20×1=20`。
- **主力合约**：SA701 合约。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **主力日终持仓**：1147061 手。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **官方价格**：968 元/吨（当日结算价）。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **投机保证金**：8 %。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **套保保证金**：未查到。未查到
- **手续费开仓**：未查到。未查到：已取得原表比例值1.0，但已取得官方原文未注明万分比换算单位，保留在raw_fee_fields
- **手续费平昨**：未查到。未查到：已取得原表比例值1.0，但已取得官方原文未注明万分比换算单位，保留在raw_fee_fields
- **手续费平今**：未查到。未查到：已取得原表比例值1.0，但已取得官方原文未注明万分比换算单位，保留在raw_fee_fields
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；本品种所有上市合约一般交易费和平今费分别相同。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：1548.8 元/手。
  - 算式：`968.0×20×8.0%=19360.0×0.08=1548.80`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)，2026-11-11数据交易日）：SA611 20%；SA612 8%；SA701 8%；SA702 8%；SA703 8%；SA704 8%；SA705 8%；SA706 8%；SA707 8%；SA708 8%；SA709 8%；SA710 8%。
- 日度表未写起止区间，不据此断言永久/临时。交割月合约高于普通月份，见逐合约表。
- 乘数/tick仅取得2019版官方合约原文，新版业务细则PDF404；原文只有审议日期，发布/生效日期未查到，不能把URL日期冒充发布日期。
- 严格单位限制：CZP原文写交易手续费1.00、收取方式“比例值”，却未给出该值是百分比/万分比的单位定义。第三方转载称万分之一，但没有成功定位并读取交易所对应公告原文，因此不将该说法作为官方核验结论；费率换算单位及费额/折合tick写未查到。SH平今原始值0明确可确认免收，但普通费率仍待单位核对。

### SH 烧碱（郑商所）
- **合约乘数**：30 干吨/手。[郑州商品交易所烧碱期货合约（附件1）](https://www.czce.com.cn/cn/uploadfile/2023/09/08/20230908182945148.docx)；2023-09-15（生效）
- **最小变动价位**：1 元/吨。[郑州商品交易所烧碱期货合约（附件1）](https://www.czce.com.cn/cn/uploadfile/2023/09/08/20230908182945148.docx)；2023-09-15（生效）
- **每手每tick元**：30 元/手/tick。计算；输入链接：<https://www.czce.com.cn/cn/uploadfile/2023/09/08/20230908182945148.docx>；2026-11-11
  - 算式：`30×1=30`。
- **主力合约**：SH701 合约。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **主力日终持仓**：259825 手。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **官方价格**：1556 元/吨（当日结算价）。[郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **投机保证金**：8 %。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **套保保证金**：未查到。未查到
- **手续费开仓**：未查到。未查到：已取得原表比例值1.0，但已取得官方原文未注明万分比换算单位，保留在raw_fee_fields
- **手续费平昨**：未查到。未查到：已取得原表比例值1.0，但已取得官方原文未注明万分比换算单位，保留在raw_fee_fields
- **手续费平今**：0元/手。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；本品种所有上市合约一般交易费和平今费分别相同。[郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：3734.4 元/手。
  - 算式：`1556.0×30×8.0%=46680.0×0.08=3734.40`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[CZP](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)，2026-11-11数据交易日）：SH611 20%；SH612 8%；SH701 8%；SH702 8%；SH703 8%；SH704 8%；SH705 8%；SH706 8%；SH707 8%；SH708 8%；SH709 8%；SH710 8%。
- 日度表未写起止区间，不据此断言永久/临时。交割月合约高于普通月份，见逐合约表。
- 严格单位限制：CZP原文写交易手续费1.00、收取方式“比例值”，却未给出该值是百分比/万分比的单位定义。第三方转载称万分之一，但没有成功定位并读取交易所对应公告原文，因此不将该说法作为官方核验结论；费率换算单位及费额/折合tick写未查到。SH平今原始值0明确可确认免收，但普通费率仍待单位核对。

### jm 焦煤（大商所）
- **合约乘数**：未查到。未查到
- **最小变动价位**：未查到。未查到
- **每手每tick元**：未查到。未查到
- **主力合约**：未查到。未查到
- **主力日终持仓**：未查到。未查到
- **官方价格**：未查到。未查到
- **投机保证金**：未查到。未查到
- **套保保证金**：未查到。未查到
- **手续费开仓**：未查到。未查到
- **手续费平昨**：未查到。未查到
- **手续费平今**：未查到。未查到
- **主力/非主力手续费**：未查到。未查到
- **一手保证金**：未查到。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- 大商所官网与具体公告均无法取得原文：WebFetch 412；curl HTTP500空响应，HTTPS SSL EOF。第三方数据未写入任何数值字段。主力、现价、合约规格、手续费及实际保证金均未查到。

### lh 生猪（大商所）
- **合约乘数**：未查到。未查到
- **最小变动价位**：未查到。未查到
- **每手每tick元**：未查到。未查到
- **主力合约**：未查到。未查到
- **主力日终持仓**：未查到。未查到
- **官方价格**：未查到。未查到
- **投机保证金**：未查到。未查到
- **套保保证金**：未查到。未查到
- **手续费开仓**：未查到。未查到
- **手续费平昨**：未查到。未查到
- **手续费平今**：未查到。未查到
- **主力/非主力手续费**：未查到。未查到
- **一手保证金**：未查到。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- 大商所官网与具体公告均无法取得原文：WebFetch 412；curl HTTP500空响应，HTTPS SSL EOF。第三方数据未写入任何数值字段。主力、现价、合约规格、手续费及实际保证金均未查到。

### p 棕榈油（大商所）
- **合约乘数**：未查到。未查到
- **最小变动价位**：未查到。未查到
- **每手每tick元**：未查到。未查到
- **主力合约**：未查到。未查到
- **主力日终持仓**：未查到。未查到
- **官方价格**：未查到。未查到
- **投机保证金**：未查到。未查到
- **套保保证金**：未查到。未查到
- **手续费开仓**：未查到。未查到
- **手续费平昨**：未查到。未查到
- **手续费平今**：未查到。未查到
- **主力/非主力手续费**：未查到。未查到
- **一手保证金**：未查到。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- 大商所官网与具体公告均无法取得原文：WebFetch 412；curl HTTP500空响应，HTTPS SSL EOF。第三方数据未写入任何数值字段。主力、现价、合约规格、手续费及实际保证金均未查到。

### lc 碳酸锂（广期所）
- **合约乘数**：1 吨/手。[广州期货交易所碳酸锂期货、期权业务细则](http://www.gfex.com.cn/gfex/pzxz/202307/1691b8534c2a489ebc84dba2215ca3de.shtml)；2026-05-28（发布）
- **最小变动价位**：20 元/吨。[广州期货交易所碳酸锂期货、期权业务细则](http://www.gfex.com.cn/gfex/pzxz/202307/1691b8534c2a489ebc84dba2215ca3de.shtml)；2026-05-28（发布）
- **每手每tick元**：20 元/手/tick。计算；输入链接：<http://www.gfex.com.cn/gfex/pzxz/202307/1691b8534c2a489ebc84dba2215ca3de.shtml>；2026-11-11
  - 算式：`1×20=20`。
- **主力合约**：未查到。未查到
- **主力日终持仓**：未查到。未查到
- **官方价格**：未查到。未查到
- **投机保证金**：15 %。[关于2026年国庆节假期调整相关期货合约涨跌停板幅度和交易保证金标准的通知](http://www.gfex.com.cn/gfex/tzts/202609/2d78882977d04b86a7837fb07c16f9cf.shtml)；2026-09-21（发布）
- **套保保证金**：14 %。[关于2026年国庆节假期调整相关期货合约涨跌停板幅度和交易保证金标准的通知](http://www.gfex.com.cn/gfex/tzts/202609/2d78882977d04b86a7837fb07c16f9cf.shtml)；2026-09-21（发布）
- **手续费开仓**：0.8（成交额万分之）。[关于调整碳酸锂期货相关合约交易指令每次最小开仓下单数量、交易手续费标准及交易限额的通知](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml)；2026-09-18（发布）
- **手续费平昨**：0.8（成交额万分之）。[关于调整碳酸锂期货相关合约交易指令每次最小开仓下单数量、交易手续费标准及交易限额的通知](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml)；2026-09-18（发布）
- **手续费平今**：0.8（成交额万分之）。[关于调整碳酸锂期货相关合约交易指令每次最小开仓下单数量、交易手续费标准及交易限额的通知](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml)；2026-09-18（发布）
- **主力/非主力手续费**：已核验公告不按主力/非主力区分，但按具体月份规定：LC2610—LC2709万分之0.8，平今同；后续新挂牌月份须另查，LC2710/LC2711本次未取得原文。[关于调整碳酸锂期货相关合约交易指令每次最小开仓下单数量、交易手续费标准及交易限额的通知](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml)；2026-09-18（发布）
- **一手保证金**：未查到。
- **开仓+平今总手续费**：未查到。
- **总手续费折合tick**：未查到。
- **正常日盘通常买一卖一价差**：未查到。
- 每次最小开仓数量是2手（GF，2026-09-22起），最小平仓1手。因此虽然可数学计算一手名义成本，不能据此认为实际可以单手开仓。当前主力及价格未从官方行情核验，不计算金额。交割月20%见GR，不拿其5%最低合约保证金替代15%常态。
- **假期临时/常态区别**：[GM](http://www.gfex.com.cn/gfex/tzts/202609/2d78882977d04b86a7837fb07c16f9cf.shtml)（2026-09-21发布）规定2026-09-29结算起投机17%、套保16%；2026-10-08恢复后相关主力首个未单边市结算起回到普通月份投机15%、套保14%。当日逐合约实际比例未抓到，不能将该公告常态误标成逐合约已核验数据。

### sc 原油（上期能源）
- **合约乘数**：1000 桶/手。[上海国际能源交易中心原油期货标准合约](https://www.shfe.com.cn/regulation/ineregulation/businessmethods/others/201706/t20170616_792421.html)；2017-06-16（页面标示发布日）
- **最小变动价位**：0.1 元/桶。[上海国际能源交易中心原油期货标准合约](https://www.shfe.com.cn/regulation/ineregulation/businessmethods/others/201706/t20170616_792421.html)；2017-06-16（页面标示发布日）
- **每手每tick元**：100 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/ineregulation/businessmethods/others/201706/t20170616_792421.html>；2026-11-11
  - 算式：`1000×0.1=100.0`。
- **主力合约**：sc2701 合约。[上海国际能源交易中心期货日行情](https://www.ine.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：25617 手。[上海国际能源交易中心期货日行情](https://www.ine.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：584.1 元/桶（当日结算价）。[上海国际能源交易中心期货日行情](https://www.ine.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：20 %。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：19 %。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：20元/手。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：20元/手。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：0元/手。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：116820 元/手。
  - 算式：`584.1×1000×20.0%=584100.0×0.2=116820.00`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：20 元/手。
  - 算式：`20.0+0.0=20.0`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.2 tick。
  - 算式：`(20.0+0.0)÷100.0=0.2`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[IS](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：sc2612 20%；sc2701 20%；sc2702 16%；sc2703 16%；sc2704 16%；sc2705 16%；sc2706 16%；sc2707 16%；sc2708 16%；sc2709 16%；sc2710 16%；sc2711 16%；sc2712 16%；sc2803 16%；sc2806 16%；sc2809 16%；sc2812 16%；sc2903 16%；sc2906 16%；sc2909 16%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 假期临时提高标准不能沿用至今；本表使用2026-11-11官方结算实际比例。历史公告没有查齐的常态起始日/有效区间不自行补写。

### ao 氧化铝（上期所）
- **合约乘数**：20 吨/手。[上海期货交易所氧化铝期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829969.html)；2026-01-01（页面标示发布日）
- **最小变动价位**：1 元/吨。[上海期货交易所氧化铝期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829969.html)；2026-01-01（页面标示发布日）
- **每手每tick元**：20 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829969.html>；2026-11-11
  - 算式：`20×1=20`。
- **主力合约**：ao2701 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：207444 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：2643 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：11 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：10 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：1（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：1（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：1（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：5814.6 元/手。
  - 算式：`2643×20×11.0%=52860×0.11=5814.6`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：10.572 元/手。
  - 算式：`2643×20×1.0/10000 + 2643×20×1.0/10000 = 5.286+5.286=10.572`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.5286 tick。
  - 算式：`(5.286+5.286)÷20.0=0.5286`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：ao2611 20%；ao2612 11%；ao2701 11%；ao2702 11%；ao2703 9%；ao2704 9%；ao2705 9%；ao2706 9%；ao2707 9%；ao2708 9%；ao2709 9%；ao2710 9%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 国庆后并非全部降回节前：SM公告第四项明确保留特定月份提高后的保证金，当前主力在保留区间。日度实际比例优先；不能将远月较低比例套给当前主力。
- **节后保留调整依据**：[SM](https://www.shfe.com.cn/publicnotice/notice/202609/t20260921_833503.html)，发布2026-09-21，2026-10-08交易后首个未单边市交易日结算起；AO2610—AO2702投机11%、NI2610—NI2703投机12%、SN2610—SN2703投机14%。进入交割月的更高保证金仍以本日日度参数为准。

### br 丁二烯橡胶（上期所）
- **合约乘数**：5 吨/手。[上海期货交易所丁二烯橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829967.html)；2026-01-01（页面标示发布日）
- **最小变动价位**：5 元/吨。[上海期货交易所丁二烯橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829967.html)；2026-01-01（页面标示发布日）
- **每手每tick元**：25 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829967.html>；2026-11-11
  - 算式：`5×5=25`。
- **主力合约**：br2701 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：58010 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：15185 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：12 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：11 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：0.2（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：0.2（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：0.2（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：9111 元/手。
  - 算式：`15185×5×12.0%=75925×0.12=9111.0`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：3.037 元/手。
  - 算式：`15185×5×0.2/10000 + 15185×5×0.2/10000 = 1.5185+1.5185=3.0370`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.12148 tick。
  - 算式：`(1.5185+1.5185)÷25.0=0.12148`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：br2611 20%；br2612 12%；br2701 12%；br2702 12%；br2703 12%；br2704 12%；br2705 12%；br2706 12%；br2707 12%；br2708 12%；br2709 12%；br2710 12%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 假期临时提高标准不能沿用至今；本表使用2026-11-11官方结算实际比例。历史公告没有查齐的常态起始日/有效区间不自行补写。

### ni 镍（上期所）
- **合约乘数**：1 吨/手。[上海期货交易所镍期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202603/t20260327_830916.html)；2026-03-20（页面标示发布日）
- **最小变动价位**：10 元/吨。[上海期货交易所镍期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202603/t20260327_830916.html)；2026-03-20（页面标示发布日）
- **每手每tick元**：10 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202603/t20260327_830916.html>；2026-11-11
  - 算式：`1×10=10`。
- **主力合约**：ni2701 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：122697 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：121970 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：12 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：11 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：14636.4 元/手。
  - 算式：`121970×1×12.0%=121970×0.12=14636.4`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：6 元/手。
  - 算式：`3.0+3.0=6.0`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.6 tick。
  - 算式：`(3.0+3.0)÷10.0=0.6`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：ni2611 20%；ni2612 12%；ni2701 12%；ni2702 12%；ni2703 12%；ni2704 10%；ni2705 10%；ni2706 10%；ni2707 10%；ni2708 10%；ni2709 10%；ni2710 10%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 国庆后并非全部降回节前：SM公告第四项明确保留特定月份提高后的保证金，当前主力在保留区间。日度实际比例优先；不能将远月较低比例套给当前主力。
- **节后保留调整依据**：[SM](https://www.shfe.com.cn/publicnotice/notice/202609/t20260921_833503.html)，发布2026-09-21，2026-10-08交易后首个未单边市交易日结算起；AO2610—AO2702投机11%、NI2610—NI2703投机12%、SN2610—SN2703投机14%。进入交割月的更高保证金仍以本日日度参数为准。

### ru 橡胶（上期所）
- **合约乘数**：10 吨/手。[上海期货交易所天然橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829973.html)；2026-01-01（页面标示发布日）
- **最小变动价位**：5 元/吨。[上海期货交易所天然橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829973.html)；2026-01-01（页面标示发布日）
- **每手每tick元**：50 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829973.html>；2026-11-11
  - 算式：`10×5=50`。
- **主力合约**：ru2701 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：133145 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：19195 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：9 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：8 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：0元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：17275.5 元/手。
  - 算式：`19195×10×9.0%=191950×0.09=17275.5`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：3 元/手。
  - 算式：`3.0+0.0=3.0`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.06 tick。
  - 算式：`(3.0+0.0)÷50.0=0.06`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：ru2611 20%；ru2701 9%；ru2703 9%；ru2704 9%；ru2705 9%；ru2706 9%；ru2707 9%；ru2708 9%；ru2709 9%；ru2710 9%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 假期临时提高标准不能沿用至今；本表使用2026-11-11官方结算实际比例。历史公告没有查齐的常态起始日/有效区间不自行补写。

### sn 锡（上期所）
- **合约乘数**：1 吨/手。[上海期货交易所锡期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829959.html)；2026-01-01（页面标示发布日）
- **最小变动价位**：10 元/吨。[上海期货交易所锡期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829959.html)；2026-01-01（页面标示发布日）
- **每手每tick元**：10 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829959.html>；2026-11-11
  - 算式：`1×10=10`。
- **主力合约**：sn2612 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：41208 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：349060 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：14 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：13 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：3元/手。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：48868.4 元/手。
  - 算式：`349060×1×14.0%=349060×0.14=48868.4`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：6 元/手。
  - 算式：`3.0+3.0=6.0`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.6 tick。
  - 算式：`(3.0+3.0)÷10.0=0.6`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：sn2611 20%；sn2612 14%；sn2701 14%；sn2702 14%；sn2703 14%；sn2704 13%；sn2705 13%；sn2706 13%；sn2707 13%；sn2708 13%；sn2709 13%；sn2710 13%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 国庆后并非全部降回节前：SM公告第四项明确保留特定月份提高后的保证金，当前主力在保留区间。日度实际比例优先；不能将远月较低比例套给当前主力。
- **节后保留调整依据**：[SM](https://www.shfe.com.cn/publicnotice/notice/202609/t20260921_833503.html)，发布2026-09-21，2026-10-08交易后首个未单边市交易日结算起；AO2610—AO2702投机11%、NI2610—NI2703投机12%、SN2610—SN2703投机14%。进入交割月的更高保证金仍以本日日度参数为准。

### sp 纸浆（上期所）
- **合约乘数**：10 吨/手。[上海期货交易所漂白硫酸盐针叶木浆期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829972.html)；2026-01-01（页面标示发布日）
- **最小变动价位**：2 元/吨。[上海期货交易所漂白硫酸盐针叶木浆期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829972.html)；2026-01-01（页面标示发布日）
- **每手每tick元**：20 元/手/tick。计算；输入链接：<https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829972.html>；2026-11-11
  - 算式：`10×2=20`。
- **主力合约**：sp2701 合约。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **主力日终持仓**：311965 手。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **官方价格**：4692 元/吨（当日结算价）。[上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **投机保证金**：7 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **套保保证金**：6 %。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费开仓**：0.2（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平昨**：0.2（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **手续费平今**：0（成交额万分之）。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力/非主力手续费**：本日官方逐合约参数未区分主力/非主力；全部现有合约的交易费与平今折扣率相同。[上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **主力判据**：按官方日行情中同品种各合约日终持仓量最大者判定；不是按成交量，也不采用行情软件的连续主力。
- **一手保证金**：3284.4 元/手。
  - 算式：`4692×10×7.0%=46920×0.07=3284.4`；上述官方价格/乘数/比例/费率为输入。
- **开仓+平今总手续费**：0.9384 元/手。
  - 算式：`4692×10×0.2/10000 + 4692×10×0.0/10000 = 0.9384+0.0=0.9384`；上述官方价格/乘数/比例/费率为输入。
- **总手续费折合tick**：0.04692 tick。
  - 算式：`(0.9384+0.0)÷20.0=0.04692`；上述官方价格/乘数/比例/费率为输入。
- **正常日盘通常买一卖一价差**：未查到。
- **逐合约投机保证金**（[SS](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)，2026-11-11数据交易日）：sp2611 20%；sp2612 10%；sp2701 7%；sp2702 7%；sp2703 7%；sp2704 7%；sp2705 7%；sp2706 7%；sp2707 7%；sp2708 7%；sp2709 7%；sp2710 7%。
- 上期所/能源中心原表：SPEC_LONGMARGINRATIO与SPEC_SHORTMARGINRATIO均已核对一致；LONGMARGINRATIO/SHORTMARGINRATIO为套保口径。HTRADEFEERATIO/HTRADEFEEUNIT是套保优惠手续费，不能误当平今。DISCOUNTRATE是平今折扣率；0=免收，1=正常收取。
- 假期临时提高标准不能沿用至今；本表使用2026-11-11官方结算实际比例。历史公告没有查齐的常态起始日/有效区间不自行补写。

## 期货公司加收：能证明什么，不能证明什么
- **“通常加多少”和“个人一般能谈到多少”：未查到可靠的全行业公开统计。**不填加1分、加1元、普遍加几个百分点之类无出处的结论。
- 客户成交手续费=交易所手续费+期货公司佣金；公司网站公布的上限不等于某个客户最终费率，应以公司公示、约定及账户结算单核验。
- **公开费率例子（不是市场平均）**：[BROKERF](https://www.eastmoneyfutures.com/pages/service/sxf.html)，页面数据更新2026-11-11，东方财富期货“不高于以下标准”：IM开/平昨万分之0.69、平今万分之6.9；镍9元/手；菜油6元/手。对比IM交易所万分之0.23/2.3，表格数值是总费3倍，即额外加收2倍交易所费。页面说明另写“加收3倍”，措辞与表格存在口径歧义，本报告保留表格，不将其推成行业标准。
- **公开保证金例子（不是可协商底线）**：[BROKERM](https://www.cjfco.com.cn/main/a/20261102/83467.shtml)，2026-11-02发布且当日结算起生效，长江期货IM投机15%；交易所最新已刊参数为12%（[CP](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)，2026-10-19）。算术差为15%−12%=3个百分点；这只能说明这一个公开例子，不能称行业通常加3个百分点。
- **保证金制度**：[LAW](https://www.csrc.gov.cn/ningxia/c105511/c1307596/content.shtml)（2015-03-12刊载，2012修订文本）第二十九条载明客户保证金不得低于监管/交易所标准；本报告不把该旧版全文当2026现行法汇编，只引用此制度结构。
- **法规时点提示**：另读到证监会2026修订《期货公司监督管理办法》，末条明确2027-01-01才施行，故本报告没有把其手续费条款当成2026-11-11现行规定；也不使用2026-04对征求意见稿的媒体解读作现行法依据。

## 来源列表（最终品种数据只引用交易所官网）
- **CZP** [郑州商品交易所期货结算参数表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataClearParams.txt)；2026-11-11（数据交易日）
- **CZQ** [郑州商品交易所期货每日行情表(2026-11-11)](https://www.czce.com.cn/cn/DFSStaticFiles/Future/2026/20261111/FutureDataDaily.txt)；2026-11-11（数据交易日）
- **SQ** [上海期货交易所期货日行情](https://www.shfe.com.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **SS** [上海期货交易所结算参数 Settlement20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **ST** [上海期货交易所每日交易参数 ContractDailyTradeArgument20261111.dat](https://www.shfe.com.cn/data/busiparamdata/future/ContractDailyTradeArgument20261111.dat)；2026-11-11（数据交易日）
- **SPAGE** [上期所业务参数汇总查询（Settlement字段列名定义）](https://www.shfe.com.cn/reports/businessdata/prmsummary/)；日期未载（页面未载发布日期）。页面源码将DISCOUNTRATE标为平今折扣率(%)；HTRADEFEERATIO为套保交易手续费率，不是平今费率。
- **IQ** [上海国际能源交易中心期货日行情](https://www.ine.cn/data/tradedata/future/dailydata/kx20261111.dat)；2026-11-11（数据交易日）
- **IS** [上海国际能源交易中心结算参数 Settlement20261111.dat](https://www.ine.cn/data/busiparamdata/future/Settlement20261111.dat)；2026-11-11（数据交易日）
- **CP** [中金所期货合约结算业务参数表（20261019）](http://www.cffex.com.cn/sj/jscs/202610/19/20261019_1.csv)；2026-10-19（数据交易日）。本次读取官方结算参数索引，最上方条目为20261019。CSV中文出现乱码，合约代号与数值可读；与中文手续费及保证金公告交叉核对。
- **CQ** [中金所2026-11-11日行情CSV](http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv)；2026-11-11（数据交易日）。WebFetch成功，中文表头编码乱码；数字完整。IM2612持仓量290211，结算价6628.4。
- **CR** [中国金融期货交易所中证1000股指期货合约交易细则](http://www.cffex.com.cn/cn/ssxz/20220718/43093.html)；2022-07-18（发布）；生效：2022-07-22
- **CF** [关于调整股指期货手续费标准的通知](http://www.cffex.com.cn/cn/jystz/20230317/31868.html)；2023-03-17（发布）；生效：2023-03-20
- **CM** [关于2023年劳动节期间有关工作安排的通知](http://www.cffex.com.cn/cn/jystz/20230425/32255.html)；2023-04-25（发布）；生效：2023-05-04交易后首个相关主力未出现单边市的交易日结算时
- **SAR** [郑州商品交易所纯碱期货合约（附件1）](https://www.czce.com.cn/cn/rootfiles/2019/12/02/1572879259813464-1572879259856278.pdf)；2019-11-21（审议通过（原文未列发布/生效日））。PDF原文确认20吨/手、1元/吨；此日期不是从URL推断的发布日期。未取得新版合约原文。
- **SHR** [郑州商品交易所烧碱期货合约（附件1）](https://www.czce.com.cn/cn/uploadfile/2023/09/08/20230908182945148.docx)；2023-09-15（生效）
- **Rao** [上海期货交易所氧化铝期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829969.html)；2026-01-01（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **Rbr** [上海期货交易所丁二烯橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829967.html)；2026-01-01（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **Rni** [上海期货交易所镍期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202603/t20260327_830916.html)；2026-03-20（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **Rru** [上海期货交易所天然橡胶期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829973.html)；2026-01-01（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **Rsn** [上海期货交易所锡期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829959.html)；2026-01-01（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **Rsp** [上海期货交易所漂白硫酸盐针叶木浆期货业务细则](https://www.shfe.com.cn/regulation/exchangerules/productrules/202512/t20251231_829972.html)；2026-01-01（页面标示发布日）。日期按网页正文，不按URL目录日期。第三、五条规定交易单位和最小变动价位。
- **IR** [上海国际能源交易中心原油期货标准合约](https://www.shfe.com.cn/regulation/ineregulation/businessmethods/others/201706/t20170616_792421.html)；2017-06-16（页面标示发布日）
- **GR** [广州期货交易所碳酸锂期货、期权业务细则](http://www.gfex.com.cn/gfex/pzxz/202307/1691b8534c2a489ebc84dba2215ca3de.shtml)；2026-05-28（发布）。修改部分适用于LC2610及以后合约。
- **GF** [关于调整碳酸锂期货相关合约交易指令每次最小开仓下单数量、交易手续费标准及交易限额的通知](http://www.gfex.com.cn/gfex/tzts/202609/6a88d647eaae4c09afad1bc1043ab398.shtml)；2026-09-18（发布）；生效：2026-09-22交易时起
- **GM** [关于2026年国庆节假期调整相关期货合约涨跌停板幅度和交易保证金标准的通知](http://www.gfex.com.cn/gfex/tzts/202609/2d78882977d04b86a7837fb07c16f9cf.shtml)；2026-09-21（发布）；生效：2026-10-08恢复交易后相关主力首个未出现单边市的交易日结算起恢复
- **SM** [关于2026年中秋节、国庆节期间有关工作安排的通知](https://www.shfe.com.cn/publicnotice/notice/202609/t20260921_833503.html)；2026-09-21（发布）；生效：2026-10-08交易后首个未出现单边市交易日结算时起；特定合约保留提高后的标准
- **FAO** [关于调整氧化铝期货交易手续费的通知](https://www.shfe.com.cn/publicnotice/notice/202504/t20250401_824937.html)；2025-04-01（发布）；生效：2025-04-08交易（2025-04-07晚夜盘）
- **FBR** [关于调整丁二烯橡胶期货、石油沥青期货交易手续费的通知](https://www.shfe.com.cn/publicnotice/notice/202404/t20240423_801626.html)；2024-04-23（发布）；生效：2024-04-26交易（2024-04-25晚夜盘）
- **FSP** [关于调整纸浆、胶版印刷纸期货交易手续费的通知](https://www.shfe.com.cn/publicnotice/notice/202607/t20260708_832508.html)；2026-07-08（发布）；生效：2026-07-10交易（2026-07-09晚夜盘）
- **FSC** [能源中心关于调整原油、低硫燃料油期货品种相关合约交易手续费的通知（上期所官网原文）](https://www.shfe.com.cn/publicnotice/notice/202606/t20260623_832255.html)；2026-06-23（发布）；生效：2026-06-25交易（2026-06-24晚夜盘）
- **BROKERF** [东方财富期货公司期货手续费标准（不高于以下标准）](https://www.eastmoneyfutures.com/pages/service/sxf.html)；2026-11-11（页面数据更新日）
- **BROKERM** [长江期货2026年11月2日结算时起公司各品种保证金收取标准](https://www.cjfco.com.cn/main/a/20261102/83467.shtml)；2026-11-02（发布/当日结算起生效）
- **LAW** [宁夏证监局刊载《期货交易管理条例》第二十九条](https://www.csrc.gov.cn/ningxia/c105511/c1307596/content.shtml)；2015-03-12（页面发布日期）。页面为2012年修订版本；仅引用保证金不低于监管/交易所标准这一制度条文，不将整份旧版视为2026现行法规汇编。

## 失败记录与浏览器补查清单
- <https://www.czce.com.cn/cn/jysj/jscs/H770303index_1.htm>
  - 结果：curl412；WebFetch504。已取得日度TXT仅写比例值1.00，未定义万分比单位；对应2026-06-02（郑商函〔2026〕476号）原文直链未定位成功。
  - 影响/待补：SA/SH手续费比例单位待核：日表原始值已保留，但标准化费率及费额不填猜测值。
- <http://www.dce.com.cn/dce/content/2026/ywggytz/19624259.html>
  - 结果：WebFetch 412 Precondition Failed；curl HTTP500空响应；HTTPS SSLEOFError。
  - 影响/待补：生猪手续费公告；DCE三个品种全字段需浏览器补查。
- <http://www.dce.com.cn/dce/content/2024/ywggytz/8626776.html>
  - 结果：WebFetch 412。
  - 影响/待补：焦煤业务细则。
- <http://www.dce.com.cn/dce/content/2020/wm/6263045.html>
  - 结果：WebFetch 412。
  - 影响/待补：生猪合约规格。
- <http://www.gfex.com.cn/gfex/rjycs/ywcs.shtml>
  - 结果：WebFetch超时；curl HTTP500空响应，HTTPS证书主机名不匹配（未绕过证书验证）。
  - 影响/待补：LC逐合约实际保证金、最新全月份手续费。
- <http://www.gfex.com.cn/gfex/lshq/lshqxz_new.shtml>
  - 结果：curl HTTP500空响应；未取得官方日行情与持仓原始数据。
  - 影响/待补：LC主力与价格，故金额计算未查到。
- <https://www.czce.com.cn/cn/content_file/flfg/zcjywgz/pzxz/2026/5/1a175d1dd8a54c38bf53e11914803465.pdf>
  - 结果：curl404；WebFetch504/超时；非www主机SSL EOF。
  - 影响/待补：OI当前合约乘数与tick，保证金金额和折合tick。
- <https://www.czce.com.cn/cn/uploadfile/2024/02/07/20240207112556986.pdf>
  - 结果：curl404。
  - 影响/待补：SA新版业务细则；本表规格引用可访问2019官方合约并披露日期限制。
- <https://www.ine.cn/reports/businessdata/prmsummary/>
  - 结果：curl返回200但内容是WEB应用防火墙人机识别页；WebFetch入口无数据。已成功取得公开静态Settlement与kx文件，不影响SC数据。
  - 影响/待补：如需浏览器呈现能源中心参数表，可补查。
- <http://www.cffex.com.cn/sj/jscs/202611/11/20261111_1.csv>
  - 结果：WebFetch实际为找不到网页；结算参数并非每天发布。本次索引最新条目为20261019，已取得该CSV。
  - 影响/待补：不应把不存在的20261111结算参数当有效来源。
- <http://www.cffex.com.cn/sj/hqsj/rtj/202611/11/20261111_1.csv>
  - 结果：WebFetch可读数字但中文GBK表头乱码；curl HTTP500，HTTPS SSL EOF。
  - 影响/待补：建议浏览器补核编码，IM数字已与中文规则公告交叉核验。

## 留档与审计
- 原始成功下载文件、官网JS字段定义、合约PDF/DOCX提取文本保存在 `/workspace/futures-sources/`。
- 有些网页是动态表格空入口，实际使用官方公开静态JSON/TXT/CSV；已读取并逐条解析，不是仅看搜索摘要。未从第三方计算器抄价格、保证金或费率。
- 本报告未获得价差通常统计；未将搜索摘要中看似精确却无原始统计方法的数字当作数据。
- 不完整项明确“未查到”，不会用常识或训练记忆补数。