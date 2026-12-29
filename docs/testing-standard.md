# 测试与功能验收规范

[贡献指南](../CONTRIBUTING.md) · [测试报告模板](templates/test-report.md) · [现有测试](../tests/test_auth.py)

## 快速执行

在仓库根目录使用已安装依赖的 Python 3.12 虚拟环境。请在隔离工作副本运行，确认外部连接、模型、OCR 和 MCP 均未通过环境或本地配置启用。CLI 会写本地日志和演示输出。测试不得覆盖真实数据。

```bash
python -m pip check
python -m unittest discover -s tests -v
python main.py
python main.py --concurrent
```

Windows 未激活环境时用 `.\.venv\Scripts\python.exe` 代替 `python`。首个命令检查依赖，第二个命令发现并执行 unittest，后两个命令运行演示。命令退出码为零仍需检查用例总数及每个案例的实际决定。不要将空测试集或“受理成功”计为通过。

### 离线案例的可重复核对

[README](../README.md) 是五个演示预期的维护入口。以下脚本用于仓库根目录离线复核，内含本版的决定快照。策略变动时须先由授权人确认预期变化，再同步维护文档与断言。

```python
import re
import subprocess
import sys

expected = {
    "normal": "APPROVED",
    "fraud": "REJECTED",
    "review": "MANUAL_REVIEW",
    "supplement": "SUPPLEMENT",
    "compliance": "REJECTED",
}
for options in ([], ["--concurrent"]):
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "main.py", *options],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    rows = re.findall(r"^\s*([a-z]+)\s+->\s+([A-Z_]+)\s*$", run.stdout, re.MULTILINE)
    if len(rows) != len(expected) or dict(rows) != expected:
        raise AssertionError((options, rows))
    print(options or ["sync"], len(rows), "cases matched")
```

这个例子只核对最终决定。额度、利率、理由、审计与真实基础设施连通性须单独验证。演示案例只能覆盖部分路径。

## 按变更选测试

| 变更 | 最小验证 | 追加验证条件 |
| --- | --- | --- |
| 纯文档 | 相对链接、命令前提、示例、实际差异 | 提供可运行片段时在隔离环境执行，注明未执行环境 |
| 函数或计算规则 | 单元测试覆盖正常、边界、缺失、非法和异常 | 业务阈值变更检查前后分布和旧样本 |
| Agent 与图 | 证据、模型成功及降级、规则失败、双图五案例 | 路由变动增加跳过路径、终态和审计断言 |
| API、身份和权限 | 登录及撤销、本人和非本人、只读角色、过期、字段过滤 | 涉及令牌或写入时加并发、重放及幂等 |
| 浏览器端到端 | 登录、提交、查询、补件或退出，验证错误提示 | 涉及续期时测试多标签页及过期后的重试次数 |
| RAG 与模型 | 冻结知识版本，检查依据、拒答、隔离和输出结构 | 模型或检索变化按[评估表](rag-standard.md)比较基线与候选 |
| 数据库、队列及外部服务 | 模拟失败、超时和恢复，检查副作用 | 声称真实集成时必须另附受控测试实例的结果 |
| 性能或分布式 | 记录硬件、样本、负载、吞吐、P95/P99 和错误率 | 增加重启、接管、重复投递、对账与依赖故障演练 |

## 编写回归测试

沿用 `unittest`，文件命名 `tests/test_<domain>.py`，方法使用 `test_<condition>_<expected>`。独立准备与清理数据，固定时钟或模型输出等不确定性。先验证失败时能捕获旧问题，再检查修复后的正向与反向结果。不要断言真实令牌或依赖用例执行顺序。

例如，让两个不同账号使用同一对话 ID，各自只能看到本人历史。再验证申请人读取本人申请时也看不到内部评分。反例是只断言返回 200。

## 验收清单与目标

- [ ] 报告提交或工作树、环境、命令、执行总数、失败、跳过、未执行与原因。说明模拟和真实依赖的边界。
- [ ] 关键授权和核心规则按场景逐项验收，列出覆盖的分支。行覆盖率无法代替业务结论检查。
- [ ] 已有相关回归全部通过，失败附复现与影响，高风险缺陷未关闭前停止相关发布。
- [ ] 新增核心与普通业务代码的行覆盖率建议目标分别为 90% 和 80%。先测基线并确定统计范围，再单独评审是否强制。未测量时写明未测量。
