# CSMP 前端（FE01）

基于 Vue 3 + Vite + Vue Router + Pinia + Axios + Element Plus 的独立前端，当前包含认证、强制改密、业务布局、汽车项目与单车项目。

## 环境

- Node.js 24 / npm 11
- 后端提供 `/api` JSON 接口
- 使用 npm，不使用 pnpm

## 安装与开发

```bash
npm install
npm run dev
```

开发服务器将 `/api` 代理到 `VITE_API_PROXY_TARGET`，未配置时使用本机 CSMP 后端端口。复制 `.env.example` 为 `.env.local` 可覆盖本地配置；`.env.local` 不提交 Git。

环境变量：

- `VITE_API_BASE_URL`：前端请求基础路径，默认 `/api`；生产分域部署时可配置完整 API 域名。
- `VITE_API_PROXY_TARGET`：仅 Vite 开发代理使用，默认 `http://localhost:8000`。

## 质量检查与构建

```bash
npm run lint
npm run test
npm run build
npm run preview
```

构建产物在 `dist/`。`node_modules/`、`dist/` 和 `.env.local` 均不提交。

## 生产部署

使用 Nginx 或其他静态站点服务托管 `dist/`，history 路由需回退到 `index.html`：

```nginx
location / {
    try_files $uri $uri/ /index.html;
}
```

`/api` 由反向代理转发到 CSMP 后端；前后端分域时配置后端 `CSMP_CORS_ORIGINS`，并设置 `VITE_API_BASE_URL`。

## 本批路由

- `/login`：登录，独立页面。
- `/change-password`：修改密码，独立页面；待改密账号只能访问本页和登出。
- `/car-projects`：汽车项目。
- `/bike-projects`：单车项目。

项目列表与导出仅使用需求规定的筛选、搜索、排序和分页参数。项目下拉使用 `/api/{car|bike}-projects/options/`，负责人下拉使用 `/api/users/options/`。
