# FE02c 结算与投入

## 必读

- `README.md`
- `AGENTS.md`
- `docs/前端开发任务书.md`
- 需求原文：5.3 结算、5.4 投入，第 8 章，9.3 结算、9.4 投入
- FE02a 已完成的表单、列表、错误处理模式

## 目标

完成汽车/单车结算与投入的列表、表单、筛选、汇总与导出。

## 允许修改

- `frontend/**`

不得修改 `csmp/`、`config/`、`spec/`、迁移、后端测试。

## 范围

### 1. 结算（汽车/单车）

- 列表：站点ID、合同编号、结算周期、费用类型、金额、收款方、付款方、是否已付、付款日期、备注；
- 筛选：`project_id`、`contract_code`、`fee_type`、`is_paid`、日期区间等，以原文第 8 章为准；
- 新建、编辑、删除；
- 合同按「站点 + 合同编号」定位，合同不存在/不属于该项目时展示后端错误；
- 押金类型：未付时金额必须为 0；已付必须有付款日期；
- 周期结束不得早于开始；
- 汇总信息展示；
- 导出当前筛选结果。

接口：

- `/api/{car|bike}-settlements/`
- `/api/{car|bike}-settlements/{id}/`
- `/api/{car|bike}-settlements/export-excel/`
- `/api/meta/business-types/?scope=settlement`
- `/api/{car|bike}-projects/options/`

### 2. 投入（汽车/单车）

- 列表：站点ID、投入类型、金额、付款日期、收付双方、付款方式、流水号、备注；
- 筛选：`project_id`、`investment_type`、日期区间等；
- 新建、编辑、删除；
- 金额、日期、收付方字段按原文校验；
- 汇总信息展示；
- 导出当前筛选结果。

接口：

- `/api/{car|bike}-investments/`
- `/api/{car|bike}-investments/{id}/`
- `/api/{car|bike}-investments/export-excel/`
- `/api/meta/business-types/?scope=investment`

## 验收断言

- [ ] 结算列表筛选、分页、搜索可用；
- [ ] 结算新建、编辑、删除可用；
- [ ] 合同定位错误可读；
- [ ] 押金未付金额非 0 时被拦截；
- [ ] 已付但无付款日期时被拦截；
- [ ] 周期倒挂时被拦截；
- [ ] 结算汇总与筛选结果一致；
- [ ] 投入列表筛选、分页、搜索可用；
- [ ] 投入新建、编辑、删除可用；
- [ ] 投入汇总与筛选结果一致；
- [ ] 两类导出复用当前筛选，文件可打开；
- [ ] 金额保持字符串提交，不用 JS 浮点计算；
- [ ] 浏览器控制台无未捕获异常。

## 门禁

```bash
cd frontend
npm run lint
npm run test
npm run build
```

冒烟：新建项目/合同 → 新建结算（含押金分支）→ 编辑 → 筛选 → 导出 → 删除；新建投入 → 编辑 → 筛选 → 导出 → 删除。

## 禁止

- 不新增/修改后端接口、字段、错误文案；
- 不把金额转成 JS 浮点；
- 不吞掉字段级错误；
- 不提交测试数据。

## 交付

附：变更文件清单、lint/test/build 输出、冒烟步骤与结果、接口清单、截图、已知问题（F-ID）。
