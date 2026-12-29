# 系统架构与模块边界

[贡献指南](../CONTRIBUTING.md) · [架构现状依据](adr/baseline.md) · [分布式演进](distributed-standard.md)

## 当前可以运行的系统

当前工作台是模块化单体，FastAPI 托管静态页面并接受请求。一个服务进程管理多笔异步任务。六个岗位 Agent 加上负责受理与汇总的中台组成审批链。RAG 助手独立处理问答，通过流水线查询和补件。命令行演示直接运行工作流，不经过 Web 登录。

```mermaid
flowchart TD
    UI["监控台、表单、助手"] --> API["FastAPI 路由与身份校验"]
    API --> AUTH[("SQLite 账号、会话、归属")]
    API -->|受理或查询| PIPE["异步流水线"]
    API -->|用户对话| CHAT["RAG 助手"]
    CHAT -->|检索| KB["本地 Markdown 知识库"]
    CHAT -->|本人查单与补件| PIPE
    PIPE -->|异步图| GRAPH["LangGraph 编排"]
    CLI["命令行案例"] -->|同步图| GRAPH
    CLI -->|并发模式| PIPE
    GRAPH --> RISK["中台与六个岗位"]
    RISK --> ADAPT["工具、模型、数据与事件适配器"]
    PIPE -->|状态与 SSE| API
```

### 一笔申请从哪里开始

1. [server.py](../server.py) 的 `accept` 先为登录账号预留单号，再调用 [AsyncRiskPipeline](../credit_risk_system/core/async_pipeline.py)。HTTP 202 表示已受理，最终决定需继续查询。
2. [编排器](../credit_risk_system/core/orchestrator.py)用申请单号作为线程标识。CLI 和 API 分别使用同步和异步节点，共享 `_add_edges` 路由。
3. [中台](../credit_risk_system/agents/middle_platform_agent.py) 受理后进入进件审核。只有进件与反欺诈依次通过才进入信用和审批。提前终止的路径仍进入合规环节。
4. 合规明确未通过时直接汇总。存在自动批准或人工复核建议且未被该检查拦下时，走贷后计划节点再汇总。`finalize` 生成最终结果，尝试持久化及发布事件。生成贷后计划不代表发生了真实放款。
5. API 在展示时按账号过滤记录和字段。任务状态 `COMPLETED` 只说明处理结束，具体决定看 `final_decision.decision`。

## 修改位置与依赖方向

| 责任 | 权威定义 | 变更时要守住的边界 |
| --- | --- | --- |
| 输入与状态 | [贷款输入模型](../credit_risk_system/models/loan.py)、[岗位输出及上下文](../credit_risk_system/agents/resume/state.py) | 新代码直接使用统一模型，保留旧导入兼容性 |
| 权限与展示 | [权限策略](../credit_risk_system/auth/policy.py)、[接口规范](api-standard.md) | API、SSE 和助手各自校验，权限由服务端决定 |
| 调度与判断 | [Agent 规范](agent-standard.md)、[策略参数](../credit_risk_system/config/risk_strategy.py) | 调度负责顺序和状态，岗位负责证据与判断，最终冲突由中台裁决 |
| 数据与副作用 | [适配层](../credit_risk_system/core/data_layer.py)、[消息总线](../credit_risk_system/core/message_bus.py) | 新增集成通过明确的输入输出契约接入，业务层不直接拼接存储查询 |

新代码依次由接入层调用应用流程、应用流程调用业务逻辑，外部服务通过适配器提供数据。禁止业务模型反向依赖 HTTP 请求、前端直连数据库、跨模块修改私有状态。现有代码中的直接调用随相关需求逐步梳理，不强制整库重构。

## 哪些状态能恢复

SQLite 保存账号、会话和单号归属。进程内记录、任务、SSE 队列、LangGraph 内存检查点和助手历史在重启后不自动恢复。可选 MySQL、MinIO 写入与 Kafka 发布均需单独验证。接口有结果不能证明每个外部写入都成功。详见[存储边界](database-standard.md)。

**待解决的关键缺口**　[隔离故障复核](adr/baseline.md)显示，合规证据采集失败或合规规则降级至警告时，同步与异步图均曾保留自动通过建议。评审必须同时查看合规节点、路由和最终结果。改变该行为需先按 [L3](human-approval.md) 确认，再用故障样本验证。本文没有改变现有代码。

## 设计审查

- [ ] 能说明入口、数据所有者、写入点、失败结果、恢复方式和测试位置。
- [ ] 例子能从单笔提交追到用户可见字段。反例是仅增加 Uvicorn 进程就宣称支持跨节点恢复。
- [ ] 引入关键依赖、改变服务边界或工作流决策前，已比较保留现状的方案并记录[决策](adr/README.md)。
