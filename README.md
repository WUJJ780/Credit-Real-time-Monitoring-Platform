# 信贷自动风控多 Agent 系统（Credit Risk Workbench）

面向零售信贷业务的 **LangGraph 多 Agent 协作风控工作台**。使用虚构案例演示进件审核、反欺诈、信用评估、审批决策、合规审计与贷后管理。

> [系统架构](docs/architecture.md) · [开发规范总入口](CONTRIBUTING.md) · [提交与 CI 检查](docs/quality-gates.md) · [AI 开发指引](AGENTS.md) · [账号与权限](docs/authentication.md)
>
> 提交变更前，按[人工确认规范](docs/human-approval.md)判断授权范围，用[可维护性标准](docs/human-maintainability.md)核对接手条件。重大选择查[决策记录](docs/adr/README.md)，开发、评审和交接使用[模板](docs/templates/README.md)。

当前是单进程异步应用，可选外部数据服务支持模拟路径。下文性能数据对应演示场景。判断环境能力时，请核实实际配置、持久化结果及[已知限制](docs/architecture.md)。

---

## 一、项目介绍

### 解决什么问题

| 痛点 | 本系统的解法 |
|---|---|
| 人工审批效率低 | 7 个专职 Agent 流水线协作，提交后秒级出决策 |
| 规则覆盖不全、标准不一 | 规则引擎 + 策略配置中心，阈值集中管理、口径统一 |
| AI 决策不可解释、不敢上线 | 模型、规则及默认策略分层执行，结合理由链和审计事件复核 |
| 合规追溯困难 | 按运行路径核对上下文事件、CLI 输出、消息总线与 MinIO，见[日志与审计](docs/logging-standard.md) |
| 多源数据孤岛 | 统一数据能力层（MySQL/Kafka/Neo4j/Milvus/MinIO/Doris），未接入自动 Mock 降级 |

### 核心特性

1. **7 Agent 风控流水线**：风控中台（总调度）+ 进件审核 + 反欺诈 + 信用评估 + 审批决策 + 合规审计 + 贷后管理，Agent 之间只传 Pydantic 结构化数据（`agents/resume/state.py`）
2. **三层兜底决策**。岗位依次尝试 LLM 推理、规则引擎和默认策略，需额外验证证据采集与[合规降级后的最终决定](docs/agent-standard.md)
3. **高并发异步架构**：LangGraph 同步/异步双图、LLM 原生异步、阻塞 SDK 线程池卸载、信号量限流、单笔超时熔断、SSE 实时进度（实测 50 并发约 45-60 笔/秒）
4. **可视化演示前端**（零依赖静态页）：实时监控台（KPI/决策分布/环节进度条/审计时间线）、申请单在线填写页、**问答 RAG 智能助手**（产品/利率/申请引导/进度查询/**补件多轮闭环**）
5. **知识库与规则维护**　[策略配置](credit_risk_system/config/risk_strategy.py)变更后复核规则、提示词及审批结果。修改 `knowledge/` 下的 Markdown 文件后重新加载并[验证检索结果](docs/rag-standard.md)
6. **风控功能**　黑名单/多头/设备风险/团伙图谱（Neo4j）/相似欺诈案件（Milvus）/信用评分卡/利率定价（LPR+等级加点）/合规检查（演示利率阈值、资金用途、授权）

### 技术栈

Python 3.12 · LangGraph · LangChain · OpenAI 兼容 LLM（DeepSeek/Qwen 等）· Pydantic v2 · FastAPI · asyncio · MySQL/Kafka/Neo4j/Milvus/MinIO/Doris（可选，Mock 降级）

### 项目结构

```
credit_risk_system/
├── auth/                    # 账号、角色授权、登录会话与令牌轮换
├── agents/                  # 风控Agent群（base_agent + 6岗位 + 中台 + 问答RAGAgent）
│   └── resume/              # 统一状态定义(state.py) + 提示词库(prompts.py)
├── core/                    # 编排器/规则引擎/评分卡/图谱/数据层/RAG知识库/异步流水线…
├── models/                  # 业务模型（loan）与状态兼容层（risk）
└── config/                  # risk_strategy.py 策略配置中心 + settings.py
frontend/                    # 演示前端（监控台/申请单填写/智能助手，统一侧边导航）
knowledge/                   # RAG 知识库（产品/利率/申请条件/补件/FAQ）
main.py                      # CLI 演示入口
server.py                    # FastAPI 异步服务入口
scripts/load_test.py         # 高并发压测脚本
.claude/skills/              # 5 个信贷业务技能（新增Agent/规则/策略/决策解读/合规审查）
docker-compose.yml           # 真实数据基础设施（可选）
```

---

## 二、安装方式

### 1. 环境要求

- Python 3.10 ~ 3.12（实测 3.12.4）
- Windows / Linux / macOS
- （可选）Docker —— 仅启用真实数据基础设施时需要

### 2. 安装依赖

在仓库根目录打开 Windows PowerShell。Linux 与 macOS 对应命令见[贡献指南](CONTRIBUTING.md)。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

### 3. 可选配置

**可选模型**　离线演示保留未配置状态即可。启用外部模型前，先按[安全规范](docs/security-standard.md)确认服务商、费用和允许发送的数据。以下仅说明 `.env.local` 的配置名称，真实密钥不得提交。

```ini
LLM_API_KEY=                             # 仅在获授权环境配置
LLM_BASE_URL=https://api.deepseek.com     # 默认 DeepSeek
LLM_MODEL=deepseek-chat
```

**可选数据服务**　仅在隔离环境按[部署说明](docs/deployment-standard.md)检查演示凭据、端口、挂载与容量后启动。

```bash
docker compose up -d
# 然后在 .env.local 打开对应开关，如 MYSQL_ENABLED=true
# 使用前确认各适配器是否实际连接以及有无模拟降级
```

**调整并发与端口**（`.env.local`）：`ASYNC_MAX_APPLICATIONS`（并发上限）、`LLM_MAX_CONCURRENCY`、`PIPELINE_TIMEOUT_SECONDS`、`SERVER_PORT`（默认 8000）等。

---

## 三、使用方法

### 1. CLI 演示（最快上手）

```powershell
.\.venv\Scripts\python.exe main.py                  # 串行运行 5 个演示案例
.\.venv\Scripts\python.exe main.py --case fraud     # 指定案例: normal/fraud/review/supplement/compliance
.\.venv\Scripts\python.exe main.py --concurrent     # 高并发异步模式（全部案例并发处理）
```

以下是五个离线演示案例的预期结果。同步 CLI 将决定与审计事件写入 `output/<申请单号>_decision.json`，并发模式查看终端汇总。常规案例不覆盖所有异常路径，参见[合规故障复核](docs/adr/baseline.md)。

| 案例 | 场景 | 预期决策 |
|---|---|---|
| normal | 优质客户 | ✅ APPROVED（额度15万，年化5.95%） |
| fraud | 黑名单+多头+模拟器+团伙 | ❌ REJECTED |
| review | 多头+新设备+负债高 | ⏸ MANUAL_REVIEW |
| supplement | 缺收入证明 | 📋 SUPPLEMENT |
| compliance | 用途=股票投资 | ❌ REJECTED（合规一票否决） |

### 2. 启动服务（API + 可视化前端）

首次启动先初始化管理员并按提示设置密码。初始化只执行一次，没有默认密码。后续直接启动服务。默认监听本机，当前风控队列和助手上下文使用单进程内存。

```powershell
.\.venv\Scripts\python.exe -m credit_risk_system.auth init admin
.\.venv\Scripts\python.exe server.py
```

打开 [登录页](http://127.0.0.1:8000/login)，登录后点右上角用户名进入「账号与安全」。管理员可以创建申请人、风控人员和只读审计员账号。详见[权限矩阵、令牌生命周期和部署说明](docs/authentication.md)。

| 页面 | 地址 | 功能 |
|---|---|---|
| 🖥 实时监控台 | http://127.0.0.1:8000 | 受理演示案例/批量模拟高并发、KPI/决策分布、申请卡片（环节进度条实时推进 + 审计时间线） |
| 📝 申请单填写 | http://127.0.0.1:8000/submit | 完整申请表单（勾选「使用演示身份」可体验审批通过全流程），提交后自动跳转监控台聚焦跟踪 |
| 💬 智能助手 | http://127.0.0.1:8000/chat | 多轮对话：产品介绍（RAG）、利率查询、申请引导、进度查询、**补件办理闭环** |
| 📖 API 文档 | http://127.0.0.1:8000/docs | Swagger 在线调试全部接口 |

### 3. API 接口速查

先调用 `POST /api/v1/auth/login` 登录。下列业务接口和 SSE 均需使用 `Authorization: Bearer <access_token>`。健康检查公开。申请人只能查询本人数据，内部风控字段按角色返回。

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/applications` | 受理申请（202 立即返回，后台异步处理，去重范围见[接口规范](docs/api-standard.md)） |
| POST | `/api/v1/applications/batch` | 批量受理 |
| POST | `/api/v1/applications/{id}/supplement` | 补件重新受理（SUPPLEMENT 终态可用） |
| POST | `/api/v1/demo?cases=all&times=N` | 批量受理演示案例（times>1 生成变体模拟高并发） |
| GET | `/api/v1/applications/{id}` | 查询状态/最终决策/反欺诈信号/审计事件链 |
| GET | `/api/v1/applications/{id}/events` | SSE 实时进度推送 |
| GET | `/api/v1/applications` | 列表最近受理的申请 |
| POST | `/api/v1/chat` | 智能助手对话（多轮，session_id 保持上下文） |
| GET | `/api/v1/chat/history/{session_id}` | 会话历史（刷新恢复对话） |
| GET | `/api/v1/stats` | 吞吐/耗时分位统计 |
| GET | `/healthz` | 健康检查与决策模式 |

### 4. 高并发压测

仅在授权的测试环境运行。压测脚本从当前进程的 `CREDIT_ACCESS_TOKEN` 环境变量读取风控人员或管理员的短期访问令牌。也可以在已登录的监控台使用批量模拟功能。

```powershell
$cred = Get-Credential -Message "请输入风控测试账号"
$body = @{ username = $cred.UserName; password = $cred.GetNetworkCredential().Password } | ConvertTo-Json
$authUrl = "http://127.0.0.1:8000/api/v1/auth"
$login = Invoke-RestMethod -Method Post -Uri "$authUrl/login" -ContentType "application/json" -Body ([Text.Encoding]::UTF8.GetBytes($body))
$env:CREDIT_ACCESS_TOKEN = $login.access_token
try {
    .\.venv\Scripts\python.exe scripts/load_test.py --concurrency 50 --requests 200
} finally {
    Remove-Item Env:CREDIT_ACCESS_TOKEN
    Invoke-RestMethod -Method Post -Uri "$authUrl/logout" -Headers @{ Authorization = "Bearer $($login.access_token)" }
    Remove-Variable cred, body, login
}
```

压测以演示案例为模板批量生成申请，同一模板共享手机号会触发图谱关联检测，决策可能转人工复核。

### 5. 技能化工作流（Claude Code 会话内）

项目保留五个业务工作流。进入对应指南前先核实当前授权和数据范围。

- [新增风控岗位](.claude/skills/add-risk-agent/SKILL.md)与[新增风控规则](.claude/skills/add-risk-rule/SKILL.md)
- [策略迭代](.claude/skills/adjust-risk-strategy/SKILL.md)与[合规审查](.claude/skills/credit-compliance-review/SKILL.md)
- [决策解读](.claude/skills/decision-explain/SKILL.md)

---

**合规提示**　项目使用虚构演示数据。内置定价、授权、用途和审计检查是项目示例。用于真实业务前，由有权的业务、法务和合规人员核实适用要求、数据授权、实际控制效果及上线条件。
