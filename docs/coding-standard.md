# Python 编码规范

[贡献指南](../CONTRIBUTING.md) · [人类可维护性](human-maintainability.md) · [日志与异常](logging-standard.md)

以 PEP 8 的命名和可读性约定为基础，沿用 Python 3.10 至 3.12 的项目兼容目标。示例与回归以实际使用的解释器版本为准。改变支持范围或引入新运行时依赖需先评审。

## 代码写给下一位维护者

| 项目 | 做法 | 反例 |
| --- | --- | --- |
| 名称 | 模块、函数、变量用 `snake_case`，类用 `PascalCase`，常量用 `UPPER_SNAKE_CASE` | `doIt(x, y)` 混合批复、持久化和格式化 |
| 排版 | 4 空格，建议每行 100 字符。标准库、第三方、本项目分组导入 | 修改一行逻辑时重排无关文件 |
| 类型 | 公共函数标注参数和返回值。跨模块优先 Pydantic 模型、枚举和已定义的 TypedDict | 用无约束 `dict` 传递多个互斥状态 |
| 注释 | 说明业务原因、单位、边界、异常和副作用，输出模型注明生产者与消费者 | 逐行翻译赋值语句 |
| 配置 | 环境参数从 [settings.py](../credit_risk_system/config/settings.py) 读取，策略引用 [risk_strategy.py](../credit_risk_system/config/risk_strategy.py) | 在路由、提示词、前端各写一份审批阈值 |

区分缺失、零、空集合和明确拒绝。不要把必需证据的缺失默认为安全值。金额和比率的精度规则见[数据库规范](database-standard.md)。复杂度指标与例外条件统一见[可维护性规范](human-maintainability.md)。

## 用显式状态消除歧义

在工作流中，处理结束与审批通过是两个独立概念。下面的示例只判断是否应结束状态轮询。

```python
from credit_risk_system.agents.resume.state import ApplicationStatus


def should_stop_polling(status: ApplicationStatus) -> bool:
    """在任务终态停止轮询，审批结论由调用方另外读取。"""
    return status in {
        ApplicationStatus.COMPLETED,
        ApplicationStatus.FAILED,
        ApplicationStatus.TIMEOUT,
    }


assert should_stop_polling(ApplicationStatus.FAILED)
assert not should_stop_polling(ApplicationStatus.PROCESSING)
```

反例是 `approved = status == "COMPLETED"`。已完成的任务也可能需要补件或人工复核。

## 并发与错误边界

- FastAPI 异步路由中，阻塞型 SDK 使用[现有受控调用](../credit_risk_system/core/async_utils.py)或已有同步依赖。模型调用复用现有并发限制。禁止为每笔申请创建独立线程池。
- 锁只覆盖所需状态变化。避免持有数据库写锁等待远程调用。记录锁的作用域，不能用进程内锁承诺跨实例互斥。
- 只捕获能处理的具体异常。转换异常时保留原因并过滤对外信息。取消信号应能传播，释放订阅和资源放在 `finally` 或上下文管理器中。
- 模块导入时避免引入新的远程调用或不可逆写入。修改旧导入路径前检查[兼容层](../credit_risk_system/models/risk.py)和所有调用方。

## 评审清单

- [ ] 公开接口类型与运行行为一致，缺失、异常、空输入与边界有可重复测试。
- [ ] 纯计算与外部访问可分别验证，名称和单位能独立理解。
- [ ] 可通过 `python -m compileall -q credit_risk_system server.py main.py` 做语法检查，再运行[相应测试](testing-standard.md)。
- [ ] 按[质量检查指南](quality-gates.md)运行 Ruff、格式检查和 MyPy。现有文件发生改动时清理关联问题，不夹带全库格式化。
