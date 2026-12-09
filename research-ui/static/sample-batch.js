/* 已存样本列表的两个工具（ZPJ 2026-11-09）：
 * 1. 始终按最后保存日期分组（本机日期，按 updated_at，缺失时用 created_at）；组内最近保存的在最上面；
 * 2. 每行左侧常驻勾选框：点勾选框选样本，点行的其他位置照旧打开样本行情；
 *    工具栏提供「全选 / 清空 / 复制路径 / 复制路径+编号」；全选当前筛选结果（ZPJ 2026-11-19）。
 *    复制样本 JSON 的绝对路径，或只复制「策略编号/样本编号」、逗号分隔（ZPJ 2026-11-11：不带指令句）。
 * app.js 的 renderSamples 调用 SampleBatch.render(shown, rowHtml, ctx)；sampleList 点击先交给 handleClick。
 * 行情图下方点某个已存样本的标签后，「已存样本」列表只显示这个样本（行情演变带上同一段行情的其他周期），
 *   上方写「只看图上点的 …」，点「看全部」恢复（ZPJ 2026-11-12）。
 * 换研究就清空勾选（ZPJ 2026-11-12：原来跨研究保留，看不见的勾选会混进复制结果），复制的只是当前研究的样本。
 * 行情演变（ZPJ 2026-11-10）：同一段行情在几个周期上各存的样本（同一事件编号，见 evolution-event.js）
 * 合成一行显示（最近保存的那个），下面列出各周期「60m · 15m · 5m」，点哪个周期就打开哪个样本；勾这一行 = 勾整个事件。
 * 标签（ZPJ 2026-11-12）：存在 research_meta.groups；每行下面显示标签，点标签 = 只看带它的样本；
 * 标签筛选支持包含与排除，条件同时满足。AI:* 匹配所有 AI: 标签（含 AI:未研究）。
 * 右键已存样本可添加或取消标签，自动保存该样本的新修订。
 * 标签按首字符分行：数字开头 = 均线条数（2-MAs）、MA 开头 = 均线配对（MA5-10）、其余 = 自定义；
 * 工具栏下方「按标签筛选」列出本研究所有标签和个数，可多选（同时带这些标签的样本）；当前样本的标签框见 sample-tags.js；
 * 「按S线笔建议」= 按S线笔画在哪几条均线上加「2-MAs」「MA5-10」（MA3 不算），只在点按钮时做。每改一个样本追加一个新版本。
 * K线研究（好K / 危险K，research_object = candles）用另一套标签（ZPJ 2026-11-14）：K1 / K2 / K3 / K>3 = K线框里有几根K，
 *   加 顶分型 / 底分型 / 顺势K；自定义标签也各存各的，均线研究的标签不出现在K线研究里，反过来也一样。
 *   「按K线根数建议」按冻结行情数框里的K线根数（接口 /samples/<id>/candle-bars），换掉旧的 K 根数标签，只在点按钮时做。 */
(function (root) {
  'use strict';

  // groupByDate stays a state flag (tests switch it), but the page has no toggle for it.
  const state = { groupByDate: true, selected: new Map(), ctx: null, copyFallback: '', tagFilter: new Set(), tagExclude: new Set(), tagFilterMode: 'include', tagBusy: false, labelFocus: null, exporting: false };

  // ---- 标签（ZPJ 2026-11-12）：存在样本的 research_meta.groups（原「分组」字段，可多个）。----
  // 预置标签之外可以自己加；「按S线笔建议」/「按K线根数建议」只在点按钮时给勾选的样本加，MA3 不算（ZPJ）。
  // Two separate tag sets (ZPJ 2026-11-14): MA studies (and 行情演变) vs K studies (research_object "candles":
  // 好K / 危险K). Each has its own presets and its own remembered custom tags; one never shows in the other.
  const PRESETS = {
    ma: ['2-MAs', '3-MAs', 'MA5-10', 'MA10-20', 'MA5-20', 'MA20-35'],
    candles: ['K1', 'K2', 'K3', 'K>3', '顶分型', '底分型', '顺势K'],
  };
  const PRESET_TAGS = PRESETS.ma;
  const K_SHAPE_TAGS = ['顶分型', '底分型', '顺势K'];
  const tagFamily = strategy => strategy?.research_object === 'candles' ? 'candles' : 'ma';
  const curFamily = () => tagFamily(state.ctx?.strategy || root.ResearchUI?.evolutionEventState?.()?.strategy);
  /* __AI_SAMPLE_TAGS_START__ */
  const AI_SAMPLE_TAGS = {"STR-V2-0010/S-0013":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0014":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0015":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0016":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0017":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0018":["AI:已入库","AI:好K"],"STR-V2-0010/S-0019":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0020":["AI:已入库","AI:好K"],"STR-V2-0010/S-0021":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0022":["AI:已入库","AI:好K"],"STR-V2-0010/S-0023":["AI:已入库","AI:好K"],"STR-V2-0010/S-0024":["AI:已入库","AI:好K"],"STR-V2-0010/S-0025":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0026":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0027":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0028":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0029":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0030":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0031":["AI:已入库","AI:好K"],"STR-V2-0010/S-0032":["AI:已入库","AI:好K"],"STR-V2-0010/S-0033":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0034":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0035":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0036":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0037":["AI:已入库","AI:好K"],"STR-V2-0010/S-0038":["AI:已入库","AI:好K"],"STR-V2-0010/S-0039":["AI:已入库","AI:好K"],"STR-V2-0010/S-0040":["AI:已入库","AI:好K"],"STR-V2-0010/S-0041":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0042":["AI:已入库","AI:好K"],"STR-V2-0010/S-0043":["AI:已入库","AI:好K"],"STR-V2-0010/S-0044":["AI:已入库","AI:好K"],"STR-V2-0010/S-0045":["AI:已入库","AI:好K"],"STR-V2-0010/S-0046":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0047":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0048":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0049":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0050":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0053":["AI:已入库","AI:好K"],"STR-V2-0010/S-0054":["AI:已入库","AI:好K"],"STR-V2-0010/S-0055":["AI:已入库","AI:好K"],"STR-V2-0010/S-0056":["AI:已入库","AI:好K"],"STR-V2-0010/S-0057":["AI:已入库","AI:好K"],"STR-V2-0010/S-0058":["AI:已入库","AI:好K"],"STR-V2-0010/S-0059":["AI:已入库","AI:好K"],"STR-V2-0010/S-0060":["AI:已入库","AI:好K"],"STR-V2-0010/S-0061":["AI:已入库","AI:好K"],"STR-V2-0010/S-0062":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0063":["AI:已入库","AI:好K"],"STR-V2-0010/S-0064":["AI:已入库","AI:好K"],"STR-V2-0010/S-0065":["AI:已入库","AI:好K"],"STR-V2-0010/S-0066":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0067":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0068":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0069":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0070":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0071":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0072":["AI:已入库","AI:好K"],"STR-V2-0010/S-0073":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0074":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0075":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:反例"],"STR-V2-0010/S-0076":["AI:已入库","AI:好K"],"STR-V2-0010/S-0077":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0078":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0079":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0080":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0081":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0082":["AI:已入库","AI:好K"],"STR-V2-0010/S-0084":["AI:已入库","AI:好K"],"STR-V2-0010/S-0085":["AI:已入库","AI:好K"],"STR-V2-0010/S-0086":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0087":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0088":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0089":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0090":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0091":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0092":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0093":["AI:已入库","AI:好K"],"STR-V2-0010/S-0094":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0095":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0096":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0097":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0098":["AI:已入库","AI:好K"],"STR-V2-0010/S-0099":["AI:已入库","AI:好K"],"STR-V2-0010/S-0100":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0101":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0102":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0103":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0104":["AI:已入库","AI:好K"],"STR-V2-0010/S-0105":["AI:已入库","AI:好K"],"STR-V2-0010/S-0106":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0108":["AI:已入库","AI:好K"],"STR-V2-0010/S-0112":["AI:已入库","AI:好K"],"STR-V2-0010/S-0113":["AI:已入库","AI:好K"],"STR-V2-0010/S-0114":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0116":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0117":["AI:已入库","AI:好K"],"STR-V2-0010/S-0118":["AI:已入库","AI:好K"],"STR-V2-0010/S-0119":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0120":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0121":["AI:已入库","AI:好K"],"STR-V2-0010/S-0122":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0123":["AI:已入库","AI:好K"],"STR-V2-0010/S-0124":["AI:已入库","AI:好K"],"STR-V2-0010/S-0125":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0126":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0127":["AI:已精剖","AI:好K"],"STR-V2-0010/S-0128":["AI:已入库","AI:好K"],"STR-V2-0010/S-0129":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0130":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0131":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0132":["AI:已入库","AI:好K"],"STR-V2-0010/S-0133":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0134":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0135":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0136":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0137":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0138":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0139":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0140":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0341":["AI:已精剖","AI:轨道-MA","AI:好K","AI:反例"],"STR-V2-0010/S-0343":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0344":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0345":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0346":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0349":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0351":["AI:已入库","AI:好K"],"STR-V2-0010/S-0352":["AI:已入库","AI:好K"],"STR-V2-0010/S-0353":["AI:已精剖","AI:轨道-MA","AI:好K"],"STR-V2-0010/S-0354":["AI:已入库","AI:好K"],"STR-V2-0010/S-0382":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0390":["AI:已精剖","AI:好K"],"STR-V2-0010/S-0396":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0397":["AI:已入库","AI:好K"],"STR-V2-0010/S-0407":["AI:已精剖","AI:好K"],"STR-V2-0010/S-0445":["AI:已精剖","AI:好K"],"STR-V2-0010/S-0457":["AI:已精剖","AI:好K"],"STR-V2-0010/S-0507":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0010/S-0508":["AI:已精剖","AI:好K"],"STR-V2-0012/S-0005":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0007":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0008":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0009":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0010":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0011":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0012":["AI:已精剖","AI:S-Trend","AI:彩虹-Fans"],"STR-V2-0012/S-0014":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0015":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0016":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0017":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0018":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0019":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0020":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0021":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0022":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0023":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0024":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0025":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0026":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:反例"],"STR-V2-0012/S-0027":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0030":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0031":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0032":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0033":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0038":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0039":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0040":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0041":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0042":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0043":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0044":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0046":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0047":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0048":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0049":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0050":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0051":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0052":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0053":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0054":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0055":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0056":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0057":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0058":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0059":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0060":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0061":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0062":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0063":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0064":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0065":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0066":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0067":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0068":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0069":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0070":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0071":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0072":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0073":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0074":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0075":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0076":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0077":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0078":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0079":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0080":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0081":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0082":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0083":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0084":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0085":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0086":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0087":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0088":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0089":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0090":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0091":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0092":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0093":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0094":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0095":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0096":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0097":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0098":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0099":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0100":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0101":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0102":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0103":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0104":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0105":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0106":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0107":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0108":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0109":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0110":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0111":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0112":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0113":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0114":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0115":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0116":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0117":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0118":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0119":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0120":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0121":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0122":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0123":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0124":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0125":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0126":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0127":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0128":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0129":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0130":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0131":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0132":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0133":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0134":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:反例"],"STR-V2-0012/S-0135":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0136":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0137":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0138":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0139":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0140":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0141":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0142":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0143":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0144":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0145":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0146":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0147":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0148":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0149":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0150":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0151":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0152":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0153":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0154":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0155":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0156":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0157":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0158":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0159":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0160":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0161":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0162":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0163":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0164":["AI:已入库","AI:S-Trend","AI:反例"],"STR-V2-0012/S-0165":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0166":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0167":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0168":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0169":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0170":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0171":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0172":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0173":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0174":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0175":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0176":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0177":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0178":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0179":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0180":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0181":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0182":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0012/S-0183":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0184":["AI:已精剖","AI:S-Trend","AI:好K"],"STR-V2-0012/S-0185":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0186":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0012/S-0187":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0188":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0189":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0190":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0191":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0192":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0193":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0194":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0195":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0196":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0197":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0198":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0199":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0200":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0201":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0202":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0203":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0204":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0205":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0206":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0207":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0208":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0209":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0210":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0211":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0212":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0213":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0214":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0215":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0216":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0228":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0233":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0234":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0235":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0012/S-0236":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0237":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0238":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0239":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0240":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0242":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0243":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0244":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0245":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0246":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0247":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0248":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0249":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0250":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0251":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0252":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0254":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0255":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0256":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0257":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0258":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0259":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0260":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0261":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0262":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0263":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0264":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0265":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0266":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0267":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0268":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0012/S-0269":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0270":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0271":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0272":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0273":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0274":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0275":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0276":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0277":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0278":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0279":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0280":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0281":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0282":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0283":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0284":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0285":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0286":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0287":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0288":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0289":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0290":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0291":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0294":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0295":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0296":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0297":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0299":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0300":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0301":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0302":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0303":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0304":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0305":["AI:已精剖","AI:S-Trend","AI:好K"],"STR-V2-0012/S-0306":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0307":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0308":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0309":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0310":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0311":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0312":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0313":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0314":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0315":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0316":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0317":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0318":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0319":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0320":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0321":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0322":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0323":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0324":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0325":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0326":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0328":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0329":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0330":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0331":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0332":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0333":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0334":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0335":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0336":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0337":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0338":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0339":["AI:已精剖","AI:S-Trend","AI:反例"],"STR-V2-0012/S-0348":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0350":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0363":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0366":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0370":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0372":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0373":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0374":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0375":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0376":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0378":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0380":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0383":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0384":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0388":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0391":["AI:已精剖","AI:S-Trend","AI:彩虹-Fans"],"STR-V2-0012/S-0393":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0394":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0395":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0398":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0399":["AI:已入库","AI:S-Trend"],"STR-V2-0012/S-0446":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0453":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0459":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0467":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0468":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0475":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0476":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:好K"],"STR-V2-0012/S-0477":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0478":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:好K"],"STR-V2-0012/S-0479":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:好K"],"STR-V2-0012/S-0491":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0492":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0494":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0497":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0498":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0499":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0500":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0509":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0510":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0519":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0520":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0521":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0522":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0523":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0526":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0527":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0528":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0532":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0557":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0558":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0559":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0560":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0566":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0569":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0571":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0573":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0576":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0581":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0584":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0585":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0587":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0597":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0599":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0600":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0601":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0602":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0603":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0604":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0606":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0607":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0609":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0613":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0619":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0620":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0622":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0623":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0624":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0625":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0012/S-0626":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0628":["AI:已精剖","AI:S-Trend","AI:轨道-MA"],"STR-V2-0012/S-0633":["AI:已精剖","AI:S-Trend"],"STR-V2-0012/S-0638":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0012/S-0639":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0013/S-0001":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0002":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0003":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0004":["AI:已入库","AI:危险K"],"STR-V2-0013/S-0006":["AI:已入库","AI:危险K"],"STR-V2-0013/S-0007":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0009":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0011":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0012":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0013":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0014":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0015":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0016":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0017":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0018":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0019":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0020":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0021":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0022":["AI:已入库","AI:危险K"],"STR-V2-0013/S-0024":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0025":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0026":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0027":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0028":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0029":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0030":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0031":["AI:已入库","AI:危险K"],"STR-V2-0013/S-0032":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0035":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0036":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0037":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0038":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0039":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0040":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0041":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0042":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0044":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0045":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0340":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0342":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0347":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0359":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0361":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0362":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0365":["AI:已入库","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0422":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0439":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0440":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0441":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0442":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0443":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0447":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0452":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0458":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0551":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0561":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0563":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0564":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0565":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0567":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0572":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0579":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0580":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0595":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0013/S-0617":["AI:已精剖","AI:危险K"],"STR-V2-0013/S-0618":["AI:已精剖","AI:危险K"],"STR-V2-0014/S-0005":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0026":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0027":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0029":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0448":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0450":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0455":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0463":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0490":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0501":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0502":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0503":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0504":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0505":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0512":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0524":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0530":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0531":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0556":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0562":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0568":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0634":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0635":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0637":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0640":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0642":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0643":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0644":["AI:已精剖","AI:均线离场"],"STR-V2-0014/S-0645":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0646":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0014/S-0647":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0015/S-0005":["AI:已精剖"],"STR-V2-0015/S-0006":["AI:已精剖"],"STR-V2-0015/S-0011":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:危险K","AI:均线离场"],"STR-V2-0015/S-0012":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:危险K","AI:均线离场"],"STR-V2-0015/S-0356":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:均线离场"],"STR-V2-0015/S-0357":["AI:已精剖","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:危险K","AI:均线离场"],"STR-V2-0015/S-0358":["AI:已精剖","AI:好K","AI:危险K","AI:均线离场"],"STR-V2-0015/S-0364":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0015/S-0369":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0015/S-0371":["AI:已入库","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:危险K"],"STR-V2-0015/S-0377":["AI:已精剖","AI:S-Trend"],"STR-V2-0015/S-0379":["AI:已精剖","AI:S-Trend"],"STR-V2-0015/S-0381":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0015/S-0387":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans"],"STR-V2-0015/S-0389":["AI:已精剖","AI:S-Trend","AI:好K"],"STR-V2-0015/S-0400":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:危险K"],"STR-V2-0015/S-0405":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:危险K"],"STR-V2-0015/S-0411":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K"],"STR-V2-0015/S-0444":["AI:已精剖","AI:好K","AI:危险K","AI:反例"],"STR-V2-0015/S-0449":["AI:已精剖","AI:反例"],"STR-V2-0015/S-0451":["AI:已精剖","AI:S-Trend","AI:危险K","AI:反例"],"STR-V2-0015/S-0454":["AI:已精剖","AI:反例"],"STR-V2-0015/S-0456":["AI:已精剖","AI:S-Trend","AI:好K","AI:危险K"],"STR-V2-0015/S-0460":["AI:已精剖"],"STR-V2-0015/S-0506":["AI:已精剖","AI:S-Trend","AI:轨道-MA","AI:彩虹-Fans","AI:好K","AI:均线离场"]};
  /* __AI_SAMPLE_TAGS_END__ */
  const isAiTag = t => /^AI:/i.test(String(t || ''));
  const userTagsOf = x => (Array.isArray(x?.research_meta?.groups) ? x.research_meta.groups : []).map(String).filter(Boolean);
  function resolveStrategyId(x, strategyId) {
    return String(strategyId || x?.strategy_id || state.ctx?.strategy?.id || root.ResearchUI?.evolutionEventState?.()?.strategy?.id || '');
  }
  function aiTagsOf(x, strategyId) {
    if (!x || !x.contract_id) return [];
    const sid = resolveStrategyId(x, strategyId);
    const id = String(x.id || '');
    if (!sid || !id) return [];
    const mapped = AI_SAMPLE_TAGS[sid + '/' + id];
    return Array.isArray(mapped) && mapped.length ? [...mapped] : ['AI:未研究'];
  }
  const tagsOf = (x, strategyId) => {
    const user = userTagsOf(x);
    const ai = aiTagsOf(x, strategyId);
    return ai.length ? [...new Set([...user, ...ai])] : user;
  };
  const CUSTOM_KEYS = { ma: 'researchUI.customSampleTags', candles: 'researchUI.customSampleTags.candles' };
  function customTags(family = curFamily()) { try { return JSON.parse(root.localStorage?.getItem(CUSTOM_KEYS[family] || CUSTOM_KEYS.ma) || '[]').filter(x => typeof x === 'string'); } catch (_) { return []; } }
  const HIDDEN_KEYS = { ma: 'researchUI.hiddenSampleTags', candles: 'researchUI.hiddenSampleTags.candles' };
  function hiddenTags(family = curFamily()) { try { return JSON.parse(root.localStorage?.getItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma) || '[]').filter(x => typeof x === 'string'); } catch (_) { return []; } }
  function rememberTag(tag, family = curFamily()) { try { const list = [...new Set([...customTags(family), tag])]; root.localStorage?.setItem(CUSTOM_KEYS[family] || CUSTOM_KEYS.ma, JSON.stringify(list)); root.localStorage?.setItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma, JSON.stringify(hiddenTags(family).filter(t => t !== tag))); } catch (_) {} }
  function deleteTag(tag, family = curFamily()) { try { if (!root.localStorage) return false; root.localStorage.setItem(HIDDEN_KEYS[family] || HIDDEN_KEYS.ma, JSON.stringify([...new Set([...hiddenTags(family), tag])])); state.tagFilter.delete(tag); return true; } catch (_) { return false; } }
  const visibleTags = (tags, family = curFamily()) => { const hidden = new Set(hiddenTags(family)); return tags.filter(t => !hidden.has(t)); };
  function allTags(samples, family = curFamily()) {
    return visibleTags([...new Set([...(PRESETS[family] || PRESETS.ma), ...customTags(family), ...((samples || state.ctx?.all || state.ctx?.shown || []).flatMap(userTagsOf))])], family);
  }
  // Rows. MA studies by first character (ZPJ 2026-11-12): digit = how many MAs (2-MAs), "MA" = the MA pair (MA5-10), else custom.
  // K studies: K1/K2/K3/K>3 = how many bars in the K box, then 顶分型/底分型/顺势K, then custom. AI:* tags go on their own row.
  const isKCount = t => /^K(\d+|>\d+)$/i.test(String(t));
  function tagKind(t, family = curFamily()) {
    const s = String(t);
    if (isAiTag(s)) return 'ai';
    if (family === 'candles') return isKCount(s) ? 'count' : K_SHAPE_TAGS.includes(s) ? 'shape' : 'other';
    return /^\d/.test(s) ? 'count' : /^ma/i.test(s) ? 'pair' : 'other';
  }
  const KIND_ORDER = ['count', 'pair', 'shape', 'other', 'ai'];
  // items: tag strings, or [tag, html] pairs; returns [[kind, values]] in row order, empty rows dropped.
  function tagRows(items, family = curFamily()) {
    const rows = new Map(KIND_ORDER.map(k => [k, []]));
    for (const it of items) { const [t, v] = Array.isArray(it) ? it : [it, it]; rows.get(tagKind(t, family)).push(v); }
    return [...rows.entries()].filter(([, v]) => v.length);
  }
  // Tags made by a suggestion (replaced when the suggestion changes); hand-picked ones are never touched.
  const isAutoKind = (t, family = curFamily()) => ['count', 'pair'].includes(tagKind(t, family));
  const kCountTag = n => !(n > 0) ? null : n <= 3 ? 'K' + n : 'K>3';
  // The K box a K study is about: 好K (entry) -> entry_candles, 危险K (exit) -> exit_candles; else whichever exists.
  function candleBoxKey(x, strategy) {
    const purpose = strategy?.purpose || x?.purpose;
    const first = purpose === 'exit' ? 'exit_candles' : 'entry_candles', second = first === 'exit_candles' ? 'entry_candles' : 'exit_candles';
    return x?.[first] ? first : x?.[second] ? second : null;
  }
  function countBarsInBox(box, bars) {
    const a = Number(box?.start_time), b = Number(box?.end_time);
    if (!Number.isFinite(a) || !Number.isFinite(b) || !Array.isArray(bars)) return 0;
    const lo = Math.min(a, b), hi = Math.max(a, b);
    return bars.filter(r => { const t = Number(r?.time); return Number.isFinite(t) && t >= lo && t <= hi; }).length;
  }
  // MA studies: S-line pens (S-Trend pullback_end_evidence, or the evolution entry pens) -> e.g. ["2-MAs", "MA5-10"]. MA3 is not counted.
  // K studies: bars in the K box -> ["K1"] .. ["K>3"]; counted on opts.bars (the chart), or opts.counts from /candle-bars.
  function suggestTags(x, opts = {}) {
    const strategy = opts.strategy || state.ctx?.strategy || root.ResearchUI?.evolutionEventState?.()?.strategy;
    if (tagFamily(strategy) === 'candles') {
      const key = candleBoxKey(x, strategy);
      if (!key) return [];
      const n = opts.counts ? Number(opts.counts[key]) : countBarsInBox(x[key], opts.bars);
      const tag = kCountTag(n);
      return tag ? visibleTags([tag], 'candles') : [];
    }
    const roles = ['pullback_end_evidence', 'evolution_entry_ma'];
    const periods = [...new Set((x?.ma_segments || []).filter(m => roles.includes(m.semantic_role)).map(m => Number(m.period)).filter(n => Number.isFinite(n) && n !== 3))].sort((a, b) => a - b);
    if (!periods.length) return [];
    return visibleTags([periods.length === 1 ? '1-MA' : periods.length + '-MAs', 'MA' + periods.join('-')], 'ma');
  }
  // Apply a suggestion to existing tags: K studies keep one K-count tag (a new count replaces the old one);
  // MA studies only add (as before).
  function mergeSuggestion(before, add, family = curFamily()) {
    if (family === 'candles' && add.some(isKCount)) return [...add, ...before.filter(t => !isKCount(t) && !add.includes(t))];
    return [...new Set([...before, ...add])];
  }
  const suggestLabel = (family = curFamily()) => family === 'candles' ? '按K线根数建议' : '按S线笔建议';
  function cleanTag(t) { return String(t || '').trim().replace(/[,，\s]+/g, '-').slice(0, 60); }

  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const keyOf = (sid, id) => String(sid) + '|' + String(id);

  // Sample timestamps are UTC ISO; group by the viewer's local calendar day.
  function localDay(iso) {
    const t = Date.parse(iso || '');
    if (!Number.isFinite(t)) return '';
    const d = new Date(t), p = n => String(n).padStart(2, '0');
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }

  // Newest day first; samples keep their list order inside a day. Undated samples go last.
  // Last-saved time: an edit moves a sample to the top of today's group (ZPJ 2026-11-09).
  const savedAt = x => x.updated_at || x.created_at;
  const savedMs = x => { const t = Date.parse(savedAt(x) || ''); return Number.isFinite(t) ? t : -Infinity; };

  // Newest day first; inside a day the most recently saved sample first. Undated samples go last.
  function groupByDay(samples) {
    const groups = new Map();
    for (const x of samples) {
      const day = localDay(savedAt(x));
      if (!groups.has(day)) groups.set(day, []);
      groups.get(day).push(x);
    }
    for (const items of groups.values()) items.sort((a, b) => savedMs(b) - savedMs(a));
    return [...groups.entries()].sort((a, b) => (a[0] === '' ? 1 : b[0] === '' ? -1 : b[0].localeCompare(a[0])));
  }

  function samplePath(strategy, sample) {
    const folder = String(strategy?.folder_path || '').replace(/\/+$/, '');
    return folder ? folder + '/系统记录/samples/' + sample.id + '.json' : '';
  }

  // Research type named in the AI instruction line, from the strategy's purpose + object
  // (ZPJ 2026-11-09): 入场均线 / 入场好K / 离场均线 / 离场危险K.
  function strategyType(strategy) {
    const purpose = strategy?.purpose || 'entry', object = strategy?.research_object;
    if (purpose === 'evolution') return '行情演变';
    if (purpose === 'entry') return object === 'candles' ? '入场好K' : '入场均线';
    if (purpose === 'exit') return object === 'candles' ? '离场危险K' : '离场均线';
    return String(strategy?.name || strategy?.id || '');
  }

  function entryFor(strategy, sample) {
    return {
      strategyId: String(strategy.id), strategyName: String(strategy.name || ''), strategyType: strategyType(strategy),
      sampleId: String(sample.id), revision: sample.revision ?? null, path: samplePath(strategy, sample),
    };
  }

  function sortedEntries() {
    return [...state.selected.values()].sort((a, b) => a.strategyId.localeCompare(b.strategyId) || a.sampleId.localeCompare(b.sampleId));
  }

  // mode 'paths': one absolute path per line.
  // mode 'ids' (ZPJ 2026-11-11): only the sample names, comma-separated, no instruction text,
  // e.g. "STR-V2-0015/S-0387,STR-V2-0015/S-0389" (no space after the slash, like everywhere else).
  function buildCopyText(entries, mode) {
    if (mode === 'paths') return entries.map(e => e.path).join('\n');
    return entries.map(e => e.strategyId + '/' + e.sampleId).join(',');
  }

  function strategyCount() { return new Set([...state.selected.values()].map(e => e.strategyId)).size; }

  function renderBar() {
    const bar = root.document?.getElementById('sampleBatchBar');
    if (!bar) return;
    const n = state.selected.size, k = strategyCount();
    // Quick tag filter on top (ZPJ 2026-11-12): every tag always shown with its count; click = only those samples,
    // click again = off; several picked = samples carrying all of them. Tags no sample has yet are greyed.
    const pool = state.ctx?.all || [];
    const counts = new Map(); for (const x of pool) for (const t of tagsOf(x)) counts.set(t, (counts.get(t) || 0) + 1);
    const AI_STATUS_ORDER = ['AI:已精剖', 'AI:已入库', 'AI:未研究'];
    const aiPoolTags = [...new Set([...counts.keys()].filter(isAiTag))].sort((a, b) => {
      const ia = AI_STATUS_ORDER.indexOf(a), ib = AI_STATUS_ORDER.indexOf(b);
      if (ia !== -1 || ib !== -1) return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
      return a.localeCompare(b);
    });
    const ftags = [...new Set([...allTags(pool), ...aiPoolTags, ...state.tagFilter, ...state.tagExclude, 'AI:*'])];
    const lf = state.labelFocus;
    let h = lf && lf.strategyId === String(state.ctx?.strategy?.id || '') ? '<div class="sample-label-focus">只看图上点的 <strong>' + esc(lf.strategyId + '/' + lf.sampleId) + '</strong><button type="button" class="sample-batch-btn" data-batch-act="unfocus-label" title="显示全部已存样本">看全部</button></div>' : '';
    const filtering = state.tagFilter.size + state.tagExclude.size;
    h += '<div class="sample-tag-filterbar">' +
      (filtering ? '<div class="sample-tag-filterhead"><button type="button" class="sample-batch-btn" data-batch-act="untag-filter">清除筛选（' + (state.ctx?.shown?.length || 0) + ' 个）</button></div>' : '') +
      '<div class="sample-tag-filtermode" role="group" aria-label="标签筛选方式">' +
      ['include', 'exclude'].map(mode => '<button type="button" class="sample-batch-btn' + (state.tagFilterMode === mode ? ' on' : '') +
        '" aria-pressed="' + (state.tagFilterMode === mode) + '" data-tag-filter-mode="' + mode + '">' +
        (mode === 'include' ? '包含标签' : '排除标签') + '</button>').join('') +
      '<span class="tool-help">多项同时满足，点击已选项取消</span></div>' +
      tagRows(ftags.map(t => {
        const c = pool.filter(x => tagMatches(tagsOf(x), t)).length;
        const included = state.tagFilter.has(t), excluded = state.tagExclude.has(t);
        const label = t === 'AI:*' ? 'AI:*（含未研究）' : t;
        return [t, '<button type="button" class="sample-tag' + (isAiTag(t) ? ' ai-tag' : '') +
          (excluded ? ' excluded' : included ? ' on' : c ? '' : ' empty') + '" data-tag-filter="' + esc(t) +
          '" aria-pressed="' + (included || excluded) + '" title="' +
          (excluded ? '正在排除，点击取消' : included ? '必须包含，点击取消' : state.tagFilterMode === 'exclude' ? '排除带此标签的样本' : '筛选带此标签的样本') +
          '">' + (excluded ? '不含 ' : included ? '包含 ' : '') + esc(label) + ' ' + c + '</button>'];
      })).map(([, v]) => '<div class="sample-tag-row">' + v.join('') + '</div>').join('') + '</div>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="select-all"' + (state.ctx?.strategy && state.ctx?.shown?.length ? '' : ' disabled') + ' title="选中当前筛选结果中的全部样本（含未滚动到的样本）">全选</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="clear"' + (n ? '' : ' disabled') + ' title="取消全部勾选' + (n ? '（已选 ' + n + (k > 1 ? '，' + k + ' 个策略' : '') + '）' : '') + '">清空</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-paths"' + (n ? '' : ' disabled') + ' title="每行一个样本 JSON 的绝对路径">复制路径</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="copy-ids"' + (n ? '' : ' disabled') + ' title="只复制「策略编号/样本编号」，逗号分隔，可跨策略">复制路径+编号</button>';
    h += '<button type="button" class="sample-batch-btn" data-batch-act="export-samples"' + (n && !state.exporting ? '' : ' disabled') + ' title="打包下载所选样本及其冻结行情数据为 ZIP 文件">导出选中样本</button>';
    if (state.copyFallback) h += '<textarea class="sample-batch-fallback" readonly rows="3" aria-label="手动复制">' + esc(state.copyFallback) + '</textarea>';
    bar.innerHTML = h;
  }

  // The checkbox cell (data-pick) selects; the row itself (data-sample) keeps opening the sample in app.js.
  function rowWrap(strategy, sample, html) {
    const on = state.selected.has(keyOf(strategy.id, sample.id));
    return '<div data-tag-sample="' + esc(sample.id) + '" class="sample-pick' + (on ? ' picked' : '') + '"><span class="sample-pick-box" data-pick="' + esc(sample.id) + '" title="勾选以复制路径"><input type="checkbox" tabindex="-1" aria-label="选择 ' + esc(sample.id) + '"' + (on ? ' checked' : '') + '></span>' + html + '</div>';
  }

  const TF_ORDER = ['1m', '3m', '5m', '10m', '15m', '30m', 's30m', '60m', 's60m', '120m', 's120m', '240m', 's240m', '1d', '2d', '4d', '5d', '8d', '20d', '1w', '2w', '1mo'];
  const tfRank = tf => { const i = TF_ORDER.indexOf(String(tf || '')); return i < 0 ? -1 : i; };
  function eventKeyOf(strategy, x) {
    if (root.EvolutionEvent?.eventKey) return root.EvolutionEvent.eventKey(x, strategy.id);
    return String(x?.research_meta?.event_id || '').trim() || String(strategy.id) + '/' + String(x.id);
  }
  // Evolution only: one row per event (its most recently saved sample); groups maps that row's id -> all members.
  function collapseEvents(shown, strategy) {
    const groups = new Map();
    if (strategy?.purpose !== 'evolution') return { rows: shown, groups };
    const byKey = new Map();
    for (const x of shown) { const k = eventKeyOf(strategy, x); if (!byKey.has(k)) byKey.set(k, []); byKey.get(k).push(x); }
    const rep = new Set();
    for (const list of byKey.values()) {
      const top = list.slice().sort((a, b) => savedMs(b) - savedMs(a))[0];
      rep.add(top);
      if (list.length > 1) groups.set(String(top.id), list.slice().sort((a, b) => tfRank(b.timeframe) - tfRank(a.timeframe) || savedMs(b) - savedMs(a)));
    }
    return { rows: shown.filter(x => rep.has(x)), groups };
  }
  function eventChips(x) {
    const list = state.ctx?.groups?.get(String(x.id));
    if (!list) return '';
    return '<span class="sample-event-tfs" title="同一段行情在各周期的样本，点周期打开">同段' + list.map(m =>
      '<button type="button" class="evo-tf' + (m === x ? ' current' : '') + '" data-sample="' + esc(m.id) + '" title="' + esc(m.id) + '">' + esc(m.timeframe) + '</button>').join('') + '</span>';
  }
  const membersOf = x => state.ctx?.groups?.get(String(x.id)) || [x];

  function tagChips(x) {
    const tags = tagsOf(x);
    if (!tags.length) return '';
    const ordered = tagRows(tags).flatMap(([, v]) => v);
    return '<span class="sample-tags">' + ordered.map(t => '<button type="button" class="sample-tag' + (isAiTag(t) ? ' ai-tag' : '') + (state.tagFilter.has(t) ? ' on' : '') + '" data-tag-filter="' + esc(t) + '" title="' + (isAiTag(t) ? 'AI研究标记（只读）：只看带「' + esc(t) + '」的样本（再点取消）' : '筛选：只看带「' + esc(t) + '」的样本（再点取消）') + '">' + esc(t) + '</button>').join('') + '</span>';
  }

  function render(shown, rowHtml, ctx) {
    const strategy = ctx.strategy;
    // A different study: start with no ticks, no tag panel and no tag filter (tags differ per study).
    const sid = strategy ? String(strategy.id) : null;
    if (sid !== state.lastStrategyId) {
      if (state.lastStrategyId !== undefined) { state.selected.clear(); state.copyFallback = ''; state.tagFilter.clear(); state.tagExclude.clear(); state.tagFilterMode = 'include';
        if (state.labelFocus && state.labelFocus.strategyId !== sid) state.labelFocus = null; }
      state.lastStrategyId = sid;
    }
    const all = shown;
    const lf = state.labelFocus;
    if (lf && strategy && lf.strategyId === String(strategy.id)) {
      const hit = shown.find(x => String(x.id) === lf.sampleId);
      // Evolution: keep the whole event (its other timeframes) together.
      const key = hit && strategy.purpose === 'evolution' ? eventKeyOf(strategy, hit) : null;
      shown = shown.filter(x => String(x.id) === lf.sampleId || (key && eventKeyOf(strategy, x) === key));
    }
    shown = shown.filter(matchesTagFilters);
    const { rows, groups } = collapseEvents(shown, strategy);
    state.ctx = { ...ctx, all, shown, rows, groups };
    root.SampleTags?.render?.();
    renderBar();
    if (!rows.length || !strategy) return '';
    // app.js puts tags and same-move timeframes on the card's second line (rowHtml.inlineExtras); others get them below.
    const line = x => rowHtml.inlineExtras ? rowWrap(strategy, x, rowHtml(x, tagChips(x) + eventChips(x)))
      : rowWrap(strategy, x, rowHtml(x)) + tagChips(x) + eventChips(x);
    if (!state.groupByDate) return rows.map(line).join('');
    return groupByDay(rows).map(([day, items]) => {
      const head = '<div class="sample-day-head"><strong>' + esc(day || '日期未知') + '</strong><span>' + items.length + ' 个</span>' +
        '<button type="button" class="quiet-btn" data-pick-day="' + esc(day) + '">选这一天</button></div>';
      return head + items.map(line).join('');
    }).join('');
  }

  function rerender() { state.ctx?.rerender?.(); }
  function toggle(sample) {
    const strategy = state.ctx?.strategy;
    if (!strategy || !sample) return;
    const on = state.selected.has(keyOf(strategy.id, sample.id));
    for (const m of membersOf(sample)) {
      const k = keyOf(strategy.id, m.id);
      if (on) state.selected.delete(k); else state.selected.set(k, entryFor(strategy, m));
    }
  }

  // Returns true when the click was a selection action (app.js then skips opening / editing the sample).
  function handleClick(e) {
    const ctx = state.ctx;
    const dayBtn = e.target.closest?.('[data-pick-day]');
    if (dayBtn && ctx) {
      const day = dayBtn.dataset.pickDay, items = (ctx.rows || ctx.shown).filter(x => localDay(savedAt(x)) === day).flatMap(membersOf);
      const allOn = items.every(x => state.selected.has(keyOf(ctx.strategy.id, x.id)));
      for (const x of items) {
        const k = keyOf(ctx.strategy.id, x.id);
        if (allOn) state.selected.delete(k); else state.selected.set(k, entryFor(ctx.strategy, x));
      }
      rerender();
      return true;
    }
    const chip = e.target.closest?.('[data-tag-filter]');
    if (chip) { toggleFilter(chip.dataset.tagFilter); return true; }
    const box = e.target.closest?.('[data-pick]');
    if (!box || !ctx) return false; // a click on the row itself opens the sample as before
    toggle(ctx.shown.find(x => String(x.id) === box.dataset.pick));
    rerender();
    return true;
  }

  async function copy(mode) {
    const text = buildCopyText(sortedEntries(), mode);
    if (!text) return;
    try {
      await root.navigator.clipboard.writeText(text);
      state.copyFallback = '';
      toast('已复制 ' + state.selected.size + ' 个样本' + (mode === 'paths' ? '的路径' : '的路径和编号'));
    } catch (_) {
      state.copyFallback = text;
      toast('浏览器未开放剪贴板权限，请从下方文本框手动复制');
    }
    renderBar();
  }

  async function exportSelected() {
    const entries = sortedEntries();
    const samples = entries.map(e => ({ strategy_id: e.strategyId, sample_id: e.sampleId }));
    if (!samples.length || state.exporting) return;
    state.exporting = true;
    renderBar();
    toast('正在打包 ' + samples.length + ' 个样本数据…');
    try {
      const response = await root.fetch('/api/samples/export?format=json', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ samples }),
      });
      if (!response.ok) {
        let body = {};
        try { body = await response.json(); } catch (_) {}
        throw new Error(body.error || 'HTTP ' + response.status);
      }
      if (!response.headers.get('Content-Type')?.includes('application/json')) throw new Error('请重启工作台服务以启用 JSON 导出');
      const blob = await response.blob(), url = root.URL.createObjectURL(blob), link = root.document.createElement('a');
      link.href = url;
      link.download = 'samples-export-' + new Date().toISOString().slice(0, 10) + '.json';
      root.document.body.append(link);
      link.click();
      link.remove();
      root.setTimeout(() => root.URL.revokeObjectURL(url), 60000);
      toast('已下载 ' + samples.length + ' 个样本数据的 JSON 文件');
    } catch (error) {
      toast('导出失败：' + error.message);
    } finally {
      state.exporting = false;
      renderBar();
    }
  }

  async function saveTags(change, entries = sortedEntries()) {
    const ui = root.ResearchUI, app = ui?.evolutionEventState?.();
    if (!entries.length || state.tagBusy) return;
    state.tagBusy = true; renderBar();
    let changed = 0, same = 0, failed = 0, skipped = 0;
    for (const e of entries) {
      try {
        const base = '/api/strategies/' + encodeURIComponent(e.strategyId) + '/samples/' + encodeURIComponent(e.sampleId);
        const got = await (await root.fetch(base)).json();
        const sample = got?.sample;
        if (!sample) { failed++; continue; }
        const before = userTagsOf(sample), want = await change(sample, before, e);
        if (want === null) { skipped++; continue; }
        if (want.length === before.length && want.every((t, i) => t === before[i])) { same++; continue; }
        const r = await root.fetch(base, { method: 'PATCH', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ research_meta: { ...(sample.research_meta || {}), groups: want }, expected_revision: sample.revision ?? 1 }) });
        const out = await r.json();
        if (!r.ok || !out?.sample) { failed++; console.warn('[标签] 保存失败', e.strategyId + '/' + e.sampleId, out?.error); continue; }
        changed++;
        e.revision = out.sample.revision;
        // Keep the open list and an open editor on the new revision (otherwise its next save would conflict).
        if (app && String(app.strategy?.id) === e.strategyId) {
          const i = (app.samples || []).findIndex(x => String(x.id) === e.sampleId);
          if (i >= 0) app.samples[i] = out.sample;
          if (String(app.editingId) === e.sampleId) {
            app.editingSampleRevision = Number(out.sample.revision);
            if (app.savedEditingContext) app.savedEditingContext.revision = Number(out.sample.revision);
            if (app.draft) app.draft.research_meta = { ...(app.draft.research_meta || {}), groups: want };
            const field = root.document?.getElementById('metaGroups'); if (field) field.value = want.join(', ');
          }
        }
      } catch (err) { failed++; console.warn('[标签] 保存失败', e.strategyId + '/' + e.sampleId, err); }
    }
    state.tagBusy = false;
    rerender();
    toast('标签：' + [changed && '改了 ' + changed + ' 个', same && same + ' 个本来就是', skipped && skipped + (curFamily() === 'candles' ? ' 个没有K线框、跳过' : ' 个没有S线笔、跳过'), failed && failed + ' 个失败（见浏览器控制台）'].filter(Boolean).join('，'));
  }
  // One sample's change for the suggest button. K studies count the box on the frozen bars (server side, small reply).
  function suggestChange(family) {
    if (family !== 'candles') return (x, before) => { const add = suggestTags(x); return add.length ? mergeSuggestion(before, add, family) : null; };
    return async (x, before, e) => {
      const strategy = { research_object: 'candles', purpose: x.purpose || state.ctx?.strategy?.purpose };
      if (!candleBoxKey(x, strategy)) return null;
      const r = await root.fetch('/api/strategies/' + encodeURIComponent(e.strategyId) + '/samples/' + encodeURIComponent(e.sampleId) + '/candle-bars');
      const counts = await r.json();
      if (!r.ok) throw new Error(counts?.error || 'candle-bars ' + r.status);
      const add = suggestTags(x, { strategy, counts });
      return add.length ? mergeSuggestion(before, add, family) : null;
    };
  }

  function toast(msg) {
    const el = root.document?.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => el.classList.remove('show'), 3000);
  }

  function onBarClick(e) {
    const btn = e.target.closest?.('[data-batch-act]');
    if (!btn) return;
    const act = btn.dataset.batchAct;
    if (act === 'select-all') {
      const ctx = state.ctx;
      if (!ctx?.strategy) return;
      for (const sample of ctx.shown) state.selected.set(keyOf(ctx.strategy.id, sample.id), entryFor(ctx.strategy, sample));
      state.copyFallback = '';
      rerender();
    }
    else if (act === 'clear') { state.selected.clear(); state.copyFallback = ''; rerender(); }
    else if (act === 'copy-paths') void copy('paths');
    else if (act === 'copy-ids') void copy('ids');
    else if (act === 'export-samples') void exportSelected();
    else if (act === 'untag-filter') { state.tagFilter.clear(); state.tagExclude.clear(); rerender(); }
    else if (act === 'unfocus-label') { state.labelFocus = null; rerender(); }
  }
  function onBarClickTag(e) {
    const mode = e.target.closest?.('[data-tag-filter-mode]');
    if (mode) { state.tagFilterMode = mode.dataset.tagFilterMode; renderBar(); return; }
    const f = e.target.closest?.('[data-tag-filter]');
    if (f) toggleFilter(f.dataset.tagFilter);
  }
  function tagMatches(tags, pattern) {
    return pattern === 'AI:*' ? tags.some(isAiTag) : tags.includes(pattern);
  }
  function matchesTagFilters(sample) {
    const tags = tagsOf(sample);
    return [...state.tagFilter].every(t => tagMatches(tags, t)) &&
      [...state.tagExclude].every(t => !tagMatches(tags, t));
  }
  function toggleFilter(t) {
    if (state.tagFilter.has(t) || state.tagExclude.has(t)) {
      state.tagFilter.delete(t); state.tagExclude.delete(t);
    } else {
      (state.tagFilterMode === 'exclude' ? state.tagExclude : state.tagFilter).add(t);
    }
    rerender();
  }

  let tagMenu = null;
  function closeTagMenu() {
    if (!tagMenu) return;
    tagMenu.remove();
    tagMenu = null;
  }

  function openTagMenu(e) {
    const row = e.target.closest?.('[data-tag-sample]'), ctx = state.ctx;
    if (!row || !ctx?.strategy) return;
    const sample = ctx.all.find(x => String(x.id) === row.dataset.tagSample);
    if (!sample) return;
    e.preventDefault();
    closeTagMenu();
    if (state.tagBusy) { toast('标签正在保存，请稍候'); return; }
    const menu = root.document.createElement('div');
    menu.className = 'sample-tag-context';
    menu.setAttribute('role', 'menu');
    menu.setAttribute('aria-label', sample.id + ' 标签');
    const tags = allTags(ctx.all, tagFamily(ctx.strategy)).filter(t => !isAiTag(t));
    const existing = userTagsOf(sample);
    menu.innerHTML = '<div class="sample-tag-context-title">' + esc(sample.id) + ' · 标签</div>' +
      (tags.length ? tags.map(t => '<button type="button" role="menuitemcheckbox" aria-checked="' + existing.includes(t) +
        '" data-context-tag="' + esc(t) + '"><span>' + (existing.includes(t) ? '✓' : '') + '</span>' + esc(t) + '</button>').join('') :
        '<div class="sample-tag-context-title">暂无可选标签</div>');
    const origin = root.document.activeElement;
    tagMenu = menu;
    root.document.body.appendChild(menu);
    const rect = menu.getBoundingClientRect();
    menu.style.left = Math.max(4, Math.min(e.clientX, root.innerWidth - rect.width - 4)) + 'px';
    menu.style.top = Math.max(4, Math.min(e.clientY, root.innerHeight - rect.height - 4)) + 'px';
    menu.addEventListener('click', ev => {
      const button = ev.target.closest('[data-context-tag]');
      if (!button) return;
      const tag = button.dataset.contextTag;
      closeTagMenu();
      void saveTags((item, before) => before.includes(tag) ? before.filter(t => t !== tag) : [...before, tag],
        [entryFor(ctx.strategy, sample)]);
    });
    menu.addEventListener('keydown', ev => {
      if (ev.key === 'Escape') {
        ev.preventDefault(); ev.stopPropagation(); closeTagMenu(); origin?.focus?.({ preventScroll: true }); return;
      }
      if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(ev.key)) return;
      ev.preventDefault();
      const buttons = [...menu.querySelectorAll('button')], index = buttons.indexOf(root.document.activeElement);
      const next = ev.key === 'Home' ? 0 : ev.key === 'End' ? buttons.length - 1 :
        (index + (ev.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length;
      buttons[next]?.focus();
    });
    menu.querySelector('button')?.focus();
  }

  function rememberLabel(e) {
    const label = e.target.closest?.('[data-saved-label]');
    if (!label || (e.type === 'keydown' && e.key !== 'Enter')) return;
    state.labelFocus = { strategyId: String(label.dataset.savedStrategy || ''), sampleId: String(label.dataset.savedLabel || '') };
  }
  function bind() {
    root.document?.getElementById('sampleList')?.addEventListener('contextmenu', openTagMenu);
    root.document?.addEventListener('pointerdown', e => {
      if (tagMenu && !tagMenu.contains(e.target)) closeTagMenu();
    }, true);
    root.document?.addEventListener('scroll', e => {
      if (tagMenu && !tagMenu.contains(e.target)) closeTagMenu();
    }, true);
    root.addEventListener?.('resize', closeTagMenu);
    const layer = root.document?.getElementById('savedSampleLayer');
    layer?.addEventListener('click', rememberLabel, true);
    layer?.addEventListener('keydown', rememberLabel, true);
    const bar = root.document?.getElementById('sampleBatchBar');
    bar?.addEventListener('click', onBarClick);
    bar?.addEventListener('click', onBarClickTag);
  }
  if (root.document?.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', bind); else bind();
  // The list may already have been drawn before this file loaded.
  root.ResearchUI?.renderSamples?.();

  const api = { matchesTagFilters, tagMatches, render, handleClick, groupByDay, collapseEvents, localDay, samplePath, strategyType, buildCopyText, exportSelected, suggestTags, tagsOf, userTagsOf, aiTagsOf, isAiTag, AI_SAMPLE_TAGS, cleanTag, tagKind, tagRows, allTags, rememberTag, deleteTag, visibleTags, PRESET_TAGS, PRESETS, tagFamily, isAutoKind, isKCount, kCountTag, countBarsInBox, candleBoxKey, mergeSuggestion, suggestLabel, suggestChange, _state: state };
  root.SampleBatch = api;
  if (typeof module !== 'undefined') module.exports = api;
})(typeof window === 'undefined' ? globalThis : window);
