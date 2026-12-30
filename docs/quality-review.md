# 历史代码质量审查与整改记录

[贡献指南](../CONTRIBUTING.md) · [可维护性规范](human-maintainability.md) · [检查指南](quality-gates.md)

## 范围和责任

- 审查日期：2026-12-30。基线为 main 的 `22aed60f83657fc65ba3e20872d1fe626418419f`，整改分支为 `refactor/legacy-quality`。
- 本次明确要求整改历史代码。检查覆盖 Python 全库、前端脚本、认证与权限入口、普通岗位及中台、流水线、模型工厂、外部数据适配器和质量检查流程。
- 整体按 L2 工程质量整改交付。未修改角色权限表、Token 生命周期、风险权重、审批阈值、合规裁决条件、外部服务选型、数据库结构或 main 的保护配置。涉及 L3 的已知问题单列待决策，不能用本次测试结果替代业务负责人批准。
- 由 AI 进行代码审查、修正、测试和文档更新。最终人工接手、审查及合并结论留给项目维护者。

## 整改前后可复核指标

| 检查项 | 基线 | 整改工作树 |
| --- | ---: | ---: |
| Ruff Lint 诊断数 | 45 | 0 |
| Ruff Format 待格式化文件数 | 41 | 0 |
| MyPy 诊断数 | 84 | 0 |
| Python unittest 测试通过数 | 25 | 37 |
| 前端 Node.js 单元测试通过数 | 0（尚未接入） | 3 |
| 覆盖率（语句与分支合并计量） | 70.8% | 73.0% |

历史源文件摘要已从 [.quality-baseline.json](../.quality-baseline.json) 中全部删除。没有降低 Ruff、MyPy 规则或质量门槛。MyPy 对 PyMySQL、Kafka、PyMilvus 的四处 SDK 导入使用限定到 `import-untyped` 的局部说明，因为现有版本没有内置可用类型存根。项目自身代码仍受类型检查，真实 SDK 行为须另行集成验证。

格式化时在格式化前后比较 51 个 Python 文件的 AST（不含源码位置信息），结果完全一致。本次任务范围包括历史格式问题，因此跨文件整理有明确依据。与基线相比，14 个 Python 文件的 AST 保持一致。

## 发现、修复与验收位置

| 问题 | 修正和维护入口 | 验收依据 |
| --- | --- | --- |
| 缺少最终决策时先记为 COMPLETED，随后又记为 FAILED，污染统计 | [异步流水线](../credit_risk_system/core/async_pipeline.py)在进入成功终态前检查最终决策，缺失时只进入故障终态。显式声明事件队列和记录类型 | 缺失、存在、超时三个独立场景 |
| 普通岗位返回宽泛类型，中台与普通岗位的模型不相容，旧导入路径隐藏结果类型 | [普通岗位基类](../credit_risk_system/agents/base_agent.py)以具体输出模型约束返回类型；[中台](../credit_risk_system/agents/middle_platform_agent.py)使用自己的确定性入口，保留辅助决策方法；[兼容层](../credit_risk_system/models/risk.py)保持延迟导入 | 26 个兼容导出与真实模型一致；同步和异步五案例与基线相同 |
| 前置结果缺失后直接访问属性；CLI 可能将丢失的并发结果静默略过 | [审批](../credit_risk_system/agents/approval_agent.py)、[贷后](../credit_risk_system/agents/postloan_agent.py)、[CLI](../main.py)显式判断缺失状态并报错。保留原有失败、降级和裁决条件 | MyPy 全通过、双 CLI 回归及流水线失败测试 |
| RAG 将结构化消息内容直接当字符串，文本块回答会异常降级 | [助手](../credit_risk_system/agents/rag_agent.py)使用已锁定 LangChain 版本的文本提取接口，空文本仍走原有模板 | 字符串、文本块和无文本块三组断言 |
| MinIO 下载后连接未释放；向量检索记录缺少字段契约；MySQL 连接池缺少类型 | [数据层](../credit_risk_system/core/data_layer.py)在成功或读取异常后关闭响应并释放连接；声明历史案件及相似度字段类型 | MinIO 模拟读成功/失败、离线读写、向量 Top-K 排序断言 |
| MCP 管道与进程生命周期缺少保护，握手或注册失败可能泄漏资源 | [MCP 客户端](../credit_risk_system/core/mcp_client.py)检查 stdio、回收异常进程及管道，完成单个服务器全部工具注册后才发布引用 | 模拟握手成功、握手失败及部分注册失败 |
| 模型创建参数类型不明确，工具调试日志直接打印原始参数 | [模型工厂](../credit_risk_system/core/llm_factory.py)明确构造参数及 SecretStr，保留未配置时的规则降级；[普通岗位](../credit_risk_system/agents/base_agent.py)、[重试](../credit_risk_system/core/retry.py)等仅记录相关异常类别与必要标识 | 模型工厂模拟测试；敏感日志语句差异审查 |
| 动态卡片字段未统一转义；助手链接接收任意地址；切换会话时可能混入旧请求结果 | [监控台](../frontend/app.js)转义动态字段、修正失败/超时提示；[助手](../frontend/chat.js)限制现有申请入口、发送期间暂禁新会话 | Node.js 渲染测试，人工浏览器交互仍待验收 |
| 认证查询依赖 SQL 返回列的顺序，类型声明与实际载荷不匹配 | [会话存储](../credit_risk_system/auth/store.py)显式使用列名构造 Principal；[权限策略](../credit_risk_system/auth/policy.py)使用只读映射输入，保留字段过滤和授权规则 | 19 项现有认证集成回归全通过 |
| MyPy 无诊断时输出空行，质量检查器尝试解析为空 JSON 导致成功路径失败 | [检查器](../scripts/quality.py)跳过空白行，仍拒绝无诊断错误退出及非 JSON 结果 | [反例测试](../tests/test_quality.py)真实覆盖此路径 |

此外清除未使用的导入、局部变量、不必要的 f-string 和未声明的类型。修改旧文件时采用同一套格式检查，未引入新依赖。

## 离线验收记录

环境：Linux、Python 3.12.16、Node.js 24.24.0，安装仓库原有锁定开发依赖。在仓库根目录执行静态检查，源代码通过 Git tree 导出到临时目录并清空运行环境变量（仅保留 PATH、临时 HOME 和 UTF-8 设置），在其中运行单元测试。未读写真实客户或远程服务。

```bash
python -m pip check
python -m pre_commit run --all-files --verbose
python -m ruff check .
python -m ruff format --check .
python -m mypy .
python -m compileall -q credit_risk_system server.py main.py scripts tests
for script in frontend/*.js; do node --check "$script"; done
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
node --test tests/frontend.test.js
git diff --check
```

所有命令通过。37 项 Python 测试运行约 25 秒（19 项认证、5 项质量检查器、11 项历史缺陷、2 项 CLI 回归），失败与跳过均为 0。前端 3 项通过，失败与跳过均为 0。覆盖率 73.0%，覆盖率统计不包含 CLI 子进程，未按百分比声明生产验收。以下为五个既有虚构案例在同步与异步 CLI 中的共同结论。

| 案例 | 同步 | 异步 |
| --- | --- | --- |
| normal | APPROVED | APPROVED |
| fraud | REJECTED | REJECTED |
| review | MANUAL_REVIEW | MANUAL_REVIEW |
| supplement | SUPPLEMENT | SUPPLEMENT |
| compliance | REJECTED | REJECTED |

为验证新断言能发现历史问题，把同一组新增测试复制到基线源码的独立快照中运行。5 个具有明确旧问题的 Python 测试出现 5 次断言失败（含两个 MinIO 子场景）和 1 次解析错误；3 个前端测试出现 2 个失败、1 个通过（原有 Markdown 文本已能正确转义）。整改后全通过。测试通过不能证明尚未修复的合规异常分支安全。

## 可维护性复查和后续顺序

按照[可维护性规范](human-maintainability.md)的建议值测量生产代码（不计测试）。依然有 3 个文件超过 500 行：数据适配器集合（约 680 行）、集中状态模型（630 行）、规则引擎（523 行）；RAGAgent 超过 300 行；12 个函数超过 50 行。

- 状态模块按数据模型与业务阶段分区；规则文件包含集中定义的策略清单；演示入口的长函数主要为静态样本。短期保留集中定义的位置，避免复制类型、规则及虚构样本。
- 数据层可按适配器拆分；RAG 可拆分会话状态、意图与业务交互；中台 `finalize`（121 行）、审批和贷后关键路径继续检查职责边界。建议先补充故障和决策矩阵，再选择等价重构方式。未对其他长函数机械拆分。
- 此处只测了文件、类和函数的行数，未测量圈复杂度或嵌套层数。接手能力和关键路径完整性仍需人工验证。

### 待人工确认的风险

| 优先级 | 现状 | 待决定 |
| --- | --- | --- |
| P0 | [已复现合规故障](adr/baseline.md)：采集异常时合规结果缺失仍可能自动通过；规则失败进入警告兜底也可能自动通过。该问题影响额度、定价与贷后路由 | 建议原自动通过但合规未确认的申请转人工、清空额度与利率、跳过贷后计划；明确违规保持拒绝；已有拒绝与补件保持原结论。需业务负责人确认后实施，未确认前不用于真实审批 |
| P1 | [工具入口](../credit_risk_system/core/tools.py)接受工具名并查询全局工具注册表，MCP 工具也会加入岗位可用清单；实际调用与本笔申请和岗位范围的绑定有待核验 | 设计岗位工具白名单、申请上下文绑定、MCP 数据范围及拒绝回归，需确认工具能力与授权边界 |
| P1 | 外部适配器失败可能切换到 Mock；MCP stdio 读取未设置请求级超时；流水线和会话状态仍有单进程边界 | 单独评审生产依赖不可用时的行为与分布式恢复方案；真实外部服务测试、浏览器交互、并发压测和容灾演练未执行 |
| P2 | 本轮减少了若干日志原始参数与异常正文，其他 SDK 错误、审计事件及数据保留仍需要系统性检查 | 制定脱敏字段与留存清单，再验证所有关键路径，未进行真实数据或密钥扫描后的处置 |

## 接手、回退与验收

从 [任务处理](../credit_risk_system/core/async_pipeline.py)的 `_process` 找到失败与成功条件，再用 `tests/test_legacy_quality.py` 的 `test_missing_final_decision_counts_only_failure` 在隔离副本复现。确认缺失决策不写成功事件，统计不重复计数。复核所有测试、实际入口的调用关系及未完成风险，按[验收表](templates/ai-acceptance.md)记录人工结论。

整改未改数据库结构与令牌协议，无独立数据迁移需要回滚。尚未合并时暂停或关闭整改 PR 即可保留 main 原状态；如合并后需要回退，基于该 PR 的合并提交建立 revert PR，继续通过现有质量门禁。由于门禁禁止恢复历史例外，回退时保留非相关的已修正静态问题及基线清零状态，并重新运行回归。先复核是否有其他依赖该提交的改动。回退代码不等同于恢复已经产生的数据或消息。

**人工验收状态：待复核。** 远端 CI 和是否合并以相应 PR 的最新提交与真实检查结果为准。
