---
name: add-risk-agent
description: 在信贷风控系统中新增一个风控岗位Agent（如催收岗/额度管理岗）。触发条件：用户要求"新增Agent/新增风控岗位/加一个环节/扩展流程"等。按项目约定完成输出模型登记、提示词登记、规则集、双图注册与全量验证。
---

# 新增风控岗位 Agent

先阅读[开发指引](../../../AGENTS.md)和[岗位设计卡](../../../docs/agent-standard.md)。新增岗位或改变路由属于 L3。核对[人类批准](../../../docs/human-approval.md)的输入证据、工具权限、路由、保守结果和验收案例。未确认部分只做影响分析。

## 背景约定

- 普通岗位先采集证据，再尝试模型、规则、默认策略。单独处理采集失败，并检查模型成功后强制约束能否生效。
- 不得新增关键证据缺失时自动放行的路径。核实最终裁决，不能仅依赖中间的警告。
- 同步与异步图共用路由，均需登记。结构化输出和提示词分别集中在 `agents/resume/state.py` 与 `agents/resume/prompts.py`。
- 以下代码片段说明登记位置，省略了导入和业务实现，不能直接运行。

## 步骤

### 1. 登记结构化输出模型 —— `credit_risk_system/agents/resume/state.py`

- 继承 `AgentResult` 定义新输出模型（如 `CollectionResult`）
- docstring 必须写明：**作用 / 生产者 / 消费者**（谁产生、谁消费、在流程中的角色）
- 枚举值若需新增（如催收策略枚举），加在该文件「通用枚举」区
- 优先从状态定义导入。若需兼容旧导入方式，验证 `models/risk.py` 的惰性转发与导出清单

### 2. 实现 Agent 类 —— `credit_risk_system/agents/<name>_agent.py`

继承 `BaseAgent[CollectionResult]`，实现以下三个核心方法。`build_prompt` 有默认实现，从提示词库按名称获取内容。

```python
class CollectionAgent(BaseAgent[CollectionResult]):
    name = "collection_agent"          # 必须唯一，作为提示词库/审计/消息总线键
    role = "催收管理Agent（催收岗）"
    result_model = CollectionResult
    tool_names = []                     # LLM Function Calling 工具（可选）

    def collect_evidence(self, ctx): ...   # 证据采集（阻塞SDK走 run_blocking）
    def rule_decide(self, ctx, evidence): ...   # 规则引擎决策（确定性主路径）
    def default_decide(self, ctx, evidence): ... # 保守兜底（转人工）
```

参考 `agents/intake_agent.py`（最简范式）。注意 `rule_decide` 用 `self._facts(ctx, evidence, **extra)`
构造标准化事实字典。

### 3. 登记提示词 —— `credit_risk_system/agents/resume/prompts.py`

在 `AGENT_PROMPTS` 注册 `PromptSpec`：

- `system`：角色定位 → 职责范围 → 决策口径 → 可调用工具 → 安全原则
- **决策口径中的阈值/权重必须用 `risk_strategy` 常量 f-string 插值**（保证与规则引擎同步，如 `rs.DTI_CAP`）
- `instruction`：输出要求（列出要产出的字段名）

### 4. 添加规则集 —— `credit_risk_system/core/rule_engine.py`

- 用声明式 `Rule(name, category, description, condition, score, message, severity)` 定义规则
- 条件用构造器：`between/ge/lt/eq/is_false/contains_keyword`（参考现有规则集）
- `severity` 描述规则等级。逐项检查岗位如何消费命中结果、路由和 `finalize` 如何处理，不能假设标记警告就会自动转人工
- 新建 `build_<stage>_rules()` 并在 `_BUILDERS` 注册
- 如涉及新阈值，**先加到 `config/risk_strategy.py`**，规则与提示词都引用它

### 5. 双图注册节点与路由 —— `credit_risk_system/core/orchestrator.py`

先在 `__init__` 实例化岗位，分别实现同步和异步执行器，再在 `_build_graph` 与 `_build_agraph` 注册各自节点。以下是对应位置的片段。

```python
# 同步图
g.add_node("collection", self._node("collection", self._run_collection))
# 异步图
g.add_node("collection", self._anode("collection", self._arun_collection))

async def _arun_collection(self, ctx):        # 异步节点调 arun()
    ctx.collection_result = await self.collection_agent.arun(ctx)
```

- 边与条件路由加在共享方法 `_add_edges`（两张图共用）
- 条件路由函数加 `@staticmethod _route_after_xxx(state)`
- 若新环节有输出，在 `PipelineContext` 增加对应字段（`state.py`）

### 6. 验证并交接

在隔离虚拟环境按[测试矩阵](../../../docs/testing-standard.md)运行，逐项比对新岗位、跳过路径、异常、降级、审计和最终决定。

```bash
python -m unittest discover -s tests -v
python main.py
python main.py --concurrent
```

涉及 API 时按[认证手册](../../../docs/authentication.md)在隔离环境准备账号并启动服务。需要压测时遵循 [README](../../../README.md) 的授权环境和短期令牌前提。用[验收表](../../../docs/templates/ai-acceptance.md)让维护者独立定位入口，修改一个测试条件并核对结果。

## 常见坑

- 只注册同步图 → 异步流水线/API 服务里新环节**静默缺失**（双图必须同步注册）
- 提示词漏登记 → `build_prompt` 抛 `KeyError: 提示词库中未登记Agent`
- 默认兜底写成 PASS → 违反安全原则（必须保守：转人工）
- 规则阈值写死在提示词/规则里 → 违反策略配置中心约定（必须引用 `rs` 常量）
- 输出模型 docstring 只写字段不写作用 → 破坏 state.py 的文档约定
