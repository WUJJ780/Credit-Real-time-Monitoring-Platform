---
name: add-risk-rule
description: 在规则引擎中新增一条声明式风控规则（准入/反欺诈/信用/审批/合规/贷后）。触发条件：用户要求"加一条规则/新增风控规则/某情况也要拦截/加上XX校验"等。按声明式规则约定实现并单测验证。
---

# 新增风控规则

先对照[岗位规范](../../../docs/agent-standard.md)核实业务口径。新增或改变审批判断、阈值与风险分属于 L3。按[人工确认](../../../docs/human-approval.md)记录对照样本和获批范围后实施。

## 规则结构

在 [rule_engine.py](../../../credit_risk_system/core/rule_engine.py) 的对应构造函数登记 `Rule`。名称承载业务含义，分类用于聚合，说明和消息用于展示，条件读取已核实的事实，分值可为固定值或函数，严重度需沿消费链验证。以已有的“多头借贷”为例，命中边界取 `rs.MULTILOAN_RULES[-1][0]`，分值取按门槛降序排列的第一项匹配档。禁止复制一份阈值到调用端。

## 步骤

### 1. 确定 facts 键（标准化事实字典）

规则条件读取的键来自 `ctx.application.facts()` + 各 Agent 的 evidence。现有键约定
（见 rule_engine.py 模块 docstring）：基础 `age income amount term purpose memo
phone_months education marital housing work_years income_evidence consent authorization channel`；
进件 `missing_docs ocr_confidence identity_verified`；反欺诈 `blacklist_max multi_platforms
query_7d rooted emulator proxy first_seen_days account_count ip_mismatch gang_score
similar_fraud`；信用 `has_report history_years overdue_m1..m3 overdue_total utilization
query_3m credit_cards dti free_cash_flow credit_score grade`；审批 `fraud_score fraud_level
composite_risk suggested_max`；合规 `annual_rate decision audit_count`。

新规则需要的键不存在时，先在对应 Agent 的 `collect_evidence` 或 `_facts(ctx, evidence, **extra)` 中补齐，
再写规则。

### 2. 条件构造器（必须用，不要裸写 lambda 读 dict）

- `ge(key, v)` / `lt(key, v)` / `between(key, lo, hi)` / `eq(key, v)`
- `is_false(key)`（授权/开关类布尔）
- `contains_keyword(key, keywords)`（用途/备注关键词，如合规禁止用途）
- 多条件组合：lambda 里 `and/or`（参考「影像质量提示」规则）

### 3. 阈值进配置中心

规则涉及的数字阈值**先加 `config/risk_strategy.py`**（如 `rs.MY_NEW_THRESHOLD`），
规则、提示词、策略文档统一引用——不要硬编码。

### 4. 检查等级与最终后果

`VIOLATION` 表示严重违规，`WARNING` 表示警告。引擎提供命中记录，具体结果由岗位、路由和中台共同决定。明确验证拒绝、补件或转人工的目标结果。不得依据一个等级推断最终审批，更不能在关键证据缺失时新增自动通过路径。

### 5. 用单元测试核对规则边界

以下片段在仓库根目录执行，无需服务。它核对现有规则的每个分档与最小阈值下方的行为。修改策略时还需独立核对配置值与批准的业务样本，避免测试和实现同时改错。

```python
from credit_risk_system.config import risk_strategy as rs
from credit_risk_system.core.rule_engine import get_rule_engine

engine = get_rule_engine("antifraud")


def multiloan_score(platforms: int) -> float | None:
    facts = {"multi_platforms": platforms, "first_seen_days": 365}
    hits = [r for r in engine.triggered(facts) if r.rule.name == "多头借贷"]
    assert len(hits) <= 1
    return hits[0].rule.score_of(facts) if hits else None


for threshold, points in rs.MULTILOAN_RULES:
    assert multiloan_score(threshold) == points
assert multiloan_score(rs.MULTILOAN_RULES[-1][0] - 1) is None
```

### 6. 回归与复核

按[测试矩阵](../../../docs/testing-standard.md)增加边界前后、缺失、异常和叠加样本，对比同步与异步图的五个演示结果及实际影响。记录证据来源、命中分值、审批结果和审计。按[可维护性要求](../../../docs/human-maintainability.md)说明下一次改动的唯一配置入口。

## 常见坑

- 缺失键可能产生意外命中或漏判。`_num(key)` 将缺失值转为零，`is_false` 也会把缺失当作假。务必先验证所需事实
- 对计分必需的事实先校验存在性和类型，区分零值与缺失。分档互斥和叠加封顶应独立验证
- 规则名与提示词/审计展示直接关联，起名用业务语言（如「设备ROOT/越狱」而非「rule_01」）
- 合规类规则（利率/用途/授权）新增后，同步检查 `resume/prompts.py` 合规提示词里的规则清单
  （`_compliance_rule_list()` 是动态注入的，规则名会自动出现）
