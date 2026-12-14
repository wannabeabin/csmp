# CSMP 前端

基于 Vue 3 + Vite + Vue Router + Pinia + Axios + Element Plus 的独立前端。当前包含认证、强制改密、业务布局，以及项目、合同、结算、投入、项目文件、杂项、往来单位、类型字典、到期预警、用户管理、密码重置、操作日志与个人设置。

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

## 当前路由

- `/login`：登录，独立页面。
- `/password-reset`：忘记密码，公开页面。
- `/change-password`：修改密码，独立页面；待改密账号只能访问本页和登出。
- `/car-projects`、`/bike-projects`：项目列表（筛选、CRUD、撤场、导出）。
- `/car-contracts`、`/bike-contracts`：合同（CRUD、批量新增、批量更新、附件替换与下载、按编号查副本、导出）。
- `/car-settlements`、`/bike-settlements`：结算（CRUD、筛选、汇总、导出；含押金收退）。
- `/car-investments`、`/bike-investments`：项目投入（CRUD、筛选、汇总、导出）。
- `/car-project-files`、`/bike-project-files`：项目文件（带附件新增、替换、下载、导出）。
- `/misc-records`：杂项备查（带附件、导出）。
- `/business-partners`、`/business-types`：往来单位与类型字典。
- `/warnings`：到期预警。
- `/users`、`/password-reset/manage`、`/operation-logs`：系统管理，仅超管。
- `/profile`：个人设置。

列表与导出只使用需求第 8 章声明的筛选、搜索、排序与分页参数：结算为 `fee_type` / `is_paid` / `project_id` / `period_start` / `period_end`（后两个是重叠语义），投入为 `investment_type` / `project_id` / `paid_date_from` / `paid_date_to`。金额一律按字符串提交与展示，不做 JS 浮点运算。

下拉复用：项目用 `/api/{car|bike}-projects/options/`（含已撤场，界面置灰），类型用 `/api/meta/business-types/?scope=`（`scope` 必填），负责人用 `/api/users/options/`。
