# 开发检查与主分支保护

[贡献指南](../CONTRIBUTING.md) · [决策与取舍](adr/0002-quality-gates.md) · [验收矩阵](testing-standard.md)

## 本地接入

在仓库根目录使用 Python 3.12。开发环境安装 [requirements-dev.txt](../requirements-dev.txt)，其中已包含运行依赖。使用已有虚拟环境可以跳过创建步骤。团队成员每次新克隆后需要在自己的副本安装一次 Git 钩子，提交时保持虚拟环境在 PATH 中。

Windows PowerShell 可直接为当前终端设置解释器路径。

```powershell
py -3.12 -m venv .venv
$env:Path = "$PWD\.venv\Scripts;$env:Path"
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pre_commit install
python -m pre_commit run --all-files --verbose
```

Linux 和 macOS 使用以下命令。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pre_commit install
python -m pre_commit run --all-files --verbose
```

[提交钩子](../.pre-commit-config.yaml)执行全项目静态检查，只报告问题，不重写文件。第一次 MyPy 扫描需要构建缓存。若提示找不到工具，先检查 `python -m pip check` 和当前解释器路径。已有项目自定义钩子时先核实兼容性，避免覆盖他人的设置。

## 一次提交会经过哪些检查

| 入口 | 检查内容 | 失败时首先查看 |
| --- | --- | --- |
| `python scripts/quality.py lint` | Ruff E4、E7、E9 和 F | 文件、行号、规则及错误原因 |
| `python scripts/quality.py format` | Ruff Format 只读检查 | 对目标文件执行 `python -m ruff format --diff 路径` |
| `python scripts/quality.py types` | MyPy 扫描 Python 3.12 目标，检查无注解函数体和无效忽略 | 生产者返回值、调用处空值和类型声明 |
| PR 与 main 工作流 | 以上三项、依赖兼容、Python 编译、前端脚本语法、离线测试、覆盖率 | [工作流](../.github/workflows/quality.yml)中的首个失败步骤 |

检查规则见 [pyproject.toml](../pyproject.toml)。需要重现 CI 中的 Python 测试时，在无真实服务连接的干净副本运行以下命令。前端语法检查使用 Node.js 24。

```bash
python -m compileall -q credit_risk_system server.py main.py scripts tests
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
node --test tests/frontend.test.js
```

验收包括[认证回归](../tests/test_auth.py)、[检查器的反例测试](../tests/test_quality.py)、[两种 CLI 的五个决定](../tests/test_demo_decisions.py)、[历史缺陷回归](../tests/test_legacy_quality.py)和[前端安全渲染测试](../tests/frontend.test.js)。CLI 子进程在临时副本中只使用虚构样本。反例验证了新文件、源文件变化、诊断变化和工具异常的处理。覆盖率按服务、入口及业务包的语句和分支统计，未合并 CLI 子进程的运行数据。CI 暂不按百分比阻断合并。

## 处理历史问题

[基线文件](../.quality-baseline.json)按检查种类和相对路径存储源码与诊断的摘要。换行符统一后再比较。摘要不含绝对目录。初始记录来自 `5695b0d`，包含 45 条 Ruff 提示、41 个待格式化文件和 84 条 MyPy 错误。本轮[历史代码整改](quality-review.md)后，三类历史例外均已清零。运行 `python -m ruff check .`、`python -m ruff format --check .`、`python -m mypy .` 应全部通过。

- 文件与诊断均未改变时，[检查器](../scripts/quality.py)会报告保留的问题数。文件一旦修改，必须处理该文件对应检查的所有问题。其他文件引起的类型诊断变化同样需要复核。
- 修正后删除基线中相应的路径记录，再执行全部钩子。后续 PR 在 CI 中只能删除旧记录。禁止重新计算摘要来放行新错误、全局忽略诊断或修改错误预期来获得通过。
- 例如，修改旧模块后只剩一个无用导入且程序可运行，提交仍会失败。删除无用导入、复核导入副作用、完成该文件的格式和类型检查，再提交修复及基线删减。

## 仓库端执行与核验

[工作流](../.github/workflows/quality.yml)在面向 `main` 的 PR、推送到 `main` 和手动触发时执行。工作流仅请求读取仓库内容的权限，不需要生产密钥。每次提交按最新运行的 SHA 核对 `quality` 结果。测试通过不会替代[人工决策](human-approval.md)。

[main-ruleset.json](../.github/main-ruleset.json)描述 GitHub.com 上的目标配置。提交文件本身不会开启远端保护。获得授权的维护者在首次 PR 的 `quality` 通过并合入后，在仓库 Settings → Rules → Rulesets 核对并应用。已有同名或重叠规则时先比较，保留已有的更严格要求，避免重复创建。

- 仅针对 `refs/heads/main`，状态 Active，不设置绕过主体，禁止强推及删除。
- 要求通过 PR，强制审批人数为零。保留人工决策流程，单人项目无需等待第二个账号。
- 必需的 `quality` 来自 GitHub Actions，要求分支与目标基线保持最新。变更检查名称前遵循 [ADR 0002](adr/0002-quality-gates.md) 中的切换流程。
- 启用后从仓库设置或实际生效规则读回目标、状态、检查来源与审批人数。只看到 PR 绿色结果不能证明分支保护已开启。不要用真实强推或删除验证保护。
