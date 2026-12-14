# FE02a 合同基础

## 必读

- `README.md`
- `AGENTS.md`
- `docs/前端开发任务书.md`
- 需求原文：5.2 合同字段，第 8 章接口契约，9.2 合同需求
- FE01 已有的布局、项目下拉、用户下拉、错误处理、下载工具

## 目标

完成汽车/单车合同的列表、详情、新建、编辑、删除、附件、按编号查询与导出。

## 允许修改

- `frontend/**`

不得修改 `csmp/`、`config/`、`spec/`、迁移、后端测试。

## 范围

### 1. 合同列表

- 汽车/单车各一套，共用组件、按业务线传参；
- 列：站点ID、合同编号、合同名称、合同类型、状态、设备数量、签订/开始/结束日期、押金、文件名、备注；
- 筛选：`project_id`、`contract_code`、`contract_name`、`contract_type`、`status`、日期区间等，以原文第 8 章为准；
- 搜索、排序、分页；
- 导出当前筛选结果。

### 2. 合同详情

- 展示全部业务字段与派生字段；
- 备注完整展示，保留换行与连续空格；
- 提供编辑、删除、替换附件、下载附件入口。

### 3. 新建合同

- `multipart` 提交，字段名固定 `file`；
- 缺文件时不允许提交，显示后端「附件必填」；
- 项目下拉用 `/api/{line}-projects/options/`，已撤场项目显示但置灰；
- 合同类型下拉用 `/api/meta/business-types/?scope=contract`；
- 设备数量、金额、日期、三方字段按原文校验提示；
- 创建成功后回列表并刷新。

### 4. 编辑合同

- `PUT` 全量提交；
- 改站点时，如果后端返回结算数量确认错误，弹确认后再提交 `confirm=true`；
- 撤场项目禁止迁入/迁出，错误按后端消息展示；
- 保存中禁用按钮。

### 5. 删除合同

- 二次确认；
- 被结算引用时展示后端「还有 N 条结算」消息；
- 删除成功后刷新列表。

### 6. 附件

- 替换附件：`POST /api/{line}-contracts/{id}/upload-file/`；
- 下载附件：`GET /api/{line}-contracts/{id}/download-file/`；
- 只替换，不提供移除附件；
- 下载用 Token + blob，解析 Content-Disposition 文件名。

### 7. 按编号查询

- `GET /api/{line}-contracts/by-code/?contract_code=`；
- 返回与列表同一分页结构；
- 空结果按后端行为展示，不报错。

## 接口

- `/api/{car|bike}-contracts/`
- `/api/{car|bike}-contracts/{id}/`
- `/api/{car|bike}-contracts/by-code/`
- `/api/{car|bike}-contracts/{id}/upload-file/`
- `/api/{car|bike}-contracts/{id}/download-file/`
- `/api/{car|bike}-contracts/export-excel/`
- `/api/meta/business-types/?scope=contract`
- `/api/{car|bike}-projects/options/`

本卡不做 `batch-create` / `batch-update`，它们属于 FE02b。

## 验收断言

- [ ] 合同列表分页、筛选、搜索、排序可用；
- [ ] 合同详情字段与列表一致；
- [ ] 新建缺附件时不能提交，错误显示在 file；
- [ ] 新建成功后列表出现该合同；
- [ ] 编辑保存后详情与列表更新；
- [ ] 改站点有结算时出现确认，确认后保存成功；
- [ ] 删除被结算引用时显示条数，不被静默删除；
- [ ] 附件替换、下载可用；
- [ ] 按编号查询返回匹配副本；
- [ ] 导出复用当前筛选，文件可打开；
- [ ] 浏览器控制台无未捕获异常。

## 门禁

```bash
cd frontend
npm run lint
npm run test
npm run build
```

冒烟：新建项目 → 新建合同（带附件）→ 详情 → 编辑 → 按编号查 → 导出 → 替换附件 → 删除。

## 禁止

- 不新增/修改后端接口、字段、错误文案；
- 不绕过附件必填；
- 不把金额转成 JS 浮点；
- 不把附件文件或大截图提交进仓库。

## 交付

附：变更文件清单、lint/test/build 输出、冒烟步骤与结果、接口清单、截图、已知问题（F-ID）。
