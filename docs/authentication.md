# 账号、权限与会话管理

[贡献指南](../CONTRIBUTING.md) · [安全规范](security-standard.md) · [接口规范](api-standard.md) · [测试矩阵](testing-standard.md) · [发布与恢复](deployment-standard.md)

本页记录当前认证实现与运维命令。拟更改角色范围、身份协议或令牌生命周期时，先核对[人工确认要求](human-approval.md)与已批准范围。

工作台使用本地账号和服务端会话。首次使用先创建管理员，随后登录网页，在右上角点用户名进入「账号与安全」。系统没有内置账号、通用密码或公开注册接口。

## Windows 11 快速启动

在仓库根目录打开 PowerShell。以下命令假定已安装 Python 3.12。已有虚拟环境可跳过第一行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m credit_risk_system.auth init admin
.\.venv\Scripts\python.exe server.py
```

初始化时按提示输入两次 12～128 位密码。用户名为 3～64 个英文字母、数字、下划线、点或短横线，首字符不能是点或短横线。用户名统一转小写。后续启动只运行最后一行。Linux 和 macOS 将解释器路径替换成 `.venv/bin/python`。

浏览器打开 [本机登录页](http://127.0.0.1:8000/login)。管理员可以在 [账号与安全](http://127.0.0.1:8000/account) 创建账号、调整角色、启用或停用其他人，也可以在可信主机上运行以下命令创建测试账号。

```powershell
.\.venv\Scripts\python.exe -m credit_risk_system.auth add alice --role applicant
.\.venv\Scripts\python.exe -m credit_risk_system.auth add staff --role analyst
.\.venv\Scripts\python.exe -m credit_risk_system.auth add audit --role auditor
```

请通过安全渠道交付初始密码，并让使用者登录后自行改密。管理员不能通过网页修改自己的角色或状态。

## 权限矩阵

| 功能 | 申请人 applicant | 风控人员 analyst | 审计员 auditor | 管理员 admin |
| --- | --- | --- | --- | --- |
| 提交单笔申请 | 可以 | 可以 | 禁止 | 可以 |
| 列表、详情、SSE | 本人 | 全部 | 全部 | 全部 |
| 反欺诈信号、内部理由、审计链 | 隐藏 | 可见 | 可见 | 可见 |
| 补件、智能助手查单及历史 | 本人 | 本人 | 禁止 | 本人 |
| 批量受理、生成演示案例 | 禁止 | 可以 | 禁止 | 可以 |
| 全局统计 | 禁止 | 可以 | 可以 | 可以 |
| 其他账号管理 | 禁止 | 禁止 | 禁止 | 可以 |
| 修改本人密码、查看与撤销本人会话 | 可以 | 可以 | 可以 | 可以 |

所有权以提交申请时的登录账号为准。表单内的申请人编号属于业务字段。列表先按归属筛选，再计数和截取。批量受理在一个数据库事务内预留全部申请单号，发生归属冲突就整体回滚。单号对不同账号按大小写不敏感比较。同一账号重复提交已跟踪的单号只返回原记录。只有处于 SUPPLEMENT 终态的申请允许重新受理。

演示案例单号会带账号后缀，向助手查单时请从监控台复制完整单号。助手按账号和对话 ID 共同保存历史及待办状态，补件确认时再次核对归属和当前决策。内部审查权限仅用于业务查询接口，助手始终按本人范围办理。

## 请求与会话

1. 向 `POST /api/v1/auth/login` 发送 JSON 字段 `username` 和 `password`。密码用 Argon2id 校验。登录和改密的密码校验共用 5 分钟限流窗口，同一账号最多 5 次失败或进行中的尝试，同一来源最多 25 次。
2. 登录返回 `access_token`、`token_type`、`expires_in` 和 `user`。业务请求使用 `Authorization: Bearer <access_token>`。访问令牌由 Ed25519 签名，最长有效 10 分钟。服务端校验算法、签发者、受众、有效期、用途和会话，按数据库中的最新账号状态与角色授权。SSE 每次发出事件前重新验证，空闲时每 10 秒复查。
3. 随机刷新凭据通过 `HttpOnly`、`SameSite=Strict` Cookie 下发，路径限于 `/api/v1/auth/refresh`，使用 HTTPS 时同时设置 `Secure`。数据库只保存 SHA-256 摘要。浏览器页面仅在内存保存访问令牌，持久化的对话 ID 只用于定位对话。
4. 刷新时向 `POST /api/v1/auth/refresh` 发送 Cookie 和 `X-Credit-Refresh: 1`。浏览器请求需同源。已知会话时附加 `X-Credit-Session`，值为上次响应中的 `user.session_id`。每次轮换都会消耗原刷新凭据。此前签发的访问令牌可用到自身过期或会话撤销。连续 7 天未刷新或自登录起满 30 天，均需重新登录。
5. 使用过的刷新凭据再次出现时，服务端撤销该次登录下的全部令牌，保留其他登录会话。前端合并同页并发刷新，并在支持 Web Locks 的浏览器中跨标签页串行刷新。自建客户端应串行更新 Cookie，刷新结果不确定时请重新登录。
6. 修改密码、调整角色或停用账号会撤销该账号的所有会话。注销可只撤销当前会话，也可注销所有设备。已过期和已撤销的会话在后续成功登录时清理，刷新摘要随之删除。

### 接口索引

以下各路径统一加前缀 `/api/v1/auth`。除了登录、刷新，其余接口均需要有效的 Bearer 令牌。

| 方法与路径 | 操作 |
| --- | --- |
| POST /login、POST /refresh | 认证、轮换令牌 |
| GET /me | 返回账号、角色、权限和当前会话 ID |
| GET /sessions、DELETE /sessions/{sid} | 本人活跃会话及撤销指定会话 |
| POST /logout、POST /logout-all | 注销当前会话或全部会话 |
| POST /change-password | 传入 old_password、new_password |
| GET /users、POST /users | 管理员列出账号或提交 username、password、role 创建账号 |
| PATCH /users/{uid} | 管理员更新 role 或 active |

401 表示需要登录或续期，403 表示无操作权限或请求来源不符，404 表示未找到可见资源，409 表示单号、账号或当前操作状态冲突，422 表示输入不合法，429 表示触发限流。前端收到 401 仅尝试续期并重发一次。

### 用 Python 验证登录和刷新

在已安装依赖的环境中运行。示例不打印密码、Cookie 或访问令牌。

```python
from getpass import getpass
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as client:
    login = client.post("/api/v1/auth/login", json={
        "username": input("用户名 "), "password": getpass("密码 "),
    })
    login.raise_for_status()
    refresh = client.post("/api/v1/auth/refresh", headers={
        "X-Credit-Refresh": "1", "X-Credit-Session": login.json()["user"]["session_id"],
    })
    refresh.raise_for_status()
    headers = {"Authorization": "Bearer " + refresh.json()["access_token"]}
    result = client.get("/api/v1/applications", headers=headers)
    result.raise_for_status()
    print("可见申请数", result.json()["total"])
    client.post("/api/v1/auth/logout", headers=headers).raise_for_status()
```

## 部署和维护

- 默认仅监听本机。远程访问请使用 HTTPS，并在反向代理保留原始 Host，正确转发协议，只信任受控代理的转发头。登录与刷新仅对回环主机名允许 HTTP。网页静态文件、健康检查和 API 文档公开，业务数据需要登录。外网部署时请在网关限制文档访问、请求大小和请求频率。
- 默认目录为项目根目录下的 `.data/auth`。可在初始化前用 `AUTH_DIR` 指向受限的持久目录。服务和 CLI 必须使用相同目录。用系统权限限制 `signing.key` 和 `auth.sqlite3` 只允许服务账号和受信任的维护人员访问，避免放在静态文件目录，禁止提交到 Git。密钥缺失会阻止服务启动。备份与恢复时保留账号、归属和密钥的一致性。
- 如需更换签名密钥，先停止所有服务进程，备份受保护的数据目录，执行 `python -m credit_risk_system.auth rotate-key`，再启动服务。该命令保留账号和单号归属，撤销全部登录。不要同时运行多个维护命令。
- 账号、会话和单号归属持久化到 SQLite。风控任务、可查询结果、SSE 事件与助手历史沿用进程内存，重启后不自动恢复。当前使用单个 worker。多实例部署需先把这些进程内状态迁移到共享存储与消息系统。已有的历史审批件如需展示，应先核验其账号归属。
- 该模块提供工作台账号认证。贷款申请人的实名核验、影像真实性验证和企业 SSO/MFA 需结合实际业务另行接入。离线示例采用模拟数据。启用外部模型前应确认对话与业务数据的发送范围。

## 回归验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试使用临时数据库和密钥，覆盖角色限制、账号隔离、刷新轮换与重放、并发刷新、密钥更换、SSE 中途撤销、补件、会话和批量归属。浏览器可用两个隔离的浏览器配置分别登录申请人和审计员，核对同一申请的不同视图。

相关设计参考 [RFC 9700 §4.14](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.14)、[RFC 8725](https://www.rfc-editor.org/rfc/rfc8725.html)、[OWASP 密码存储](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)及[授权检查](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)。
