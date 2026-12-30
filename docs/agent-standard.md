# 多 Agent、Prompt 与风控规则开发规范

[贡献指南](../CONTRIBUTING.md) · [系统架构](architecture.md) · [测试矩阵](testing-standard.md)

## 开发前先画清决策边界

新增关键岗位、修改审批顺序、策略阈值、证据条件、工具权限或模型供应商属于重大设计选择。按[人工确认规范](human-approval.md)说明原行为、候选方案、影响样本、回滚方式与批准范围。新增说明文字也需判断是否实质改变模型判断。

| 岗位设计卡 | 写清的问题 |
| --- | --- |
| 标识与边界 | 唯一名称、岗位职责、禁止事项、上下游、能否改变最终结论 |
| 输入与输出 | 必需证据、来源与时效、缺失语义、Pydantic 模型、枚举、单位、生产者与消费者 |
| 工具 | 允许的工具及参数、账号与资源范围、读写副作用、超时、重试与幂等 |
| 决策 | 模型任务、确定性规则、冲突处理、降级条件及保守结果 |
| 验收 | 审计事件、结果可见范围、边界样本、同步和异步预期、失败时的下游行为 |

## 现有执行机制与必须守住的条件

[BaseAgent](../credit_risk_system/agents/base_agent.py) 先采集证据，再按模型、规则、默认策略顺序尝试决策。前一层成功时后层可能不会运行。证据采集在该降级链之前，必须单独测试采集异常。[中台](../credit_risk_system/agents/middle_platform_agent.py) 由代码受理和汇总，使用独立的 `dispatch/finalize` 接口。普通岗位通过 `BaseAgent[具体输出模型]` 将同步、异步返回值与状态字段绑定。RAG 问答另见[助手规范](rag-standard.md)。

**新增或修改的关键审批路径，必须通过独立的确定性检查验证强制约束。** 模型给出的结构合法、提示词写有应遵守的规则，都不足以证明业务校验通过。关键证据不足、授权不成立、合规不可用或结论冲突时，不得自动放行。具体转人工、拒绝或补件结论按批准的策略实现。

当前 `ComplianceAgent.default_decide` 会返回未通过和警告，中台的违规否决逻辑还检查 `VIOLATION`。缺失结果或仅有警告的异常路径需专项核对。[架构页](architecture.md)标明了这一现状，不能据本规范宣称已修复。

## 新岗位实施顺序

1. 在 [state.py](../credit_risk_system/agents/resume/state.py) 定义结构化输出和上下文字段，标注生产者、消费者与作用。不要在兼容层重新定义模型。
2. 在 [agents](../credit_risk_system/agents/) 实现 `collect_evidence`、`rule_decide`、`default_decide`。区分真实、模拟、缺失和过期证据。外部阻塞调用复用受控线程池。
3. 在 [prompts.py](../credit_risk_system/agents/resume/prompts.py) 注册角色、权限边界、依据、拒答条件和输出契约。禁止写入密钥或重复手填策略数字。模型返回的工具名和参数必须经过执行侧授权与校验。
4. 在 [rule_engine.py](../credit_risk_system/core/rule_engine.py) 声明事实键、条件、分值、等级和理由。阈值引用[策略源](../credit_risk_system/config/risk_strategy.py)。检查规则名是否参与字符串匹配，改名需同步验证所有消费者。
5. [编排器](../credit_risk_system/core/orchestrator.py) 同步与异步图一并登记，共用条件边。核实提前退出路径也能生成适当结果和审计。核对中台汇总、展示映射与敏感字段过滤。
6. 记录策略版本、证据是否齐全、实际使用层、阶段结果、异常类别和审计关联。避免保留完整模型输入及个人资料。按测试规范对照五个案例，同时增加新岗位专属断言。

## 评审一条规则时

以 `多头借贷` 为例。先追踪 `multi_platforms` 的提供方，再从 `MULTILOAN_RULES` 取边界，验证低于、等于和高于每档的命中与分值。再测缺失、零、异常类型以及与其他风险项叠加的结果。反例是只验证一个高分输入，便断定所有边界及最终拒绝都正确。

- [ ] 检查模型成功、模型失败、规则失败、证据缺失、超时和工具拒绝六条路径。
- [ ] 对比同步与异步的节点、最终决定和审计。对强制约束，验证最终结果而非仅检查节点状态。
- [ ] 评估拒绝、人工复核、补件比例的变化。标注样本来源与局限，不能把五个演示样本外推到整个客群。
- [ ] 使用相应操作单完成[新增岗位](../.claude/skills/add-risk-agent/SKILL.md)、[新增规则](../.claude/skills/add-risk-rule/SKILL.md)、[策略变更](../.claude/skills/adjust-risk-strategy/SKILL.md)、[合规审查](../.claude/skills/credit-compliance-review/SKILL.md)或[决策解读](../.claude/skills/decision-explain/SKILL.md)。
