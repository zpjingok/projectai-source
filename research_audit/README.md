# AUDIT-00 ｜ 历史研究复验入口

本地旁路 v1。单一来源为 records/ 中每个版本的 JSON。依赖图、负结果和复跑缺口均实时计算，不维护三套易漂移的副本。无后台任务、Git 钩子、联网、外部依赖或自动复跑。

[规范](../knowledge/RESEARCH_AUDIT.md) · [蓝图增补](ADDENDUM_RESEARCH_AUDIT_V1.md) · [新模型复验提示](NEW_MODEL_REVIEW.md) · [记录模板](template.json) · [首批验收记录](BASELINE.md) · [待合入宪法补丁](AGENTS_09.pending.patch)

在 S_Research 根目录用 Python 3.9+ 执行。下列命令只读，check 将读取已登记的许可文档，仍需具备对应元数据访问权。

~~~sh
python3 -B research_audit/audit.py inventory
python3 -B research_audit/audit.py check
python3 -B research_audit/audit.py graph
python3 -B research_audit/audit.py impact E01
python3 -B research_audit/audit.py impact bridge@127101bd
python3 -B research_audit/audit.py negative
shasum -a 256 -c research_audit/BASELINE.sha256
~~~

impact 也支持 sha256:后接已登记文档的旧摘要。输出为包含起点在内的候选复查集和各自一条最短路径。graph 保留所有边及依赖理由。未知起点报错，空结果不能证明无影响。check 对内容漂移或失踪返回 2，格式、循环、悬空引用等错误非零退出。inventory 列 UNKNOWN，不给科学通过票。

## 仅获新增索引授权时

复制 template.json 至本目录新的 ID.json。按规范填写全部字段。commit 为归档引用的完整 Git 提交，不能用工作树当前 HEAD 冒充。evidence 填已授权文档的项目相对路径列表。只允许工具 document 函数中列明的文档名，父目录也须人工核准。遇未支持文件应使用已签的脱敏清单或另审白名单，禁止改名绕过。登记前检查路径、版本、数据权限、脱敏及依赖完整性。单写者串行操作。

~~~sh
python3 -B research_audit/audit.py register research_audit/ID.json
python3 -B research_audit/audit.py check
~~~

register 只新建 records/ID.json，保留输入字段并将证据路径转为摘要表。相同 ID 不覆盖，未登记上游不能引用。模板是输入说明，不会自行注册。后续版本应另行封存新增清单。测试命令为 python3 -B research_audit/test_audit.py，仅用目录内短暂合成夹具。
