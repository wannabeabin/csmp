# FE03b 用户、密码重置、日志、预警与收尾

## 必读

- `README.md`
- `AGENTS.md`
- `docs/前端开发任务书.md`
- 需求原文：5.9 日志、5.10 用户、第 8 章、第 12 章
- 已完成的 FE01、FE02a~FE02c、FE03a 页面

## 目标

完成权限相关页面、密码重置、到期预警、个人设置，并做全量联调与构建收尾。

## 允许修改

- `frontend/**`
- `docs/前端联调记录.md`（新建，记录联调与已知问题）

不得修改 `csmp/`、`config/`、`spec/`、迁移、后端测试。

## 范围

### 1. 用户管理（仅超管）

- 列表、筛选、新建、编辑、启用/停用；
- 不提供删除；
- 负责人下拉使用 `/api/users/options/`；
- 普通用户不可见、不可直接访问。

接口：`/api/users/`、`/{id}/`、`/users/options/`。

### 2. 密码重置申请

- 登录页提供「忘记密码」入口；
- 普通用户提交 `username` + `reason?`；
- 成功文案固定「申请已提交」，不暴露账号是否存在；
- 超管查看列表、详情、批准/拒绝；
- 超管账号提交时显示后端指路文案。

接口：

- `POST /api/password-reset/request/`
- `GET /api/password-reset/list/`
- `GET /api/password-reset/{id}/`
- `POST /api/password-reset/{id}/handle/`

### 3. 操作日志（仅超管）

- 列表筛选：表名、记录 ID、动作、操作人、时间范围；
- 详情查看 `changes`；
- 表名下拉 `/api/meta/log-tables/`；
- 导出当前筛选结果。

接口：`/api/operation-logs/`、`/{id}/`、`/api/meta/log-tables/`、`/export-excel/`。

### 4. 到期预警

- `days` 筛选、分页；
- 展示 `warning_days`、`total_count`、`car_count`、`bike_count`；
- `remaining_days` 为负数表示已过期，不取绝对值；
- 列表字段按原文第 12 章。

接口：`/api/warning/contract-expiry/?days=`。

### 5. 个人设置

- 修改真实姓名、邮箱；
- 修改密码：旧密码、新密码、确认密码；
- 待改密账号只能访问改密页与登出；
- 修改成功后按后端要求重新登录。

接口：`GET/PUT /api/auth/userinfo/`。

### 6. 收尾

- 全量页面联调：登录、项目、合同、结算、投入、文件、杂项、往来、类型、用户、日志、预警；
- 生产构建 `frontend/dist`；
- Nginx history 路由与 `/api` 代理说明；
- CORS 配置说明；
- 编写 `docs/前端联调记录.md`：页面、接口、结果、已知问题；
- 更新 `docs/项目接管说明.md` 的前端状态（只改前端相关段落）。

## 验收断言

- [ ] 普通用户看不到用户管理、操作日志菜单，直接访问被拦；
- [ ] 超管可创建用户、编辑、停用/启用；
- [ ] 登录页可提交密码重置申请，成功文案不暴露账号是否存在；
- [ ] 超管可查看并批准/拒绝申请；
- [ ] 操作日志筛选、详情、导出可用；
- [ ] 到期预警天数筛选、分页、负数剩余天数正确；
- [ ] 个人资料与密码修改可用；
- [ ] 待改密路由限制仍正确；
- [ ] 全量页面无未捕获异常；
- [ ] `npm run lint`、`npm run test`、`npm run build` 通过；
- [ ] 生产构建可由 Nginx 托管，history 路由刷新不 404。

## 门禁

```bash
cd frontend
npm run lint
npm run test
npm run build
```

全量冒烟：普通用户登录 → 各业务页 CRUD/导出 → 提交密码重置 → 超管登录 → 用户/日志/申请处理 → 预警 → 个人设置 → 退出。

## 禁止

- 不新增/修改后端接口、字段、错误文案；
- 不给普通用户显示超管菜单；
- 不把密码、Token 写到日志或 URL；
- 不提交 node_modules、dist、.env.local；
- 不把 mock 数据当作联调结果。

## 交付

附：变更文件清单、lint/test/build 输出、全量冒烟步骤与结果、接口清单、截图、`docs/前端联调记录.md`、已知问题（F-ID）。
