# FE02b 合同批量

## 必读

- `README.md`
- `AGENTS.md`
- `docs/前端开发任务书.md`
- 需求原文：9.2 合同 CT-27 ~ CT-34，第 8 章批量接口
- 已完成并通过验收的 FE02a 合同基础

## 目标

在合同基础页面之上，完成批量新增与批量更新，并正确处理逐条错误。

## 允许修改

- `frontend/**`

不得修改 `csmp/`、`config/`、`spec/`、迁移、后端测试。

## 范围

### 1. 批量新增

- 入口在合同列表页；
- 选择多个站点 + 合同字段 + 一个附件文件；
- `multipart` 提交，字段名固定 `file`；
- 成功返回 `{message, created_ids, count}`；
- 失败返回 `{error, errors: [{project_id, detail}]}`，逐条展示；
- 整批原子，前端不自行拆分请求；
- 成功后刷新列表并提示创建数量。

接口：`POST /api/{car|bike}-contracts/batch-create/`

### 2. 批量更新

- 入口在合同列表页或合同详情页；
- 请求信封：`contract_code` + `update_all` + 可选 `id` + `data`；
- `update_all=true` 时不得传 `id`；
- `update_all=false` 时必须传 `id`；
- `data` 是增量语义，只提交要改的字段；
- 成功返回更新后的记录数组；
- 失败返回 `{error, errors: [{id, project_id, detail}]}`，逐条展示；
- 参数冲突、目标不存在按后端 400/404 消息展示；
- 批量更新不得改 `project_id`，出现时按后端消息提示。

接口：`PUT /api/{car|bike}-contracts/batch-update/`

### 3. 确认

- 批量新增前展示将创建的站点数量；
- 批量更新前展示「只改一条」还是「改全部副本」；
- 影响多条时必须二次确认。

## 验收断言

- [ ] 批量新增成功，列表出现 N 条合同，附件共享同一个文件；
- [ ] 批量新增失败时逐条显示 `project_id` 与明细，零条落库；
- [ ] 批量更新只改一条成功；
- [ ] 批量更新全部副本成功；
- [ ] `update_all=true` + `id` 同时出现时显示参数冲突；
- [ ] `update_all=false` 无 `id` 时显示错误；
- [ ] 目标不存在时显示 404 消息，不显示裸 JSON；
- [ ] 逐条字段错误按行展示；
- [ ] `data` 不含 `project_id`；
- [ ] 浏览器控制台无未捕获异常。

## 门禁

```bash
cd frontend
npm run lint
npm run test
npm run build
```

冒烟：建一个项目 → 批量新增 2 条同编号合同 → 批量改一条 → 批量改全部 → 制造一条字段错误看逐条提示。

## 禁止

- 不新增/修改后端接口、字段、错误文案；
- 不把批量拆成 N 次单条请求；
- 不静默忽略参数冲突；
- 不吞掉逐条错误；
- 不提交测试数据或附件。

## 交付

附：变更文件清单、lint/test/build 输出、批量成功/失败截图、接口清单、已知问题（F-ID）。
