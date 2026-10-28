# 系统架构

面向接手开发、架构评审与跨语言重写。业务规则见 [business-rules.md](business-rules.md)，表结构见 [database.md](database.md)。

## 1. 系统定位

一个单体的业务管理系统：Django 提供 REST API 与静态文件托管，Vue 3 单页应用作为前端。没有消息队列、没有微服务、没有独立缓存；数据库是唯一状态源，`media/` 目录存放附件。

适用规模：单团队、千级项目、十万级业务记录。所有写操作同步完成，导出与导入是仅有的长请求。

## 2. 分层与依赖方向

```
┌─────────────────────────────────────────────┐
│ 前端 Vue 3 + Element Plus + Pinia + ECharts │
└──────────────────┬──────────────────────────┘
                   │ HTTP / JSON + Token
┌──────────────────▼──────────────────────────┐
│ config/    设置、启动校验、URL 总入口、WSGI  │
├─────────────────────────────────────────────┤
│ core/views/          视图层（ViewSet / APIView）│
│ core/serializers.py  写入校验与字段映射        │
│ core/platform/       平台能力（范围/审计/导出/文件）│
│ core/permissions.py  动作级权限                │
│ core/scoping.py      数据范围算法              │
│ core/rbac.py         权限矩阵与角色            │
│ core/models.py       数据模型与审计日志         │
└──────────────────┬──────────────────────────┘
                   │ Django ORM
┌──────────────────▼──────────────────────────┐
│ SQLite / PostgreSQL / MySQL / MariaDB       │
│ media/  附件文件库（本地磁盘）                │
└─────────────────────────────────────────────┘
```

依赖只能向下：`views → serializers → models`；`views` 与 `serializers` 都可以调用 `rbac/scoping/permissions`，反向不允许。`models` 不依赖任何权限或视图模块，只有 `OperationLog` 的静态方法可以读 `settings`。

## 3. 目录职责

| 路径 | 职责 | 不该放什么 |
|------|------|-----------|
| `config/settings.py` | 环境变量、数据库、DRF、日志、上传限制 | 业务常量 |
| `config/startup.py` | 生产配置校验（密钥、主机名），只在启动时执行 | 请求期逻辑 |
| `core/models.py` | 17 张表、6 个抽象基类、审计日志写入 | 权限判断、HTTP 逻辑 |
| `core/serializers.py` | 字段映射、跨字段校验、类型字典 scope 校验、范围校验 | 数据库查询编排 |
| `core/platform/scoping.py` | 数据范围 Mixin：把范围落到 `get_queryset` | 权限定义 |
| `core/platform/audit.py` | 审计 Mixin：增删改写 `OperationLog` | 导出、文件上传 |
| `core/platform/aggregate.py` | 列表金额汇总（筛选后全量，不是当前页） | 业务查询编排 |
| `core/platform/files.py` | 上传/下载/移除、扩展名白名单、路径校验、共享引用 | 业务权限 |
| `core/views/*.py` | 每个业务域的 CRUD、批量、文件端点 | 跨域事务 |
| `core/exports/` | 字段契约、模板下载、列表导出（excel / mixin / template / contracts） | 导入模块 |
| `core/imports/` | 表头核对、单元格解析、逐条写入（header / parsing / service / views） | 导出模块 |
| `core/rbac.py` | 模块/动作/范围定义、并集、授予上限 | 查询过滤 |
| `core/scoping.py` | 把范围落到 QuerySet 与单条校验 | 权限定义 |
| `frontend/src/views/` | 页面与交互 | 安全判断（只做入口隐藏） |

## 4. 双业务线设计

汽车与电单车各自建站、独立发号，因此**每个业务实体都有两张物理表**：`car_*` 与 `bike_*`。

| 方案 | 取舍 |
|------|------|
| 分表（当前） | 两线数据完全隔离，`project_id` 号段互不干扰；索引更小；权限模块天然按线拆分。代价是表数量翻倍，公共字段必须用抽象基类维护 |
| 单表 + `line` 字段 | 表少，但所有唯一约束、索引、权限过滤都要带 `line`；跨线误关联只能靠应用层保证 |
| 单表 + 项目类型 | 项目表也要合并，`project_id` 冲突风险高，撤场与合同规则会变复杂 |

选分表的根本原因：两条线的 `project_id` 可能重复但含义不同，合表后无法用数据库唯一约束表达「同一条线内唯一」。

抽象基类与子类：

| 抽象基类 | 子类 | 共用内容 |
|----------|------|----------|
| `FileAttachment` | `BaseContract`、`BaseProjectFile`、`MiscRecord` | 附件四件套 |
| `BaseProject` | `CarProject`、`BikeProject` | 小区主数据、负责人、状态、地址 |
| `BaseContract` | `CarContract`、`BikeContract` | 合同编号、类型、日期、押金、签署三方 |
| `BaseSettlement` | `CarSettlement`、`BikeSettlement` | 结算周期、费用类型、金额、收付六列 |
| `BaseProjectInvestment` | `CarProjectInvestment`、`BikeProjectInvestment` | 投入类型、金额、付款信息 |
| `BaseProjectFile` | `CarProjectFile`、`BikeProjectFile` | 文件性质、标题、编号、签署三方、有效期 |

抽象基类不生成物理表；字段被子类完整继承。`bike_*` 与对应 `car_*` 的结构必须保持一致，`docs.py check` 会用归一化签名校验；一旦分叉，文档会要求展开成显式字段表。

## 5. 领域模型

```mermaid
erDiagram
    PROJECT ||--o{ CONTRACT : "project_id"
    PROJECT ||--o{ SETTLEMENT : "project_id"
    PROJECT ||--o{ INVESTMENT : "project_id"
    PROJECT ||--o{ PROJECT_FILE : "project_id"
    TYPE ||--o{ SETTLEMENT : "fee_type"
    TYPE ||--o{ INVESTMENT : "investment_type"
    TYPE ||--o{ PROJECT_FILE : "file_type"
    TYPE ||--o{ MISC : "record_type"
    USER ||--o{ PROJECT : "owner"
    USER ||--|| PROFILE : "user"
    PROFILE }o--o{ ROLE : "roles"
    PARTNER ||..o{ SETTLEMENT : "仅下拉候选"
```

- **项目（小区）是唯一主数据**：名称、省市区、地址、公众号只在项目表维护，业务表通过 `project_id` 读取，不冗余存储。
- **合同是项目的子实体**，但结算与投入**不挂合同**，直接挂项目。这样同一小区换合同后，历史结算仍按小区归属，不会因合同终止而丢失统计口径。
- **项目文件**是「一条记录 = 一个小区的一份资料」，不是文件树；同一份文件给两个小区就在两处各录一条。
- **杂项备查**是公司级台账，没有项目外键，因此不参与 own/dept 数据范围。
- **类型字典**四类用途共用一张表，用 `scope` 隔离；业务表存外键，改名自动同步。
- **往来单位**只做录入下拉，业务表存 6 个文本快照，不建立外键。

## 6. 请求链路

以「新增一条合同」为例：

```
POST /api/car-contracts/
  │
  ├─ 1. TokenAuthentication       校验 Authorization: Token <key> 与 30 天有效期
  ├─ 2. HasActionPermission       PERM_MODULE=car_contracts，POST → create
  │                               rbac.permission_matrix(user) 取 car_contracts.create 范围
  ├─ 3. ViewSet.create            进入序列化器
  ├─ 4. Serializer.is_valid
  │      ├─ validate_project_id   项目存在性 → 数据范围 → 目标项目未撤场
  │      ├─ validate              日期顺序 → 押金四联 → 状态恢复限制
  │      └─ 字段级校验            金额非负、设备数非负、枚举合法
  ├─ 5. perform_create            写库（单条自动提交）
  ├─ 6. OperationLogMixin         写审计日志：操作人、表名、记录ID、变更快照、IP
  └─ 7. Response 201              返回序列化后的对象（含项目名称等只读字段）
```

关键顺序：

1. **先认证，再鉴权，再校验数据**。未登录返回 401，无模块动作权限返回 403。
2. **先判范围，再判状态**。`validate_project_id` 中先 `_check_project_scope`，再判断「项目已撤场」；否则无权限用户可以通过错误消息探测项目状态。
3. **校验全部通过才写库**。批量新增/更新先逐条跑单条序列化器，任一条失败整批 400，不产生半批数据。
4. **审计在写库成功之后**。删除操作先删数据再写日志，避免「日志说删了、实际被保护拦下」。

## 7. 事务边界

| 场景 | 事务 | 说明 |
|------|------|------|
| 单条新增/修改/删除 | 自动提交 | Django `ATOMIC_REQUESTS=False`，每个 ORM 写操作独立 |
| 合同批量新增 | 单事务 | 全部记录与共享文件引用一起提交；失败回滚并回收已落盘文件 |
| 合同批量更新 | 单事务 | 先全量校验，再统一保存；任一失败不写任何一条 |
| Excel 导入 | 逐行提交 | 单行失败不影响其他行；返回新增/弃用/失败计数与前 100 条错误及跳过明细 |
| 项目改号 | 单事务 | 项目表与合同、结算、投入、项目文件同步更新 |
| 恢复备份 | 外部进程 | 停服 → 备份当前 → 替换数据库与 `media/` |

导入不整批回滚是刻意取舍：5000 行里有一条格式错误就整批失败，用户需要反复修；逐行提交配合逐行报错，允许「先导入能导的」。

## 8. 文件存储

- `MEDIA_ROOT = <BASE_DIR>/media`，通过 `MEDIA_URL=/media/` 由 Django 托管（生产可交给 Nginx）。
- 文件按业务线分目录：`contracts/car/`、`contracts/bike/`、`project-files/car/` 等。
- 文件名使用 UUID + 原扩展名，避免重名覆盖与中文路径问题；数据库只存**相对 `MEDIA_ROOT` 的 POSIX 路径**。
- 合同批量新增时多条记录共享同一物理文件；替换/移除/删除前先检查同表其他记录是否引用同一路径，避免误删伙伴文件。
- 下载前对 `realpath` 做 `commonpath` 校验，拒绝越出 `MEDIA_ROOT` 的路径；`Content-Length` 以磁盘实际大小为准。
- 上传限制：单文件 66MB，扩展名白名单排除 `html/svg/js` 等可执行内容。

## 9. 导出与导入

两块**完全独立**，只共用一份字段契约 `core/exports/contracts.py`：导出用它生成模板，导入用它核对表头。

```
core/exports/                  core/imports/
├── contracts.py  字段契约      ├── header.py    表头核对
├── excel.py      工作簿构建     ├── parsing.py   单元格解析
├── mixin.py      列表导出       ├── service.py   逐条写入
└── template.py   模板下载       └── views.py     导入接口
```

### 9.1 导出

| 端点 | 用途 | 限额 |
|------|------|------|
| `GET /api/{type}/export-excel/` | 每个列表自带的导出动作 | 5 万行 |
| `GET /api/{type}/template/` | 导入模板，只含表头与必填标记 | — |

**数据导出不另建查询**：直接用列表那一条链路 —— 同一个 `get_queryset()`（自带数据范围）、同一个 `filter_queryset()`（自带全部筛选与搜索）、同一个序列化器（自带派生字段）。因此导出的必然是用户当前看到的那一屏，不存在「列表看不到、导出全都有」或「列表能筛、导出筛不到」。

列由各 ViewSet 的 `EXPORT_COLUMNS` 声明，`core.tests.test_exchange_contracts` 会校验每个列名都在序列化器里，写错会直接测试失败。

**模板由字段契约生成**：列名、必填标记、示例值都挂在 `FieldSpec` 上，字段增减不会让示例错位（早前示例是三条硬编码数组，加一列就整体偏移）。

### 9.2 导入

两步，顺序固定：

1. **核对表头**（`core/imports/header.py`）
   上传文件的第 1 行必须与契约的列名集合完全一致：缺列、多列、重复列都拒绝，**整批不写库**，返回具体哪几列有问题。只比对集合不比对顺序——按列名取数，用户拖列不影响结果。
2. **逐条新增**（`core/imports/service.py`）
   每条都走页面新增的同一条路径：同一个序列化器、同一套字段校验、同一个数据范围判断，只是不需要手工填。页面上存不进去的值，导入也一定存不进去。导入只新增、不更新——命中判重键的行整行弃用，结果里报出行号。

事务边界是单行：某行失败只跳过该行并报出行号与原因，不影响其他行。

| 类型 | 重复行的判定 |
|------|--------------|
| 项目 | 按 `project_id` 命中则弃用该行 |
| 合同 | 按 `project_id + contract_code` 命中则弃用该行 |
| 结算 | 按项目/类型/周期/金额/收款方判重，命中弃用该行 |

弃用与失败分开统计：`skipped_count` 是「库里已有、这行没进」，`error_count` 是「这行数据本身有问题」。

限额：5000 行、10MB、解压后 100MB。支持的类型为项目、合同、结算各两条业务线；项目文件与杂项备查只有导出，没有导入。

导出统一做公式注入防护：单元格以 `= + - @` 开头时前置单引号。

## 10. 前端结构

| 路径 | 职责 |
|------|------|
| `src/api/index.js` | API 聚合出口；具体接口按业务域拆在 `api/*.js` |
| `src/utils/request.js` | Axios 实例、Token 注入、401 跳登录、错误提示 |
| `src/router/index.js` | 路由表与权限守卫（只隐藏入口，不承担安全） |
| `src/stores/user.js` | 当前用户、权限键、菜单显隐 |
| `src/layout/index.vue` | 侧边栏、顶栏、面包屑 |
| `src/views/` | 业务页面；`projects/` 是项目主数据页 |

前端权限判断只读取后端下发的 `can_*` 兼容键与权限矩阵，不自行推导范围。所有列表筛选、分页、导出参数与后端保持同一套字段名。

## 11. 跨语言重写的模块映射

| 本系统 | 目标语言建议 | 必须保持一致 |
|--------|--------------|--------------|
| `core/models.py` | 实体类 / ORM 模型 | 表名、列名、类型、可空、默认值、唯一约束 |
| `core/serializers.py` | DTO + 校验器 | 字段名、必填、错误消息语义、校验顺序 |
| `core/views/` | Controller / Handler | URL、HTTP 方法、状态码、响应结构 |
| `core/rbac.py` + `scoping.py` | 权限服务 + 查询拦截 | 权限键、范围算法、fail-closed |
| `core/exports/contracts.py` | 字段契约（模板列、必填、解析类型、示例） | 表头名称、判重键、限额、错误格式 |
| `core/authentication.py` | 认证中间件 | `Token <key>` 头、30 天有效期 |
| `frontend/` | 任意前端 | 可完全替换，只要遵守 API 契约 |

重写的详细步骤与验收清单见 [rewrite-guide.md](rewrite-guide.md)。
