# FE03a 项目文件、杂项、往来单位、类型字典

## 必读

- `README.md`
- `AGENTS.md`
- `docs/前端开发任务书.md`
- 需求原文：5.5 项目文件、5.6 杂项、5.7 往来单位、5.8 类型字典，第 8 章
- 已完成的 FE01、FE02a~FE02c 页面与附件组件

## 目标

完成四类基础资料/附件页面，保持与合同附件相同的上传、替换、下载规则。

## 允许修改

- `frontend/**`

不得修改 `csmp/`、`config/`、`spec/`、迁移、后端测试。

## 范围

### 1. 项目文件（汽车/单车）

- 列表：小区ID、文件性质、文件名称、文件编号、三方、日期、有效期、备注、文件名；
- 筛选：`project_id`、`file_type`、日期区间等，以原文第 8 章为准；
- 新建必须 multipart 带 `file`，缺文件显示「附件必填」；
- 编辑、删除；
- 附件替换、下载；
- 导出当前筛选结果。

接口：`/api/{car|bike}-project-files/`、`/{id}/`、`/{id}/upload-file/`、`/{id}/download-file/`、`/export-excel/`。

### 2. 杂项备查

- 列表、筛选、新建（必带附件）、编辑、删除；
- 附件替换、下载；
- 导出。

接口：`/api/misc-records/` 及其详情、`upload-file/`、`download-file/`、`export-excel/`。

### 3. 往来单位

- 列表、筛选、新建、编辑；
- 启用/停用；
- 不提供删除入口；DELETE 返回 405；
- 收付方下拉使用 `/api/business-partners/active/`；
- 导出。

接口：`/api/business-partners/`、`/active/`、`/{id}/`、`/export-excel/`。

### 4. 类型字典

- 列表、筛选、新建、编辑、删除；
- `scope`、`is_active`、`used_count`；
- 删除被拒时展示引用合计与分布；
- 业务表单下拉使用 `/api/meta/business-types/?scope=`。

接口：`/api/business-types/`、`/{id}/`、`/api/meta/business-types/`。

## 验收断言

- [ ] 项目文件、杂项新增缺附件时不能提交；
- [ ] 两类附件替换、下载可用；
- [ ] 项目文件、杂项列表筛选、CRUD、导出可用；
- [ ] 往来单位无删除入口，停用后不出现在 active 下拉；
- [ ] 往来单位列表、CRUD、导出可用；
- [ ] 类型字典 CRUD、used_count、scope 下拉可用；
- [ ] 类型删除被拒时显示引用分布；
- [ ] 备注展示符合 50 字截断/详情全文规则；
- [ ] 浏览器控制台无未捕获异常；
- [ ] `npm run lint`、`npm run test`、`npm run build` 通过。

## 门禁

```bash
cd frontend
npm run lint
npm run test
npm run build
```

冒烟：新建项目 → 项目文件（带附件）→ 杂项（带附件）→ 往来单位新增/停用 → 类型字典新增/删除被拒 → 四类导出。

## 禁止

- 不新增/修改后端接口、字段、错误文案；
- 不绕过附件必填；
- 不给往来单位加删除入口；
- 不提交 node_modules、dist、测试附件。

## 交付

附：变更文件清单、lint/test/build 输出、冒烟步骤与结果、接口清单、截图、已知问题（F-ID）。
