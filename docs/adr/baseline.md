# 既有架构基线

[决策索引](README.md) · [系统架构](../architecture.md) · [认证手册](../authentication.md)

核对基线为认证功能分支的提交 `17dbd258635a221dc6d17c9b3c727eb65e9bbbc6`。以下事实来自该版本的代码，只能用于理解当前约束。没有据此推定原作者的取舍、当时的授权或实际生产部署。

| 观察到的行为 | 可复查的位置 | 对后续方案的影响 |
| --- | --- | --- |
| 单服务托管 HTTP、静态界面和流式进度，流水线状态保存在进程内 | [server.py](../../server.py)、[async_pipeline.py](../../credit_risk_system/core/async_pipeline.py) | 进程重启或跨实例请求不能依赖原有内存。扩容前需设计共享状态与恢复 |
| 认证数据存入本地 SQLite，访问令牌校验还依赖服务端会话和角色 | [auth/store.py](../../credit_risk_system/auth/store.py)、[权限策略](../../credit_risk_system/auth/policy.py) | 迁移须保留账号、撤销、轮换和归属的一致性 |
| 同步和异步图共享路由，最终决定在中台汇总 | [orchestrator.py](../../credit_risk_system/core/orchestrator.py)、[中台](../../credit_risk_system/agents/middle_platform_agent.py) | 只检查单个节点不足以确认最终行为。特别关注合规证据缺失及警告路径 |
| 助手检索本地 Markdown，查询与补件经过业务流水线 | [检索](../../credit_risk_system/core/rag_store.py)、[助手](../../credit_risk_system/agents/rag_agent.py) | 选用新检索技术或增加工具之前要复核数据范围、账号隔离和评估样本 |
| 外部存储和事件适配器存在可选路径 | [数据层](../../credit_risk_system/core/data_layer.py)、[消息总线](../../credit_risk_system/core/message_bus.py) | 单机演示成功无法证明外部依赖、持久化或分布式容错通过验收 |

相对链接指向阅读时所在的版本。核对历史可用 `git show 17dbd25:server.py` 等命令。若未来找回原始记录，附上可信来源和适用版本。新设计的取舍进入独立 ADR。

## 可复核的合规故障记录

2026-12-30 在上述提交的隔离副本验证。环境为 Linux、Python 3.12.16，未启用远程模型或真实外部依赖。使用 `main.build_demo_cases()["normal"]` 虚构申请，每组重新创建 `CreditRiskOrchestrator`。在测试进程中用 `unittest.mock.patch.object` 让指定方法抛出 `RuntimeError`，分别调用 `run` 和 `arun`，读取最终决定。对照组不替换方法。

| 合规岗位场景 | `stage_results` 中的合规阶段 | `compliance_passed` | 同步决定 | 异步决定 |
| --- | --- | --- | --- | --- |
| 正常对照 | PASS | true | APPROVED | APPROVED |
| `collect_evidence` 抛出异常 | 缺失 | true | APPROVED | APPROVED |
| `rule_decide` 抛出异常，进入默认策略 | MANUAL_REVIEW | false | APPROVED | APPROVED |

[编排器](../../credit_risk_system/core/orchestrator.py)记录节点异常后继续执行。[合规岗位](../../credit_risk_system/agents/compliance_agent.py)的默认结果含警告。[中台](../../credit_risk_system/agents/middle_platform_agent.py)在结果缺失时将合规标记设为真，否决原自动通过建议又依赖明确的严重违规。故障组均与[新增关键路径的验收条件](../agent-standard.md)冲突。这是原有实现的风险，不能将表内故障结果当作未来测试的通过标准。

**待人工决定**　合规证据缺失或无法完成检查时，应转人工、阻止受理还是进入可恢复的等待状态。选择前需明确额度与利率展示、审计、补偿以及在途记录的处理方式。未来变更按 L3 审议。此次仅记录复现证据，未修改行为。
