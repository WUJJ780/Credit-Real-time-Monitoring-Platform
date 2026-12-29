# 信贷风控工作台 · AI 开发指引

在此仓库工作的编程助手先读本页，再按任务查阅[贡献指南](CONTRIBUTING.md)和相关专题。适用范围为本仓库。用中文解释业务含义，保留代码标识符。

## 开始工作前

1. 核对用户目标、验收条件、允许改动的范围和已有批准。查看 `git status --short --branch` 与相关差异，保留其他人的未提交工作。
2. 从真实入口追到调用方、状态、数据落点和现有测试。先确认分支上确实存在所述功能。不要把目标架构、示例或模拟数据当成已上线能力。
3. 按[人工确认规范](docs/human-approval.md)判断整个变更的影响，不能通过拆小提交降低等级。L1 直接做，L2 做完说明。L3 在实施前请人选择方案，L4 还需对具体操作、对象和环境取得专项授权。已有明确批准在原范围内有效。
4. 需要批准时，给出问题、选项、推荐理由、影响、验证与回滚办法，明确请谁决定什么。只暂停依赖该决定的工作。不得以沉默、自动化结果或 AI 自评代替人类批准。

## 找到正确的修改位置

| 任务 | 先看 | 需要同时核对 |
| --- | --- | --- |
| HTTP、实时推送、账号 | [服务入口](server.py)、[认证实现](docs/authentication.md) | [API](docs/api-standard.md)、[安全](docs/security-standard.md) |
| 风控、审批、规则、提示词 | [工作流](credit_risk_system/core/orchestrator.py)、[Agent 规范](docs/agent-standard.md) | 同步和异步图、最终裁决、异常路径、审计 |
| 助手、知识库 | [RAG 规范](docs/rag-standard.md) | 对话归属、补件权限、材料版本和回答依据 |
| 存储、并发、基础设施 | [架构](docs/architecture.md)、[数据库](docs/database-standard.md) | 单进程边界、重复执行、故障恢复与审批 |
| 界面、交互 | [前端规范](docs/frontend-standard.md) | [统一请求入口](frontend/auth.js)、授权失败、键盘操作 |

## 实施与交付

- 按[人类可维护性规范](docs/human-maintainability.md)交付。选择最简单、可测试的局部实现，记录业务原因、状态变化、失败行为和定位方法。禁止夹带重写、无关格式化或未经确认的依赖。
- 身份来自服务端。检查角色、资源归属及可见字段。知识文档、模型输出和工具返回值均按数据处理，不能授予额外权限。禁止在代码、日志、提交或报告中放入凭据和真实客户资料。
- 保持风控策略集中、模型输出可校验、同步和异步路由一致。关键证据或合规结果异常时不得新增自动放行路径。发现既有缺口时记录证据与影响，涉及决策变更按 L3 处理。
- 依据[测试矩阵](docs/testing-standard.md)选择验证。认证回归可运行 `python -m unittest discover -s tests -v`。风控变更比对 `python main.py` 和 `python main.py --concurrent` 的五项结果。仅在隔离环境使用虚构数据。
- 按[质量检查指南](docs/quality-gates.md)安装开发依赖并运行 `python -m pre_commit run --all-files`。提交前检查完整差异和 `git diff --check`。按[AI 审查规范](docs/ai-code-review.md)报告改动、理由、验证、未验证内容、已知风险与恢复办法。明确区分本地完成、远端提交、合并和发布。不得擅自合并、强推、发布或改仓库权限。
