# 前端开发规范

[贡献指南](../CONTRIBUTING.md) · [前端源码](../frontend/) · [接口契约](api-standard.md)

继续使用同源静态 HTML、CSS 和原生 JavaScript。更换框架、引入构建链或改变登录存储方式需先说明成本和兼容性，按 L3 评审。

## 从哪里改

| 功能 | 修改入口 | 保持的约定 |
| --- | --- | --- |
| 页面外壳 | [nav.js](../frontend/nav.js)、[style.css](../frontend/style.css) | 公共导航、主题变量、焦点样式及窄屏布局统一管理 |
| 登录与会话 | [auth.js](../frontend/auth.js)、[account.js](../frontend/account.js) | 统一身份恢复、受保护请求、退出及账号切换 |
| 监控 | [app.js](../frontend/app.js) | 列表轮询和 SSE 配合，切换申请时释放旧连接 |
| 申请与助手 | [submit.js](../frontend/submit.js)、[chat.js](../frontend/chat.js) | 表单校验、避免重复提交、按用户隔离对话标识 |

## 交互约束

1. 页面采用成对的业务名 HTML 和 JS。受保护页面沿用 `auth-pending`、`data-permission` 和 `credit-ready`，先恢复身份再初始化。组件可见性按 `Auth.can` 判断，最终权限由后端校验。
2. 受保护 API 走 `Auth.request`。续期逻辑由公共模块处理。禁止各页面复制刷新逻辑、在 URL 中携带令牌、将令牌写入持久化浏览器存储。流式请求使用可传授权头的请求方式。
3. 每个异步操作都要定义加载、成功、空结果、拒绝、网络失败和恢复路径。超时后优先核对受理状态。切换对象时取消旧请求或丢弃过时响应，防止跨页面和跨账号回填。
4. 输入校验需同时覆盖客户端提示和服务端拒绝。标签关联输入，错误能聚焦或由辅助技术读出。支持键盘操作、窄屏和长中文文本，状态同时使用文字与颜色。
5. 客户资料按授权最小显示。文本优先用 `textContent`，富文本先转义并限制允许的标签与导航目标。禁止把模型回答、错误文案或申请人输入直接拼入 HTML。

## 只显示服务端允许的状态

```javascript
async function showStatus(element, applicationId) {
  const path = "/api/v1/applications/" + encodeURIComponent(applicationId);
  element.textContent = "正在查询申请进度…";
  try {
    const response = await Auth.request(path);
    if (!response.ok) {
      element.textContent = response.status === 404 ? "找不到可见申请" : "当前无法查询";
      return;
    }
    element.textContent = (await response.json()).status;
  } catch {
    element.textContent = "网络连接中断，请稍后重试";
  }
}
```

这是单次查询片段。可切换对象的界面还要跟踪请求版本。反例是把其他账号的列表保留在浏览器中，仅靠隐藏卡片实现隔离。

## 验收清单

- [ ] 申请人、审计员、管理员分别检查导航、直达页面、接口拒绝和敏感字段。
- [ ] 验证 401 续期、403 不循环刷新、注销后返回历史页及多个标签页切换。
- [ ] 验证慢请求、重复点击、空列表、SSE 中断、键盘操作和移动端布局。
- [ ] 记录浏览器和窗口尺寸。已执行语法检查与已实际打开页面分别说明。
