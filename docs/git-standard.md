# Git 协作与版本管理

[贡献指南](../CONTRIBUTING.md) · [PR 模板](../.github/pull_request_template.md) · [发布规范](deployment-standard.md)

目标是让审查者能看清单次修改的意图、基线、证据和撤销办法。GitHub 合并条件与仓库侧核验方式见[质量检查指南](quality-gates.md)。

## 分支与提交

| 分支 | 用途 | 示例 |
| --- | --- | --- |
| `main` | 稳定基线 | 经 PR 及 `quality` 检查合入。单人模式下不强制第二人审批 |
| `feature/*` | 新功能 | `feature/application-export` |
| `fix/*` | 行为修复 | `fix/session-expiry` |
| `refactor/*` | 保持行为的结构调整 | `refactor/decision-builder` |
| `docs/*` | 文档与模板 | `docs/development-standards` |
| `ci/*` | 开发工具与持续集成 | `ci/phase-4-quality-gates` |
| `hotfix/*` | 紧急补丁 | `hotfix/session-revocation` |

从已核实的提交创建独立分支。依赖未合并功能时，在 PR 标明依赖提交，优先对该功能分支评审增量。改目标前重新检查差异，防止夹带前置功能。

```bash
git status --short --branch
git diff
git diff --cached
git diff --cached --check
```

提交标题使用 `type(scope): 中文动词短语`。常用类型为 `feat`、`fix`、`refactor`、`test`、`docs`、`ci`、`perf` 和 `chore`。不兼容变更用 `!` 明示并在正文写迁移路径、批准依据和回退条件。

- 推荐 `test(auth): 覆盖撤销会话后的实时推送`。能从标题看出范围和可以复现的结果。
- 反例 `update all`。把重排格式、改变审批阈值和数据库迁移合在一起，无法单独判断风险和回滚。

## 审查与合入

1. 每次提交只处理一个可解释目的。变更业务策略时记录原值、新值、单位、原因、批准范围和回归结果。敏感资料仅保留受控引用。
2. 使用 [PR 模板](../.github/pull_request_template.md) 对照实际基线。由人类审查关键业务、权限、迁移和未验证项。AI 可提供审查意见，不能替人批准。
3. 提交增加后重新核对受影响项。解决冲突时保留对方修改，遇到互斥的业务选择交由负责人决定。禁止直接推送业务改动到 `main`、擅自改写共享历史或覆盖他人工作。
4. 发布版本建议采用 `v主版本.次版本.修订号`，分别对应破坏兼容、向后兼容功能和兼容修复。发布记录列出提交、兼容性、数据版本及已知问题。创建发布标签与上线按实际授权执行。
5. 已共享改动优先用独立的反向提交恢复并重跑相关测试。历史改写、生产回退或不可逆数据操作走[专项授权](human-approval.md)。代码回退不会自动撤销已发布的业务事件。

## 提交前自查

- [ ] 已确认基线和目标、暂存差异与实际任务一致，无无关的全库格式化。
- [ ] 无本机配置、凭据、数据文件、生成日志、真实申请样本和聊天原文。
- [ ] 相关测试及文档随变更更新，审批、例外和恢复步骤可追溯。
- [ ] 紧急修复仍保留最小复现、授权、验证与后续补测安排。
