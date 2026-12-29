---
name: adjust-risk-strategy
description: 调整信贷风控策略参数（审批阈值、欺诈分档、利率加点、评分卡分箱、准入条件等）的安全迭代流程。触发条件：用户要求"调整策略/改阈值/收紧风控/放宽审批/调整利率"等。按配置中心约定修改并全量验证策略影响。
---

# 风控策略迭代

审批、反欺诈、额度与定价策略变更属于 L3。先分析后果，取得[明确人类决定](../../../docs/human-approval.md)再按批准范围实施。设计批准与生产发布分别核对。

## 策略参数速查（risk_strategy.py 分区）

| 分区 | 关键参数 | 影响 |
|---|---|---|
| 一、进件审核 | `AGE_MIN/MAX`、`INCOME_MIN`、`AMOUNT_MIN/MAX`、`TERM_MIN/MAX`、`OCR_CONFIDENCE_MIN`、`DOC_WEIGHTS` | 准入硬条件与资料完整度 |
| 二、反欺诈 | `FRAUD_BANDS`（欺诈分→等级）、`BLACKLIST_WEIGHTS`、`MULTILOAN_RULES`、`DEVICE_SIGNALS`、`MODULE_CAPS`、`GANG_FRAUD_LINK_SCORE` | 欺诈评分与一票否决线 |
| 三、信用评估 | `DTI_CAP`（转人工线）、`DTI_HARD_REJECT`（拒绝线）、`GRADE_BANDS`、`INCOME_MULTIPLES`、`SCORECARD_CONFIG` | 信用等级/额度倍数/硬拒绝 |
| 四、审批决策 | `AUTO_APPROVE_RISK`、`AUTO_REJECT_RISK`、`COMPOSITE_WEIGHTS`、`LPR_1Y`、`GRADE_SPREADS` | 自动通过/拒绝线与利率定价 |
| 五、贷后管理 | `PD_BY_GRADE`、`MIGRATION_MATRIX`、`MONITORING_PLANS` | 贷后分级/监控/催收 |
| 六、合规审计 | `PROHIBITED_PURPOSE_KEYWORDS`、`RATE_CAP_LPR_MULTIPLE`、`RATE_CAP_ABSOLUTE` | 项目合规检查，须单独评审 |

## 修改流程

1. **记录基线。** 从[策略配置](../../../credit_risk_system/config/risk_strategy.py)定位参数和单位，搜索规则、评分卡、提示词、知识材料及展示层的引用。记录旧值、来源、现有决定和拟变动样本。
2. **评估与请示。** 用同一组虚构样本比较维持现状和候选策略。说明自动通过、转人工、补件、拒绝、额度、利率与人工处理量的变化。用[决策申请](../../../docs/templates/decision-request.md)核实范围和恢复条件。涉及定价、用途或授权时增加[合规审查](../credit-compliance-review/SKILL.md)。
3. **按批准实施。** 优先在配置源修改，复查所有消费者。若发现另外的硬编码或旧进程缓存，记录影响。引入新的判断逻辑或改变客户范围前核对授权，禁止靠调整测试预期掩盖偏差。
4. **验证实际影响。** 按[测试规范](../../../docs/testing-standard.md)在独立进程执行同步和异步五案例。逐档比较等于、略低、略高、缺失及冲突样本的决定、审计和关键字段。模型成功与降级分别验证。样本数量不足时不得推断总体效果。
5. **留存证据。** 记录基线和变更版本、实际结果、非预期差异、审批依据与回退。若需要压测，按 [README](../../../README.md) 在已授权环境准备风控人员或管理员的短期令牌，并核对角色、受理与终态。性能压测不能代替策略验证。

## 示例与反例

收紧负债率边界前，先列出会从自动通过转为人工复核的样本，复核月收入单位与临界值运算符。某一演示案例通过，不能证明其他分档、提示词及缺失证据路径也正确。发生非预期放行时先停止交付并记录影响。
