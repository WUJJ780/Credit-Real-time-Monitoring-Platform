# 贡献指南 · 从需求到人类验收

这里是开发人员、审查者和 AI 的共同入口。工程规范 V1.1 适用于新增与修改的内容。旧代码与规范有差距时，记录差距及影响，避免把单项需求扩展成全库整改。

**首次接手**先看[系统架构](docs/architecture.md)，再按[本机启动手册](docs/authentication.md)创建隔离的演示环境。只改文档时无需初始化账号。AI 从 [AGENTS.md](AGENTS.md) 开始。

## 选择任务路径

| 我要做什么 | 先查哪里 | 交付的关键证据 |
| --- | --- | --- |
| 修一个函数或显示问题 | [Python](docs/coding-standard.md)、[前端](docs/frontend-standard.md) | 可复现输入、修复前后差异、回归结果 |
| 增加 API 或修改授权 | [接口](docs/api-standard.md)、[安全](docs/security-standard.md)、[日志](docs/logging-standard.md) | 契约、成功和拒绝案例、字段可见性 |
| 调整审批或添加岗位 | [Agent](docs/agent-standard.md)、[人工确认](docs/human-approval.md) | 决策依据、变更前后案例、双图及兜底验证 |
| 修改知识库与助手 | [RAG](docs/rag-standard.md) | 来源、检索样本、无答案及跨账号验证 |
| 修改存储或拆分服务 | [数据库](docs/database-standard.md)、[分布式](docs/distributed-standard.md) | 一致性边界、迁移与恢复演练、批准范围 |
| 发布或回滚 | [部署](docs/deployment-standard.md)、[Git](docs/git-standard.md) | 版本、环境、授权、观测与停止条件 |
| 审查 AI 代码 | [可维护性](docs/human-maintainability.md)、[AI 审查](docs/ai-code-review.md)、[测试](docs/testing-standard.md) | 可重现的测试记录与独立接手验证 |

以上专题加上本页和 AI 指引构成 18 份核心规范。认证手册描述具体实现。工作流、[模板索引](docs/templates/README.md)和决策记录用于执行与留证。更换维护者时使用[交接单](docs/templates/handoff.md)。

## 一次变更的六个步骤

1. **写清目标。** 记录可观察的成功与失败行为、非目标、基线分支和受影响的人。小修写在提交说明即可，跨模块任务使用[开发任务单](docs/templates/development-task.md)。
2. **确定权限。** 依据人工确认规范分级。确认决策者与执行者，必要时先提交[决策申请](docs/templates/decision-request.md)。同一批准不必重复申请，超出范围的部分重新判断。
3. **准备分支。** 从实际依赖的基线开独立分支。复现问题，找出受影响的调用方、文档、数据和测试。已有功能分支尚未合并时，标明基线及目标分支。
4. **实现和验证。** 保持差异聚焦。先写能识别错误的断言或记录复现步骤，再实现并按测试矩阵回归。修改策略需把业务预期与程序实际输出分别记录。
5. **审查和交接。** 用[PR 模板](.github/pull_request_template.md)说明影响。审查者从入口追到数据和错误路径，独立验证关键断言。附[测试报告](docs/templates/test-report.md)和适用的[验收清单](docs/templates/ai-acceptance.md)。
6. **交付。** 人类审查者记录通过、需修改或暂缓以及理由。是否合并、发布按授权范围执行。重大决策写入[ADR 索引](docs/adr/README.md)，不把讨论意见写成已批准事项。

## 本地开发起点

提交代码前请按[质量检查指南](docs/quality-gates.md)启用 pre-commit。开发依赖包含运行依赖。

从实际仓库根目录运行。Windows PowerShell 示例只修改当前终端的解释器搜索路径。

```powershell
git status --short --branch
py -3.12 -m venv .venv
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pre_commit install
python -m pre_commit run --all-files
python -m unittest discover -s tests -v
```

已有虚拟环境可以复用。在 Linux 或 macOS 上使用 `python3.12 -m venv .venv` 和 `.venv/bin/python`。首次调试风控请确认本地配置不连接真实数据源或付费模型。压测只在已获授权的环境执行。

## 如何理解规范

- **必须、禁止** 表示验收条件。**建议** 表示默认做法，可在评审中说明替代方案。**目标、候选、规划** 表示需要评估的方向，不能据此安装工具或改变项目。
- 运行行为以目标提交的代码和可复现实验为依据。设计意图查已批准的决策记录。发生冲突时写明两者差异，保留现有授权边界，按实际影响分级解决。
- 业务参数以[策略配置](credit_risk_system/config/risk_strategy.py)为准。工作流说明引用对应专题，避免复制容易过期的阈值和权限表。修改规范时检查引用、示例、负责人及验收方式。
- 第四阶段将 Ruff、MyPy、pre-commit 和 GitHub Actions 接入提交流程。存量问题、合并条件、单人开发保护方式与运行证据见[质量检查指南](docs/quality-gates.md)和[历史代码整改记录](docs/quality-review.md)。人类验收结论须单独记录。
