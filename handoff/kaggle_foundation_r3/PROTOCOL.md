# Foundation r3 amendment（冻结）

本协议继承r2，唯一允许变化：保存B0 OOF哈希钉死、bootstrap提升20000、仅记录的Romano-Wolf/max-T定义、P4历史界/对齐/数值范围/ATR文字。主指标、0.02增量、CI>0、Holm<=0.05、样本门槛、90家族、C1/其他拟合超参和2024已查看身份不变。r1/r2不修改，未重拟合B0，未训练候选。

主参照唯一为本JSON b0_reference中18D+84D pooled及逐折OOF哈希对应文件；18D/84D仅次级参照。所有保存概率从旧OOF精确筛出，不重算概率。复拟合只可工程核对，lbfgs/tol1e-4布局敏感漂移约0.001AUC，预设绝对容差0.002，不能替代主参照或事后放宽。

Holm仍唯一晋升门禁。20000次同一批外折分层wave配对抽样同时供95%CI、中心化单尾p和max-T；固定seed20261213，缺失比较p1，家族不缩小。max-T采用固定bootstrap SD学生化，一侧stepdown按observedT降序、每步剩余centeredT*取max，再单调化p；零方差明确定义。max-T只记录，任何未来切换需新amendment且只适用于新一批候选。

18D历史界改264棒/min end263，本cohort无end262故不改计数/指标。配对要求event/label/order/fold完全一致，单类或不匹配报错；种子聚合拒绝同event跨fold。89ch特征工程支持abs(price)/ATR14<=1e5；超过或暖机后ATR0显式报错，非全域数值保证。事件ATR与冻结特征库TR首棒按JSON分别声明，不重定义旧特征。

合成数据先行定义并冻结：90比较×20000耗时测量；200次非退化全零效应试验（200event、5fold、4row/wave、3个独立score pair重复成90相关hypotheses），报告实际FWER和MonteCarlo不确定性；不挑种子/门禁，不使用真实候选。证据只支持本构造，不代替所有分布下的FWER证明。

禁止Kaggle连接/上传、GPU/云端训练、依赖安装、B0复拟合、候选训练、交易回测、2025+行情读取或Git提交/推送。完成即停待独立复验。
