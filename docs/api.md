# API 契约

基址 `/api`，请求与响应均为 JSON（文件接口除外）。机器可读契约见 [openapi.yaml](openapi.yaml)，运行时可访问 `/api/docs/`（Swagger）与 `/api/redoc/`。

## 1. 认证

### 登录

```http
POST /api/auth/login/
Content-Type: application/json

{"username": "admin", "password": "******"}
```

成功返回：

```json
{
  "token": "9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b",
  "user": {
    "id": 1, "username": "admin", "real_name": "管理员",
    "email": "", "is_staff": true, "is_superuser": true
  },
  "permissions": {"can_view_dashboard": true, "can_edit_car_contracts": true},
  "matrix": {"car_contracts.view": "all", "car_contracts.create": "all"},
  "roles": [{"id": 1, "code": "admin", "name": "管理员"}]
}
```

失败：`400` 参数缺失或格式错误；`401` 用户名或密码错误；`403` 账号已禁用。

### 携带令牌

```http
Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
```

令牌默认 30 天有效，每次登录会刷新签发时间；过期后自动删除并返回 401。可通过 `TOKEN_TTL_DAYS` 调整，`0` 表示不过期。

### 其他认证端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/logout/` | 删除当前令牌 |
| GET | `/api/auth/userinfo/` | 返回与登录相同的 `user / permissions / matrix / roles` |
| PUT | `/api/auth/userinfo/` | 修改 `real_name`、`email`；带 `old_password` + `new_password` 时改密并作废全部令牌 |

登录与密码重置按 `10/min` 限流（`DEFAULT_THROTTLE_RATES`）。

## 2. 统一约定

### 分页

列表接口默认每页 20 条，支持 `page` 与 `page_size`（上限 200）：

```json
{"count": 128, "next": "http://host/api/car-contracts/?page=2", "previous": null, "results": []}
```

### 错误响应

| 状态码 | 场景 | 响应体 |
|--------|------|--------|
| 400 | 字段校验失败 | `{"field_name": ["错误消息"]}` 或 `{"non_field_errors": ["..."]}` |
| 400 | 业务流程失败（导入、批量、导出超限） | `{"error": "可读消息"}` |
| 401 | 未登录或令牌过期 | `{"detail": "身份认证信息未提供。"}` |
| 403 | 无模块动作权限 | `{"detail": "没有操作权限"}` |
| 404 | 记录不存在或不在数据范围内 | `{"detail": "未找到。"}` |

> 数据范围外的记录按 404 处理，不返回 403，避免通过状态码探测他人数据是否存在。

### 通用查询参数

| 参数 | 适用 | 说明 |
|------|------|------|
| `page` / `page_size` | 所有列表 | 分页 |
| `search` | 所有列表 | 按各表 `search_fields` 模糊匹配 |
| `ordering` | 所有列表 | 逗号分隔，前缀 `-` 表示倒序；字段见各表 `ordering_fields` |
| `project` | 合同/结算/投入/项目文件 | 按项目主键 id 精确筛选 |
| `project_id` | 项目列表 | 按平台小区ID模糊匹配（`search` 也支持） |

各表额外筛选：

| 表 | 筛选参数 |
|----|----------|
| 项目 | `status`、`city`、`cooperation_mode`、`is_active` |
| 合同 | `status`、`contract_type`、`deposit_status`、`project` |
| 结算 | `fee_type`（字典 id）、`is_paid`、`period_start` / `period_end`（区间重叠语义） |
| 投入 | `investment_type`、`project`、`paid_date__gte` / `paid_date__lte` |
| 项目文件 | `file_type`、`project` |
| 杂项备查 | `record_type` |
| 往来单位 | `is_active` |
| 操作日志 | `table_name`、`action`、`user`、`created_at__gte` / `created_at__lte` |

## 3. 端点总表

动作权限指该端点要求的 `<模块>.<动作>`；`view` 为查看，`create` 为新增，`update` 为修改，`delete` 为删除。

### 3.1 项目

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/car-projects/` | `car_projects.view` | 列表，按数据范围裁剪 |
| POST | `/api/car-projects/` | `car_projects.create` | 新增；`owner` 缺省为当前用户 |
| GET | `/api/car-projects/{id}/` | `car_projects.view` | 详情 |
| PUT/PATCH | `/api/car-projects/{id}/` | `car_projects.update` | 修改；`project_id` 不可改 |
| DELETE | `/api/car-projects/{id}/` | `car_projects.delete` | 删除；有业务引用时 400 |
| GET | `/api/car-projects/options/` | `car_projects.view` | 下拉选项：`project_id`、`project_name`、省市区、地址、状态，最多 500 条，按范围裁剪 |
| GET | `/api/car-projects/export-excel/` | `car_projects.export` + `view` | 列表导出，5 万行上限 |

`bike-projects` 同构，权限模块为 `bike_projects`。

### 3.2 合同

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/car-contracts/` | `car_contracts.view` | 列表 |
| POST | `/api/car-contracts/` | `car_contracts.create` | 新增；项目存在且在范围内 |
| GET | `/api/car-contracts/{id}/` | `car_contracts.view` | 详情 |
| PUT/PATCH | `/api/car-contracts/{id}/` | `car_contracts.update` | 修改；附件四件套只读 |
| DELETE | `/api/car-contracts/{id}/` | `car_contracts.delete` | 删除 |
| POST | `/api/car-contracts/batch-create/` | `car_contracts.create` | 批量新增，单事务 |
| PUT | `/api/car-contracts/batch-update/` | `car_contracts.update` | 批量更新，单事务 |
| GET | `/api/car-contracts/by-code/` | `car_contracts.view` | 按 `contract_code` 查询，可带 `project_id` |
| POST | `/api/car-contracts/{id}/upload-file/` | `car_contracts.update` | 上传/替换附件 |
| GET | `/api/car-contracts/{id}/download-file/` | `car_contracts.view` | 下载附件 |
| POST | `/api/car-contracts/{id}/remove-file/` | `car_contracts.update` | 移除附件 |
| GET | `/api/car-contracts/export-excel/` | `car_contracts.export` + `view` | 列表导出 |

`bike-contracts` 同构。

### 3.3 结算与投入

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/car-settlements/` | `car_settlements.view` / `.create` | 列表 / 新增；`created_by` 自动写 |
| GET/PUT/PATCH/DELETE | `/api/car-settlements/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| GET | `/api/car-settlements/export-excel/` | `car_settlements.export` + `view` | 导出 |
| GET/POST | `/api/car-investments/` | `car_investments.view` / `.create` | 列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/car-investments/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| GET | `/api/car-investments/export-excel/` | `car_investments.export` + `view` | 导出 |

`bike-settlements`、`bike-investments` 同构。

### 3.4 项目文件与杂项备查

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/car-project-files/` | `car_project_files.view` / `.create` | 列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/car-project-files/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| POST | `/api/car-project-files/{id}/upload-file/` | `.update` | 上传/替换 |
| GET | `/api/car-project-files/{id}/download-file/` | `.view` | 下载 |
| POST | `/api/car-project-files/{id}/remove-file/` | `.update` | 移除 |
| GET | `/api/car-project-files/export-excel/` | `.export` + `view` | 导出 |
| GET/POST | `/api/misc-records/` | `misc.view` / `.create` | 杂项列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/misc-records/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| POST | `/api/misc-records/{id}/upload-file/` | `.update` | 上传/替换 |
| GET | `/api/misc-records/{id}/download-file/` | `.view` | 下载 |
| POST | `/api/misc-records/{id}/remove-file/` | `.update` | 移除 |
| GET | `/api/misc-records/export-excel/` | `.export` + `view` | 导出 |

`bike-project-files` 同构。

### 3.5 往来单位与类型字典

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/business-partners/` | `partners.view` / `.create` | 列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/business-partners/{id}/` | 对应动作 | 详情 / 修改 / 删除（不可删，只能停用） |
| GET | `/api/business-partners/active/` | `partners.view` | 启用项下拉 |
| GET | `/api/business-partners/export-excel/` | `.export` + `view` | 导出 |
| GET/POST | `/api/business-types/` | `settings.view` / `.create` | 类型字典列表 / 新增；`scope` 必填 |
| GET/PUT/PATCH/DELETE | `/api/business-types/{id}/` | 对应动作 | 详情 / 改名 / 排序 / 停用 |

### 3.6 用户、角色与元数据

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/users/` | 仅超管 | 用户列表 / 新建 |
| GET/PUT/DELETE | `/api/users/{id}/` | 仅超管 | 详情 / 修改 / 删除 |
| GET | `/api/users/options/` | 登录即可 | 负责人下拉：`[{id, username, name}]`，`name` 优先取真实姓名；最多 500 条 |
| GET/POST | `/api/roles/` | 仅超管 | 角色列表 / 新建 |
| GET/PUT/PATCH/DELETE | `/api/roles/{id}/` | 仅超管 | 详情 / 修改矩阵 / 删除 |
| GET | `/api/meta/permissions/` | 登录即可 | 动作与范围枚举 |
| GET | `/api/meta/permission-matrix/` | 登录即可 | 模块 × 动作 × 范围定义 + 本人授予上限 `ceiling` |
| GET | `/api/meta/business-types/` | 登录即可 | 四类适用范围字典 |
| GET | `/api/meta/log-tables/` | 登录即可 | 审计表名选项 |

> `users.*` 在计算非超管权限时被强制剔除，因此这四个键即使在角色矩阵里配置也不会生效。

### 3.7 审计、看板与预警

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/operation-logs/` | `logs.view` | 日志列表 |
| GET | `/api/operation-logs/{id}/` | `logs.view` | 日志详情 |
| GET | `/api/operation-logs/by-table/` | `logs.view` | 按 `table_name` + `record_id` 查某条记录的历史 |
| GET | `/api/operation-logs/export-excel/` | `logs.export` + `view` | 导出 |
| GET | `/api/dashboard/` | `dashboard.view` | 统计汇总；范围取 `dashboard.view` |
| GET | `/api/warning/contract-expiry/` | 登录即可 | 到期合同；`days` 默认取 `CONTRACT_EXPIRE_WARNING_DAYS`（60） |
| GET | `/api/health/` | 无需认证 | 探活；数据库不可用返回 503 |

### 3.8 密码重置

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| POST | `/api/password-reset/request/` | 登录即可 | 提交申请 `{reason}` |
| GET | `/api/password-reset/list/` | 仅超管 | 申请列表；7 天内可查看临时密码 |
| POST | `/api/password-reset/{id}/handle/` | 仅超管 | 处理 `{action: "approve"\|"reject", remark}` |

### 3.9 模板与导入

数据导出不在这里——每个列表自带 `GET /api/{type}/export-excel/`（见上文各业务章节），导出内容就是列表当前筛选结果。

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/{data_type}/template/` | `view` 或 `import` 任一 | 下载模板，只含表头与必填标记 |
| POST | `/api/{data_type}/import/` | `{module}.import` | 上传 `.xlsx`，核对表头后逐条新增，重复行弃用 |

`data_type` 取值：`car-projects`、`bike-projects`、`car-contracts`、`bike-contracts`、`car-settlements`、`bike-settlements`。

**导入的两步语义**

1. 表头必须与模板完全一致（列名集合相同）。缺列、多列、重复列一律返回 400，**一条都不写**：

   ```json
   {
     "error": "表头与模板不一致，缺少列：备注（请重新下载模板，不要删减列）",
     "errors": ["表头与模板不一致，缺少列：备注（请重新下载模板，不要删减列）"]
   }
   ```

2. 表头通过后逐条新增，每条都走页面新增的同一条序列化器路径。命中判重键的行**整行弃用**（不写库、不改已有记录），单独计入 `skipped_count` 并在 `skipped` 里给出行号：

   ```json
   {
     "message": "导入完成，新增 3 条，跳过重复 2 条，失败 1 条",
     "success_count": 3,
     "created_count": 3,
     "skipped_count": 2,
     "skipped": ["第5行：小区ID P100 已存在，该行未新增"],
     "error_count": 1,
     "errors": ["第7行：金额格式不正确：1200元"]
   }
   ```

   `errors` 与 `skipped` 各最多返回 100 条，其余只计数；行号是 Excel 里的真实行号（空行不占额度但仍计数）。导入没有 `updated_count`——它只新增，不更新。

## 4. 批量新增合同

```http
POST /api/car-contracts/batch-create/
Content-Type: multipart/form-data

fields: {"device_count": 10, "contract_type": "项目合同", ...}
project_ids: ["10001", "10002"]
files: <可选，一份文件共享给全部记录>
```

- `project_ids` 兼容 JSON 数组、逗号分隔字符串、单个值；自动去重、丢弃空串与 `"null"`。
- 每条记录复用单条序列化器校验：项目存在性、数据范围、撤场状态、日期、押金全部生效。
- 全部成功才提交；任一条失败返回 400，整批不写。
- 多条记录共享同一物理文件；失败时回收已落盘文件。

## 5. 批量更新合同

```http
PUT /api/car-contracts/batch-update/
Content-Type: application/json

{
  "contract_code": "HT-2026-001",
  "update_all": false,
  "id": 123,
  "data": {"status": "已终止", "end_date": "2026-06-30"}
}
```

- `update_all` 默认 `false`：只更新 `id` 指定的一条；同一编号在不同项目下可能有多份副本。
- `update_all=true` 时更新当前用户可见范围内所有同编号副本。
- `data` 只允许可写字段；带只读字段、未知字段返回 400。
- 先全量校验再写；任一条失败整批不写。
- 编号不存在返回 404；`id` 与编号不匹配返回 400。

## 6. 文件接口

### 上传 / 替换

```http
POST /api/car-contracts/{id}/upload-file/
Content-Type: multipart/form-data

file: <二进制>
```

- 单文件上限 66MB（`DATA_UPLOAD_MAX_MEMORY_SIZE` / 视图校验）。
- 扩展名白名单：常见文档、图片、压缩包；拒绝 `html`、`svg`、`js` 等可执行内容。
- 存储名 `UUID + 原扩展名`，数据库记录原始文件名、相对路径、字节数、上传时间。
- 替换时先落新文件，再删旧文件；旧文件若被同表其他记录引用则保留。

### 下载

```http
GET /api/car-contracts/{id}/download-file/
```

返回二进制流，`Content-Disposition: attachment; filename*=UTF-8''...`；`Content-Length` 取磁盘实际大小。路径经 `realpath + commonpath` 校验，越界返回 404。

### 移除

```http
POST /api/car-contracts/{id}/remove-file/
```

清空四件套并删除物理文件；若文件被同表其他记录引用，只清空当前记录，不删物理文件。

## 7. 导入协议

### 模板结构

| 行 | 内容 |
|----|------|
| 第 1 行 | 表头，按名称匹配 |
| 第 2 行 | `*必填` 标记行（可删除；删除后数据从第 2 行开始） |
| 第 3 行起 | 用户数据 |

示例写在 A1 单元格批注里，不占数据行。账号列设为文本格式，避免 Excel 转科学计数法。

### 限额

| 项 | 上限 | 超限响应 |
|----|------|----------|
| 单次非空数据行 | 5000 | 400 `单次最多导入 5000 行，请分批导入` |
| 上传文件大小 | 10MB | 400 |
| xlsx 解压后总大小 | 100MB | 400（防压缩炸弹） |
| 返回错误条数 | 100 | 其余只计数 |

### 判重与新增

导入**只新增，不更新**。判重键命中已有记录时整行弃用：不写库、不修改已有记录，结果里报出行号与判重依据。

| 类型 | 判重键 | 命中行为 |
|------|--------|----------|
| 项目 | `project_id` | 弃用该行 |
| 合同 | `project_id` + `contract_code` | 弃用该行 |
| 结算 | `project_id` + 费用类型 + 周期 + 金额 + 收款方 | 弃用该行 |

- 空单元格被丢弃，不写成 `0`/`False`，由模型默认值兜底。
- 弃用不是失败：`skipped_count` 与 `error_count` 分开统计。
- 判重只查存在性，不读也不返回已有记录的内容。
- 新建项目默认负责人为导入人；非 `all/line` 范围只能把负责人设为自己。
- 结算导入的 `created_by` 为导入人。
- 费用类型按名称匹配 `scope=settlement` 的启用项。

### 响应

```json
{
  "message": "导入完成，新增 120 条，跳过重复 3 条，失败 2 条",
  "success_count": 120,
  "created_count": 120,
  "skipped_count": 3,
  "skipped": ["第9行：小区ID P100 已存在，该行未新增"],
  "error_count": 2,
  "errors": ["第5行：结束日期不能早于开始日期", "第18行：项目不存在……"]
}
```

行号为 Excel 真实行号；空行不计入 5000 行上限，也不产生错误。

## 8. 导出协议

- 列表导出复用列表筛选与数据范围，列定义由各 ViewSet 的 `EXPORT_COLUMNS` 决定。
- 单次上限 50000 行，超限返回 400，提示缩小筛选范围。
- 布尔值输出「是/否」；空值输出空字符串。
- 以 `= + - @` 开头的文本前置单引号，防公式注入。
- 文件名 `{模块名}_{YYYYmmdd_HHMMSS}.xlsx`，响应头做 UTF-8 编码。

## 9. 在线文档

| 地址 | 说明 |
|------|------|
| `/api/docs/` | Swagger UI，可点 Authorize 填 `Token <令牌>` 调试 |
| `/api/redoc/` | ReDoc，适合阅读 |
| `/api/schema/` | OpenAPI 3 YAML |

由 `API_DOCS_ENABLED` 控制，默认开启；公网部署建议关闭或加访问限制。仓库中的 [openapi.yaml](openapi.yaml) 是同一份契约的离线快照，由 `python scripts/docs.py sync` 生成。
