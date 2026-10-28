# 重写规格书（单文件版）

> 自动生成，**请勿手改**。源文件：`docs/architecture.md`、`docs/database.md`、`docs/business-rules.md`、`docs/api.md`、`docs/rewrite-guide.md`。
> 重新生成：`python scripts/docs.py bundle`。
> 分册版适合维护与查阅；本文件适合直接交给重写者或 AI，按顺序读完即可开工。

## 目录

- [1. 系统与领域模型](#1-系统与领域模型)
- [2. 数据库结构](#2-数据库结构)
- [3. 业务规则](#3-业务规则)
- [4. 权限与数据范围](#4-权限与数据范围)
- [5. API 契约](#5-api-契约)
- [6. 外部契约与数据迁移](#6-外部契约与数据迁移)
- [7. 验收清单](#7-验收清单)
- [8. 已知坑](#8-已知坑)

---

## 1. 系统与领域模型

### 1. 系统定位

一个单体的业务管理系统：Django 提供 REST API 与静态文件托管，Vue 3 单页应用作为前端。没有消息队列、没有微服务、没有独立缓存；数据库是唯一状态源，`media/` 目录存放附件。

适用规模：单团队、千级项目、十万级业务记录。所有写操作同步完成，导出与导入是仅有的长请求。

### 2. 分层与依赖方向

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

### 3. 目录职责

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

### 4. 双业务线设计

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

### 5. 领域模型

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

---

## 2. 数据库结构

### 第二部分：数据库表结构

系统共 17 张物理数据表，另有 6 个抽象基类（`FileAttachment`、`BaseProject`、`BaseContract`、`BaseSettlement`、`BaseProjectInvestment`、`BaseProjectFile`）不生成物理表，其字段被子类完整继承。以下按业务分组说明；`BusinessPartner` 在 `models.py` 中定义在最前，为便于阅读放到项目之后。

> **通用约定**
>
> - 所有表均含 Django 自动生成的主键 `id`（`BigAutoField`，64 位自增；由 `DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'` 统一指定），下文字段表中不再重复列出。
> - 「类型」是与数据库无关的逻辑类型：`VARCHAR(n)`、`TEXT`、`INTEGER`、`BIGINT`、`DECIMAL(m,d)`、`BOOLEAN`、`DATE`、`DATETIME`、`JSON`。SQLite / PostgreSQL / MySQL 的物理类型由 ORM 自行映射。
> - 「必填」按业务口径：模型 `blank=False` 为「是」，`blank=True` 为「否」；`created_at` / `updated_at` 标为「系统自动」。
> - 字段表与索引表由 `python scripts/docs.py sync` 从 `core/models.py` 生成，**不要手改结构列**；「说明」列按字段名保留人工内容，可直接编辑。
> - 修改模型后运行 `python scripts/docs.py sync`，再运行 `python scripts/docs.py check` 验证；`scripts/check.sh` 已包含该检查。
> - 完整业务规则（状态机、校验顺序、权限算法、导入导出语义）见 business-rules.md。

---

#### 2.1 car_projects（汽车项目）

| 项目 | 说明 |
|------|------|
| 表名 | `car_projects` |
| 中文名 | 汽车项目 |
| 用途 | 汽车充电桩项目（小区）主数据表，继承抽象基类 `BaseProject` 全部字段。合同、结算、投入、项目文件统一通过 `project_id` 关联本表，小区名称与省市区地址只在此维护 |

**字段表**

<!-- docs:fields:start table=car_projects -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| project_id | VARCHAR(50) | 是 | — | 平台建站生成的小区ID，**唯一且必填**；合同、结算、投入、文件都靠它关联，允许为空会造出挂不上业务数据的孤立项目 |
| project_name | VARCHAR(100) | 是 | — | 小区名称，不唯一（跨城市可能重名） |
| platform_tag | VARCHAR(50) | 否 | NULL | 平台标识，允许重复；NULL 表示未设置，接口层统一输出「未设置」 |
| cooperation_mode | VARCHAR(30) | 否 | NULL | 合作模式，自行标记；NULL 表示未设置，接口层统一输出「未设置」 |
| wechat_public | VARCHAR(50) | 否 | NULL | 平台公众号，如 66物联 |
| operating_company | VARCHAR(100) | 否 | NULL | 平台上的运营公司主体 |
| province | VARCHAR(30) | 否 | NULL | 省份 |
| city | VARCHAR(30) | 否 | NULL | 城市 |
| district | VARCHAR(30) | 否 | NULL | 区县 |
| address | VARCHAR(200) | 否 | NULL | 详细地址 |
| status | VARCHAR(20) | 是 | '运营中' | 状态，可选值：运营中/已撤场 |
| built_at | DATETIME | 否 | NULL | 建站时间，与平台系统保持一致（如 2023-12-09 09:38:47），按 Asia/Shanghai 存储 |
| end_at | DATETIME | 否 | NULL | 撤场时间 |
| owner | ForeignKey → auth_user | 否 | NULL | 项目负责人；数据范围取「本人 / 本部门」时按此字段过滤 |
| is_active | BOOLEAN | 是 | True | 启用 |
| remark | TEXT | 否 | NULL | 备注 |
| created_at | DATETIME | 系统自动 | 自动填充 | 本地创建时间（与平台建站时间区分） |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=car_projects -->

**索引**

<!-- docs:indexes:start table=car_projects -->
| 索引字段 | 说明 |
|----------|------|
| project_id | 唯一约束 + 关联查询 |
| project_name | 名称检索 |
| status | 按状态筛选 |
| city | 按城市筛选 |
| is_active | 按启用状态筛选 |
| wechat_public | 按公众号筛选 |
| operating_company | 按运营公司筛选 |
| owner | 按负责人筛选（数据范围 own/dept 的核心索引） |
<!-- docs:indexes:end table=car_projects -->

**表间关系**

- 被 `car_contracts`、`car_settlements`、`car_project_investments`、`car_project_files` 的 `project` 外键引用（`to_field='project_id'`，`db_constraint=False`）
- `owner` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`），数据范围过滤的锚点
- 删除时先按合同、结算、投入、项目文件四张业务表逐表计数（应用层），任一非零即拒绝并返回各表条数；`on_delete=PROTECT` 作为并发写入时的兜底

**状态流转（栈式退出）**

项目与合同是父子关系，退出顺序必须与进入顺序相反：**项目先进、合同后进；合同先终止、项目后撤场**。

- 项目改为「已撤场」时，若名下仍有「进行中」的合同，接口直接拒绝，并列出这些合同编号
- 名下有 0 份合同、或全部合同均已「已终止」，才允许撤场
- 项目处于「已撤场」期间，合同不能从「已终止」恢复为「进行中」（单条编辑与批量更新同口径）
- 项目改回「运营中」后，合同可以重新置为「进行中」（视为重新进场）

---

#### 2.2 bike_projects（单车项目）

| 项目 | 说明 |
|------|------|
| 表名 | `bike_projects` |
| 中文名 | 单车项目 |
| 用途 | 单车/电单车充电桩项目（小区）主数据表，继承抽象基类 `BaseProject` 全部字段，结构同 `car_projects` |

**字段表**

<!-- docs:fields:start table=bike_projects alias=car_projects -->
与 [2.1 car_projects](#21-car_projects汽车项目) 完全一致，此处不再重复。
<!-- docs:fields:end table=bike_projects alias=car_projects -->

> **号段说明**：汽车与电单车在平台上各自建站、独立发号，两张表的 `project_id` 属于两套独立号段，**数值相同不代表同一小区**。两条业务线完全独立运营，不做跨线关联，因此不需要小区映射字段。

**索引**

<!-- docs:indexes:start table=bike_projects alias=car_projects -->
与 `car_projects` 相同：`project_id`、`project_name`、`status`、`city`、`is_active`、`wechat_public`、`operating_company`、`owner`。
<!-- docs:indexes:end table=bike_projects alias=car_projects -->

**表间关系**

- 被 `bike_contracts`、`bike_settlements`、`bike_project_investments`、`bike_project_files` 的 `project` 外键引用（`to_field='project_id'`，`db_constraint=False`）

---

#### 2.3 business_partners（往来单位）

| 项目 | 说明 |
|------|------|
| 表名 | `business_partners` |
| 中文名 | 往来单位 |
| 用途 | 公司账户信息登记表，只作结算/投入录入时的下拉候选，不被任何业务表引用 |

**字段表**

<!-- docs:fields:start table=business_partners -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| name | VARCHAR(200) | 是 | — | 公司名称 |
| credit_code | VARCHAR(50) | 否 | NULL | 统一社会信用代码 |
| bank_name | VARCHAR(200) | 否 | NULL | 开户行 |
| bank_account | VARCHAR(50) | 否 | NULL | 账号 |
| address | VARCHAR(200) | 否 | NULL | 公司地址 |
| phone | VARCHAR(30) | 否 | NULL | 联系电话 |
| contact_person | VARCHAR(50) | 否 | NULL | 联系人 |
| remark | TEXT | 否 | NULL | 备注 |
| is_active | BOOLEAN | 是 | True | 启用 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=business_partners -->

**索引**

<!-- docs:indexes:start table=business_partners -->
| 索引字段 | 说明 |
|----------|------|
| name | 公司名称查询 |
| is_active | 按启用状态筛选 |
| bank_account | 账号检索、账号唯一性 |
| name + bank_account | **唯一约束**：同一公司同一账号只能一条（账号为空时不约束） |
<!-- docs:indexes:end table=business_partners -->

**唯一性**

- 公司名**允许重名**（不同分公司、同名主体）；「公司名 + 账号」才唯一
- 同一公司可以有多个账户（不同账号各一条）
- 公司名相同且都未填账号时，只允许一条（两条完全同名的记录无法区分）
- 数据库层为条件唯一约束（`bank_account IS NOT NULL` 时生效），空账号的重复由接口层拦截

**删除与停用**

- **不提供删除**：本表是长期维护的账户清单，误删后要重新录入统一社会信用代码、地址、联系人，改为停用即可
- 不再合作时改为**停用**，停用后不出现在下拉中
- 由于没有任何业务表引用本表，停用不影响历史单据；单据里存的名称、开户行、账号是文本，与本单位当前值无关

**表间关系**

- **无外键关系**。结算表与投入表各自用 3 个纯文本列存下收款方/付款方的名称、开户行、账号，
  录入时可从本表带出，保存后即固化，本表后续改名或换账户都不影响历史单据

---

#### 2.4 car_contracts（汽车合同）

| 项目 | 说明 |
|------|------|
| 表名 | `car_contracts` |
| 中文名 | 汽车合同 |
| 用途 | 汽车充电桩合同表，继承抽象基类 `BaseContract` 的全部字段 |

**字段表**

<!-- docs:fields:start table=car_contracts -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| project | ForeignKey → car_projects | 是 | — | 所属项目，`to_field='project_id'`（列名仍为 `project_id`），`db_constraint=False` 软关联；小区名称与地址统一取自项目表 |
| device_count | INTEGER | 是 | 0 | 设备数量 |
| party_a | VARCHAR(100) | 否 | NULL | 甲方（付款方） |
| party_b | VARCHAR(100) | 否 | NULL | 乙方（收款方） |
| party_c | VARCHAR(100) | 否 | NULL | 丙方 |
| contract_code | VARCHAR(50) | 是 | — | 合同编号 |
| contract_name | VARCHAR(200) | 否 | NULL | 合同名称 |
| contract_type | VARCHAR(30) | 是 | '项目合同' | 合同类型，可选值：项目合同/框架协议/补充协议/施工/借款/通知/撤场转让 |
| status | VARCHAR(20) | 是 | '进行中' | 状态，可选值：进行中/已终止。与项目状态（运营中/已撤场）区分：合同讲协议是否有效，项目讲点位是否在运营 |
| sign_date | DATE | 否 | NULL | 签订日期 |
| start_date | DATE | 否 | NULL | 开始日期 |
| end_date | DATE | 否 | NULL | 结束日期 |
| deposit_amount | DECIMAL(12,2) | 是 | 0 | 押金金额 |
| deposit_status | VARCHAR(20) | 是 | '未支付' | 押金状态，可选值：未支付/已支付/已退还 |
| deposit_paid_date | DATE | 否 | NULL | 押金支付日期 |
| deposit_return_date | DATE | 否 | NULL | 押金退还日期 |
| file_name | VARCHAR(255) | 否 | NULL | 合同文件名（用户上传时的原始文件名） |
| file_path | VARCHAR(500) | 否 | NULL | 合同文件路径（相对 MEDIA_ROOT，UUID 命名防重名） |
| file_size | BIGINT | 否 | NULL | 合同文件大小（字节） |
| file_uploaded_at | DATETIME | 否 | NULL | 合同文件上传时间 |
| remark | TEXT | 否 | NULL | 备注 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=car_contracts -->

**索引**

<!-- docs:indexes:start table=car_contracts -->
| 索引字段 | 说明 |
|----------|------|
| project | 外键索引（按项目关联查询） |
| contract_code | 按合同编号查询 |
| status | 按状态筛选 |
| end_date | 合同到期预警查询 |
<!-- docs:indexes:end table=car_contracts -->

**表间关系**

- `project` → `car_projects.project_id`（`db_constraint=False`，`on_delete=PROTECT`）
- 结算与投入只按 `project_id` 归属小区，不与合同建立关联；合同本身仍是结算依据，但系统不做单据级追溯

**写入规则**

- 新增合同校验三件事：项目存在、在当前用户数据范围内、项目未撤场
- 已撤场项目不再接受新合同（单条新增、批量新增、Excel 导入口径一致）；历史合同仍可编辑，否则撤场后无法把合同置为「已终止」
- 结算不受此限制：撤场后仍需登记尾款与质保期内的费用

---

#### 2.5 bike_contracts（单车合同）

| 项目 | 说明 |
|------|------|
| 表名 | `bike_contracts` |
| 中文名 | 单车合同 |
| 用途 | 单车/电单车充电桩合同表，继承抽象基类 `BaseContract` 的全部字段，结构同 `car_contracts` |

**字段表**

<!-- docs:fields:start table=bike_contracts alias=car_contracts -->
与 [2.4 car_contracts](#24-car_contracts汽车合同) 完全一致，此处不再重复。
<!-- docs:fields:end table=bike_contracts alias=car_contracts -->

**索引**

<!-- docs:indexes:start table=bike_contracts alias=car_contracts -->
与 `car_contracts` 相同：`contract_code`、`status`、`end_date`，以及外键 `project` 自带索引。
<!-- docs:indexes:end table=bike_contracts alias=car_contracts -->

**表间关系**

- 与结算、投入无关联，理由同汽车线

---

#### 2.6 car_settlements（汽车结算）

| 项目 | 说明 |
|------|------|
| 表名 | `car_settlements` |
| 中文名 | 汽车结算 |
| 用途 | 汽车项目结算表，继承抽象基类 `BaseSettlement` 的全部字段，按项目记录每期费用结算明细 |

**字段表**

<!-- docs:fields:start table=car_settlements -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| project | ForeignKey → car_projects | 是 | — | 所属项目，`to_field='project_id'`，`db_constraint=False` 软关联 |
| period_start | DATE | 是 | — | 结算开始日期 |
| period_end | DATE | 是 | — | 结算结束日期 |
| fee_type | ForeignKey → business_types | 是 | — | 费用类型，外键关联字典表；改名自动同步，删除受 PROTECT 保护 |
| amount | DECIMAL(12,2) | 是 | 0 | 金额（唯一统计口径；结算依据由平台/物业出具，系统只登记结果） |
| payee_name | VARCHAR(200) | 否 | NULL | 收款方名称（纯文本，非外键） |
| payee_bank_name | VARCHAR(200) | 否 | NULL | 收款开户行（纯文本，非外键） |
| payee_bank_account | VARCHAR(50) | 否 | NULL | 收款账号（纯文本，非外键） |
| is_paid | BOOLEAN | 是 | False | 是否已付 |
| paid_date | DATE | 否 | NULL | 付款日期 |
| payer_name | VARCHAR(200) | 否 | NULL | 付款方名称（纯文本，非外键） |
| payer_bank_name | VARCHAR(200) | 否 | NULL | 付款开户行（纯文本，非外键） |
| payer_bank_account | VARCHAR(50) | 否 | NULL | 付款账号（纯文本，非外键） |
| payment_method | VARCHAR(20) | 否 | NULL | 付款方式（银行转账/微信/支付宝/现金/其他） |
| payment_reference | VARCHAR(100) | 否 | NULL | 付款流水号（银行回单号/交易流水号，用于对账查证） |
| remark | TEXT | 否 | NULL | 备注 |
| created_by | ForeignKey → auth_user | 否 | NULL | 录入人，`db_constraint=False` 软关联 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=car_settlements -->

**收付信息规则**

- 一条单据记录**一笔收付**：收款方、付款方各存名称/开户行/账号 3 列，共 6 列，**全部可空**
- 这 6 列都是**纯文本，不引用任何外键**：前端下拉只是录入辅助，选中后把三项填进表单，确认录入即为死数据
- 往来单位后续改名、换账户都不回写历史单据；单据也不必回查往来单位表
- 6 列彼此独立，可单独修改或清空，互不连带

**索引**

<!-- docs:indexes:start table=car_settlements -->
| 索引字段 | 说明 |
|----------|------|
| project | 外键索引（按项目查询） |
| fee_type | 按费用类型筛选 |
| period_start | 按结算周期查询 |
| is_paid | 按付款状态筛选 |
| payee_name | 按收款方名称查询、对账 |
| payer_name | 按付款方名称查询、对账 |
| created_by | 外键自动索引（按录入人查询） |
<!-- docs:indexes:end table=car_settlements -->

**表间关系**

- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）— 录入人
- **收付双方没有外键**，与 `business_partners` 无引用关系

---

#### 2.7 bike_settlements（单车结算）

| 项目 | 说明 |
|------|------|
| 表名 | `bike_settlements` |
| 中文名 | 单车结算 |
| 用途 | 单车项目结算表，继承抽象基类 `BaseSettlement` 的全部字段，结构同 `car_settlements` |

**字段表**

<!-- docs:fields:start table=bike_settlements alias=car_settlements -->
与 [2.6 car_settlements](#26-car_settlements汽车结算) 完全一致，此处不再重复。
<!-- docs:fields:end table=bike_settlements alias=car_settlements -->

**索引**

<!-- docs:indexes:start table=bike_settlements alias=car_settlements -->
与 `car_settlements` 相同：`fee_type`、`project`、`created_by` 由外键自动建索引，另有 `period_start`、`is_paid`、`payee_name`、`payer_name` 四个显式索引。
<!-- docs:indexes:end table=bike_settlements alias=car_settlements -->

**表间关系**

- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）
- **收付双方没有外键**，与 `business_partners` 无引用关系

---

#### 2.8 business_types（类型字典）

| 项目 | 说明 |
|------|------|
| 表名 | `business_types` |
| 中文名 | 类型字典 |
| 用途 | 维护四组可选值：结算费用、投入类型、项目文件性质、杂项备查类型，用 `scope` 区分，支持新增、改名、排序、停用，无需改代码 |

**字段表**

<!-- docs:fields:start table=business_types -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| name | VARCHAR(30) | 是 | — | 类型名称，**在适用范围内唯一**；可修改，历史记录自动跟随 |
| scope | VARCHAR(20) | 是 | 'settlement' | 适用范围：settlement（结算）/ investment（投入）/ project_file（项目文件）/ misc（杂项备查）；创建后不可改 |
| sort_order | INTEGER | 是 | 0 | 排序，越小越靠前 |
| is_active | BOOLEAN | 是 | True | 停用后新录入不可选，历史记录仍显示 |
| remark | VARCHAR(200) | 否 | NULL | 备注 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=business_types -->

**设计说明**

- 四张业务表都用**外键**引用本表，只存 id 不存名称：改名后历史记录自动跟随，也不会出现「电费 / 电费 」这类同义异写把统计拆成两项

| 引用字段 | 所在表 | 取值 scope |
|---|---|---|
| `fee_type` | car_settlements / bike_settlements | `settlement` |
| `investment_type` | car_project_investments / bike_project_investments | `investment` |
| `file_type` | car_project_files / bike_project_files | `project_file` |
| `record_type` | misc_records | `misc` |

- `scope` 隔离四组值，下拉互不串台；写入时也校验类型是否匹配，拿结算的「电费」去建项目文件会直接拒绝
- 唯一约束是 **（名称 + 适用范围）**：各组都可能有「其他」，名称不能全局唯一
- `scope` 创建后不可修改：改了会让历史引用落到错误分组，需要调整时新建一条
- 已被任何业务表引用的类型不能删除（数据库层为 `PROTECT`），只能停用；停用只影响新建录入
- 初始数据：结算 4 项（电费、服务费、场地费、押金）、投入 2 项（施工费、资源费）、文件性质 1 项（结算表单）、备查类型 1 项（框架合同）。后两组只预置最常用的一项，其余类型（产权证明、租赁合同、检测报告、证照资质、保险单据等）由用户在「类型字典」页按需添加
- 管理员在「类型字典」页按四个标签页维护，新增时默认落在当前分组

**索引**

<!-- docs:indexes:start table=business_types -->
| 索引字段 | 说明 |
|----------|------|
| name + scope | **唯一约束**：同一适用范围内名称不可重复 |
| is_active | 下拉只取启用项 |
| sort_order | 列表排序 |
<!-- docs:indexes:end table=business_types -->

---

#### 2.9 car_project_investments（汽车项目投入）

| 项目 | 说明 |
|------|------|
| 表名 | `car_project_investments` |
| 中文名 | 汽车项目投入 |
| 用途 | 汽车充电桩项目投入表，继承抽象基类 `BaseProjectInvestment` 的全部字段，记录前期一次性固定成本和偶发性运维维修支出，用于回本分析 |

**字段表**

<!-- docs:fields:start table=car_project_investments -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| project | ForeignKey → car_projects | 是 | — | 所属项目，`to_field='project_id'`，`db_constraint=False` 软关联 |
| investment_type | ForeignKey → business_types | 是 | — | 投入类型，外键关联字典（`scope=investment`）；改名自动同步，删除受 `PROTECT` 保护 |
| amount | DECIMAL(12,2) | 是 | 0 | 金额 |
| paid_date | DATE | 否 | NULL | 付款日期（实际付款日期，历史数据可空）；回本起点取项目建站时间 |
| payee_name | VARCHAR(200) | 否 | NULL | 收款方名称（纯文本，非外键；供应商/施工方） |
| payee_bank_name | VARCHAR(200) | 否 | NULL | 收款开户行（纯文本，非外键） |
| payee_bank_account | VARCHAR(50) | 否 | NULL | 收款账号（纯文本，非外键） |
| payer_name | VARCHAR(200) | 否 | NULL | 付款方名称（纯文本，非外键；我方付款单位） |
| payer_bank_name | VARCHAR(200) | 否 | NULL | 付款开户行（纯文本，非外键） |
| payer_bank_account | VARCHAR(50) | 否 | NULL | 付款账号（纯文本，非外键） |
| payment_method | VARCHAR(20) | 否 | NULL | 付款方式（银行转账/微信/支付宝/现金/其他） |
| payment_reference | VARCHAR(100) | 否 | NULL | 付款流水号（银行回单号/交易流水号，用于对账查证） |
| remark | TEXT | 否 | NULL | 备注 |
| created_by | ForeignKey → auth_user | 否 | NULL | 录入人，`db_constraint=False` 软关联 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=car_project_investments -->

**索引**

<!-- docs:indexes:start table=car_project_investments -->
| 索引字段 | 说明 |
|----------|------|
| project | 外键索引（按项目查询） |
| investment_type | 外键索引（按投入类型筛选） |
| created_by | 外键自动索引 |
| payee_name | 按收款方名称查询、对账 |
| payer_name | 按付款方名称查询、对账 |
<!-- docs:indexes:end table=car_project_investments -->

**表间关系**

- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）
- **收付双方没有外键**，与 `business_partners` 无引用关系

---

#### 2.10 bike_project_investments（单车项目投入）

| 项目 | 说明 |
|------|------|
| 表名 | `bike_project_investments` |
| 中文名 | 单车项目投入 |
| 用途 | 单车/电单车充电桩项目投入表，继承抽象基类 `BaseProjectInvestment` 的全部字段，结构同 `car_project_investments` |

**字段表**

<!-- docs:fields:start table=bike_project_investments alias=car_project_investments -->
与 [2.9 car_project_investments](#29-car_project_investments汽车项目投入) 完全一致，此处不再重复。
<!-- docs:fields:end table=bike_project_investments alias=car_project_investments -->

**索引**

<!-- docs:indexes:start table=bike_project_investments alias=car_project_investments -->
与 `car_project_investments` 相同：`investment_type`、`payee_name`、`payer_name`、`created_by`，以及外键 `project` 自带索引。
<!-- docs:indexes:end table=bike_project_investments alias=car_project_investments -->

**表间关系**

- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）
- **收付双方没有外键**，与 `business_partners` 无引用关系

---

#### 2.11 car_project_files（汽车项目文件）

| 项目 | 说明 |
|------|------|
| 表名 | `car_project_files` |
| 中文名 | 汽车项目文件 |
| 用途 | 某个小区的一份资料：产权证明、租赁合同、验收单、检测报告等，继承抽象基类 `BaseProjectFile` 的全部字段 |

**字段表**

<!-- docs:fields:start table=car_project_files -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| project | ForeignKey → car_projects | 是 | — | 所属项目，`to_field='project_id'`，`db_constraint=False` 软关联；**必填**，一条记录只挂一个小区 |
| file_type | ForeignKey → business_types | 是 | — | 文件性质，`scope=project_file`；改名自动同步，删除受 `PROTECT` 保护 |
| title | VARCHAR(200) | 是 | — | 文件名称，如「XX 小区产权证」 |
| file_no | VARCHAR(50) | 否 | NULL | 文件编号，**不做唯一约束**（不同小区会重号） |
| party_a | VARCHAR(100) | 否 | NULL | 甲方；单方出具的文件（产权证、检测报告）填出具单位 |
| party_b | VARCHAR(100) | 否 | NULL | 乙方 |
| party_c | VARCHAR(100) | 否 | NULL | 丙方，三方协议才用 |
| file_date | DATE | 否 | NULL | 签署/出具日期 |
| valid_until | DATE | 否 | NULL | 有效期至；证照、租赁合同等有期限的文件填这里，便于到期提醒 |
| file_name | VARCHAR(255) | 否 | NULL | 用户上传时的原始文件名 |
| file_path | VARCHAR(500) | 否 | NULL | 存储路径（相对 MEDIA_ROOT），UUID 命名防重名 |
| file_size | BIGINT | 否 | NULL | 文件大小（字节） |
| file_uploaded_at | DATETIME | 否 | NULL | 文件上传时间 |
| remark | TEXT | 否 | NULL | 备注 |
| created_by | ForeignKey → auth_user | 否 | NULL | 录入人，`db_constraint=False` 软关联 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=car_project_files -->

**设计说明**

- 与合同表同构：**一条记录 = 一个项目 + 一份文件**，项目外键必填，不做「文件主表 + 关联表」的拆分，因此不会出现「有文件、没挂小区」的孤儿记录
- 一个小区有多份文件就是多条记录，不需要多对多关联表；同一份文件要给两个小区，就在两个小区各录一条，各自独立管理
- 签署双方三列**全部可空**：租赁合同、验收单这类型双方文件填甲方乙方，产权证、检测报告这类单方文件只填甲方（出具单位）
- 附件四列**全部可空**：纸质档案可以先登记元信息，扫描件后补
- 已撤场项目**禁止新增文件**，但历史文件仍可打开、改备注、下载
- 重新上传即覆盖：先落新文件再删旧文件，顺序反了会把附件弄丢
- 删除记录时同步删除磁盘文件（该表不存在多记录共用一份文件的情况）

**索引**

<!-- docs:indexes:start table=car_project_files -->
| 索引字段 | 说明 |
|----------|------|
| project | 外键索引（按项目查询） |
| file_type | 外键索引（按文件性质筛选） |
| file_no | 按编号检索 |
| file_date | 按签署日期查询 |
| valid_until | 到期提醒扫描 |
| created_by | 外键自动索引（按录入人查询） |
<!-- docs:indexes:end table=car_project_files -->

**表间关系**

- `project` → `car_projects`（`to_field='project_id'`，`db_constraint=False`，`on_delete=PROTECT`）
- `file_type` → `business_types`（`scope=project_file`，`on_delete=PROTECT`）
- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）

---

#### 2.12 bike_project_files（单车项目文件）

| 项目 | 说明 |
|------|------|
| 表名 | `bike_project_files` |
| 中文名 | 单车项目文件 |
| 用途 | 单车线项目资料，继承抽象基类 `BaseProjectFile` 的全部字段，结构同 `car_project_files` |

**字段表**

<!-- docs:fields:start table=bike_project_files alias=car_project_files -->
与 [2.11 car_project_files](#211-car_project_files汽车项目文件) 完全一致，此处不再重复。
<!-- docs:fields:end table=bike_project_files alias=car_project_files -->

**索引**

<!-- docs:indexes:start table=bike_project_files alias=car_project_files -->
与 `car_project_files` 相同：`project`、`file_type`、`created_by` 由外键自动建索引，另有 `file_no`、`file_date`、`valid_until` 三个显式索引。
<!-- docs:indexes:end table=bike_project_files alias=car_project_files -->

**表间关系**

- `project` → `bike_projects`（`to_field='project_id'`，`db_constraint=False`，`on_delete=PROTECT`）
- `file_type` → `business_types`（`scope=project_file`，`on_delete=PROTECT`）
- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）

---

#### 2.13 misc_records（杂项备查）

| 项目 | 说明 |
|------|------|
| 表名 | `misc_records` |
| 中文名 | 杂项备查 |
| 用途 | 公司级资料台账：营业执照、资质证书、保险单、办公租赁等，**不关联任何小区** |

**字段表**

<!-- docs:fields:start table=misc_records -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| record_type | ForeignKey → business_types | 是 | — | 类型，`scope=misc`；改名自动同步，删除受 `PROTECT` 保护 |
| title | VARCHAR(200) | 是 | — | 标题 |
| record_no | VARCHAR(50) | 否 | NULL | 编号 |
| party_a | VARCHAR(100) | 否 | NULL | 甲方 / 我方签约主体 |
| party_b | VARCHAR(100) | 否 | NULL | 乙方 / 对方单位 |
| party_c | VARCHAR(100) | 否 | NULL | 丙方，三方协议才用 |
| sign_date | DATE | 否 | NULL | 签署日期 |
| valid_until | DATE | 否 | NULL | 有效期至；证照、保险单到期需续期 |
| file_name | VARCHAR(255) | 否 | NULL | 用户上传时的原始文件名 |
| file_path | VARCHAR(500) | 否 | NULL | 存储路径（相对 MEDIA_ROOT） |
| file_size | BIGINT | 否 | NULL | 文件大小（字节） |
| file_uploaded_at | DATETIME | 否 | NULL | 文件上传时间 |
| remark | TEXT | 否 | NULL | 备注 |
| created_by | ForeignKey → auth_user | 否 | NULL | 录入人，`db_constraint=False` 软关联 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=misc_records -->

**设计说明**

- **没有 project 字段**：这类资料不属于任何一个小区，需要挂小区上的文件走「项目文件」两张表
- 因此也没有项目存在性校验与 own/dept 数据范围，权限只有 none / all 两档
- 签署三方与项目文件表一致，三方协议也能直接登记；三列全部可空
- 附件四列可空，与项目文件表一致

**索引**

<!-- docs:indexes:start table=misc_records -->
| 索引字段 | 说明 |
|----------|------|
| record_type | 外键索引（按类型筛选） |
| record_no | 按编号检索 |
| sign_date | 按签署日期查询 |
| valid_until | 到期提醒扫描 |
| created_by | 外键自动索引（按录入人查询） |
<!-- docs:indexes:end table=misc_records -->

**表间关系**

- `record_type` → `business_types`（`scope=misc`，`on_delete=PROTECT`）
- `created_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）

---

#### 2.14 roles（角色）

| 项目 | 说明 |
|------|------|
| 表名 | `roles` |
| 中文名 | 角色 |
| 用途 | 一组动作级权限的预设组合。用户可有多个角色，最终权限取并集（范围取最大值） |

**字段表**

<!-- docs:fields:start table=roles -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| code | VARCHAR(50) | 是 | — | 角色编码，**唯一**；内置角色为 admin / finance / operator / viewer |
| name | VARCHAR(50) | 是 | — | 角色名称 |
| description | VARCHAR(200) | 否 | NULL | 角色说明 |
| permissions | JSON | 否 | {} | 权限矩阵，键为 `<模块>.<动作>`，值为范围枚举；PostgreSQL 下为 jsonb，SQLite/MySQL 下为 text |
| is_system | BOOLEAN | 是 | False | 系统内置角色不可删除，编码不可修改 |
| sort_order | INTEGER | 是 | 0 | 展示顺序 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=roles -->

**permissions 结构**

```json
{
  "car_contracts.view": "all",
  "car_contracts.create": "own"
}
```

未列出的键即 `none`，**不落库**（保持矩阵精简）。

| 范围值 | 含义 |
|--------|------|
| `none` | 不允许，不写入矩阵 |
| `own` | 本人负责的项目 |
| `dept` | 本部门 |
| `line` | 本业务线 |
| `all` | 全部 |

**模块（16）**：dashboard、car_projects、bike_projects、car_contracts、bike_contracts、car_project_files、bike_project_files、car_settlements、bike_settlements、car_investments、bike_investments、misc、partners、logs、users、settings

**授予上限**

**用户管理的全部权限（`users.view / create / update / delete`）只留给超级管理员**：计算非超管权限时一律剔除，无论角色矩阵里怎么配。用户 CRUD、角色管理、密码重置处理随之只剩超管可用；`/api/users/options/` 负责人下拉保持登录可用。

授予子集规则（只能授出自己拥有的权限、`users.*` 不许授出、旧布尔位等同「全部」）仍保留在授予逻辑中，由单元级测试锁住，作为将来放开入口时的安全网。

**动作（6）**：view、create、update、delete、import、export

**索引**

<!-- docs:indexes:start table=roles -->
| 索引字段 | 说明 |
|----------|------|
| code | 唯一约束 |
| sort_order | 列表排序 |
<!-- docs:indexes:end table=roles -->

**表间关系**

- Role 通过 `UserProfile.roles` 与用户关联，中间表 `user_profiles_roles`

---

#### 2.15 user_profiles（用户扩展）

| 项目 | 说明 |
|------|------|
| 表名 | `user_profiles` |
| 中文名 | 用户扩展 |
| 用途 | 用户扩展信息表，一对一关联 Django 内置 `auth_user` 表；权限以角色为主，`can_*` 布尔位仅兼容保留 |

**字段表**

<!-- docs:fields:start table=user_profiles -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| user | OneToOne → auth_user | 是 | — | 用户（`on_delete=CASCADE`，`db_constraint=False`） |
| real_name | VARCHAR(50) | 否 | NULL | 真实姓名 |
| phone | VARCHAR(20) | 否 | NULL | 手机号 |
| department | VARCHAR(50) | 否 | NULL | 部门，数据范围取「本部门」时按此匹配 |
| roles | M2M → roles | 否 | — | 所属角色，权限取所有角色并集 |
| rbac_enabled | BOOLEAN | 是 | False | 启用角色权限。为 True 时权限完全由角色决定，清空角色即无权限 |
| can_view_dashboard | BOOLEAN | 是 | False | 查看首页看板（兼容保留，`rbac_enabled=False` 时才生效） |
| can_view_car_contracts | BOOLEAN | 是 | False | 查看汽车合同 |
| can_edit_car_contracts | BOOLEAN | 是 | False | 编辑汽车合同 |
| can_view_bike_contracts | BOOLEAN | 是 | False | 查看单车合同 |
| can_edit_bike_contracts | BOOLEAN | 是 | False | 编辑单车合同 |
| can_view_car_settlements | BOOLEAN | 是 | False | 查看汽车结算 |
| can_edit_car_settlements | BOOLEAN | 是 | False | 编辑汽车结算 |
| can_view_bike_settlements | BOOLEAN | 是 | False | 查看单车结算 |
| can_edit_bike_settlements | BOOLEAN | 是 | False | 编辑单车结算 |
| can_view_documents | BOOLEAN | 是 | False | 旧版项目文件查看位（已被 `car/bike_project_files` 取代，仅历史兼容） |
| can_edit_documents | BOOLEAN | 是 | False | 旧版项目文件编辑位（同上，仅历史兼容） |
| can_view_misc | BOOLEAN | 是 | False | 查看杂项备查 |
| can_edit_misc | BOOLEAN | 是 | False | 编辑杂项备查 |
| can_view_business_partners | BOOLEAN | 是 | False | 查看往来单位 |
| can_edit_business_partners | BOOLEAN | 是 | False | 编辑往来单位 |
| can_view_investments | BOOLEAN | 是 | False | 查看项目投入 |
| can_edit_investments | BOOLEAN | 是 | False | 编辑项目投入 |
| can_view_car_projects | BOOLEAN | 是 | False | 查看汽车项目 |
| can_edit_car_projects | BOOLEAN | 是 | False | 编辑汽车项目 |
| can_view_bike_projects | BOOLEAN | 是 | False | 查看单车项目 |
| can_edit_bike_projects | BOOLEAN | 是 | False | 编辑单车项目 |
| can_import | BOOLEAN | 是 | False | 批量导入 |
| can_export | BOOLEAN | 是 | False | 导出Excel |
| can_manage_users | BOOLEAN | 是 | False | 用户管理 |
| can_view_logs | BOOLEAN | 是 | False | 查看操作日志 |
| created_at | DATETIME | 系统自动 | 自动填充 | 创建时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=user_profiles -->

**索引**

<!-- docs:indexes:start table=user_profiles mode=free -->
无显式索引（OneToOne 关系自动创建唯一索引；多对多中间表由 Django 自动建索引）。
<!-- docs:indexes:end table=user_profiles mode=free -->

**表间关系**

- `user` → `auth_user`（`db_constraint=False`，`on_delete=CASCADE`，一对一）
- `roles` → `roles`（多对多，中间表 `user_profiles_roles`）

> **兼容说明**：`can_*` 布尔位是权限模型升级前的遗留字段。用户没有角色且 `rbac_enabled=False` 时，权限由这些布尔位推导；一旦分配角色（`rbac_enabled=True`），布尔位不再参与判断。等全部用户迁移完成后可删除这批字段。
>
> 默认值已全部改为 `False`：早期默认全开，新建账号在分配角色之前就拥有全部权限，与最小权限原则相反。存量数据保留库中原值，不受影响。

---

#### 2.16 password_reset_requests（密码重置申请）

| 项目 | 说明 |
|------|------|
| 表名 | `password_reset_requests` |
| 中文名 | 密码重置申请 |
| 用途 | 普通用户向管理员申请重置密码的工单表 |

**字段表**

<!-- docs:fields:start table=password_reset_requests -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| requester | ForeignKey → auth_user | 是 | — | 申请人（`on_delete=CASCADE`，`db_constraint=False`） |
| reason | TEXT(500) | 否 | NULL | 申请原因 |
| status | VARCHAR(20) | 是 | 'pending' | 状态，可选值：pending(待处理)/approved(已重置)/rejected(已拒绝) |
| temp_password | TEXT | 否 | NULL | 临时密码（Django signing 封装后存储，不保存明文；处理完成 7 天内可解密查看） |
| handled_by | ForeignKey → auth_user | 否 | NULL | 处理人（`on_delete=SET_NULL`，`db_constraint=False`） |
| handled_at | DATETIME | 否 | NULL | 处理时间 |
| handle_remark | TEXT(200) | 否 | NULL | 处理备注 |
| created_at | DATETIME | 系统自动 | 自动填充 | 申请时间 |
| updated_at | DATETIME | 系统自动 | 自动更新 | 更新时间 |
<!-- docs:fields:end table=password_reset_requests -->

**索引**

<!-- docs:indexes:start table=password_reset_requests -->
| 索引字段 | 说明 |
|----------|------|
| status | 按处理状态筛选待办 |
| requester | 按申请人查询 |
| created_at | 按申请时间排序 |
| handled_by | 外键索引 |
<!-- docs:indexes:end table=password_reset_requests -->

**表间关系**

- `requester` → `auth_user`（`db_constraint=False`，`on_delete=CASCADE`）
- `handled_by` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）

---

#### 2.17 operation_logs（操作日志）

| 项目 | 说明 |
|------|------|
| 表名 | `operation_logs` |
| 中文名 | 操作日志 |
| 用途 | 记录用户对各业务表的增删改操作，用于审计追溯。通过 `OperationLogMixin` 在视图层自动写入 |

**字段表**

<!-- docs:fields:start table=operation_logs -->
| 字段名 | 类型 | 必填 | 默认值 | 说明 |
|--------|------|------|--------|------|
| user | ForeignKey → auth_user | 否 | NULL | 操作人（`on_delete=SET_NULL`，`db_constraint=False`） |
| username | VARCHAR(150) | 是 | — | 操作人用户名（冗余存储，用户删除后仍可查） |
| action | VARCHAR(20) | 是 | — | 操作类型，可选值：create(新增)/update(修改)/delete(删除)/upload(文件上传)/download(文件下载)/remove_file(文件移除) |
| table_name | VARCHAR(50) | 是 | — | 表名，可选值：汽车/单车项目、合同、项目文件、结算、投入、杂项备查、往来单位、用户、角色、类型字典 |
| record_id | INTEGER | 是 | — | 记录ID（被操作的记录主键） |
| record_desc | VARCHAR(200) | 否 | NULL | 记录描述（记录的可读描述，如合同编号+小区名） |
| changes | TEXT | 否 | NULL | 变更内容（JSON 格式的变更前后快照） |
| ip_address | VARCHAR(50) | 否 | NULL | IP地址 |
| created_at | DATETIME | 系统自动 | 自动填充 | 操作时间 |
<!-- docs:fields:end table=operation_logs -->

**索引**

<!-- docs:indexes:start table=operation_logs -->
| 索引字段 | 说明 |
|----------|------|
| user | 按操作人查询 |
| action | 按操作类型筛选 |
| table_name | 按目标表筛选 |
| created_at | 按操作时间排序 |
| table_name + record_id | 按表+记录ID联合查询某条记录的全部操作历史 |
<!-- docs:indexes:end table=operation_logs -->

**表间关系**

- `user` → `auth_user`（`db_constraint=False`，`on_delete=SET_NULL`）
- `username` 冗余存储用户名，确保用户账号删除后日志仍可追溯

---

### 第四部分：枚举与约束汇总

#### 4.1 枚举字典

| 表.字段 | 可选值 | 说明 |
|---------|--------|------|
| `car_projects.status` / `bike_projects.status` | `运营中` / `已撤场` | 项目生命周期；撤场前必须终止全部进行中合同 |
| `car_contracts.status` / `bike_contracts.status` | `进行中` / `已终止` | 合同生命周期；项目撤场后不能从「已终止」恢复 |
| `car_contracts.contract_type` / `bike_contracts.contract_type` | `项目合同` / `框架协议` / `补充协议` / `施工` / `借款` / `通知` / `撤场转让` | 合同类型，默认「项目合同」 |
| `car_contracts.deposit_status` / `bike_contracts.deposit_status` | `未支付` / `已支付` / `已退还` | 押金状态，与金额、支付日期、退还日期联动 |
| `business_types.scope` | `settlement` / `investment` / `project_file` / `misc` | 类型字典的适用范围，四类下拉互不串台 |
| `password_reset_requests.status` | `pending` / `approved` / `rejected` | 待处理 / 已重置 / 已拒绝 |
| `operation_logs.action` | `create` / `update` / `delete` / `upload` / `download` / `remove_file` | 审计动作 |
| `operation_logs.table_name` | 16 张业务表名 | 审计目标表，详见模型 `TABLE_CHOICES` |

#### 4.2 唯一约束

| 表 | 约束字段 | 条件 | 说明 |
|----|----------|------|------|
| `car_projects` / `bike_projects` | `project_id` | — | 业务主键，两条业务线各自唯一、互不关联 |
| `roles` | `code` | — | 角色编码唯一 |
| `business_types` | `name` + `scope` | — | 同一适用范围内名称唯一，不同范围可有同名「其他」 |
| `business_partners` | `name` + `bank_account` | `bank_account IS NOT NULL` | 同名同账号唯一；空账号由序列化器按「同名且都为空」拦截 |
| `user_profiles` | `user` | — | OneToOne，一个用户一条扩展记录 |
| `auth_user` | `username` | — | Django 内置表 |

#### 4.3 写入约束总表

| 表 | 只能由接口写入的字段 | 受状态机/跨表规则限制 |
|----|----------------------|------------------------|
| 合同 | `file_name`、`file_path`、`file_size`、`file_uploaded_at` | 项目必须存在且在数据范围内；已撤场项目不能新增合同；押金四联自洽；开始日期 ≤ 结束日期 |
| 项目文件 | 附件四件套 | 项目必须存在且在数据范围内；已撤场项目不能新增文件；有效期 ≥ 签署日期 |
| 杂项备查 | 附件四件套 | 有效期 ≥ 签署日期；类型必须属于 `misc` |
| 结算 | `created_by` | 项目必须存在且在数据范围内；周期顺序；已付必须填付款日期；费用类型属于 `settlement` 且启用 |
| 投入 | `created_by` | 项目必须存在且在数据范围内；投入类型属于 `investment` 且启用 |
| 项目 | `created_at`、`updated_at` | `project_id` 创建后不可改；撤场时间 ≥ 建站时间；已撤场必须填撤场时间；撤场前合同全终止 |
| 类型字典 | `created_at`、`updated_at` | `scope` 创建后不建议修改；被引用时只能停用不能删除 |
| 操作日志 | 全部字段 | 只读，仅由审计 Mixin 写入 |

> 上表是摘要；每条规则的触发顺序、错误消息与 HTTP 状态码见 business-rules.md。

#### 4.4 实体关系图

```mermaid
erDiagram
    car_projects ||--o{ car_contracts : "project_id"
    car_projects ||--o{ car_settlements : "project_id"
    car_projects ||--o{ car_project_investments : "project_id"
    car_projects ||--o{ car_project_files : "project_id"

    bike_projects ||--o{ bike_contracts : "project_id"
    bike_projects ||--o{ bike_settlements : "project_id"
    bike_projects ||--o{ bike_project_investments : "project_id"
    bike_projects ||--o{ bike_project_files : "project_id"

    business_types ||--o{ car_settlements : "fee_type"
    business_types ||--o{ bike_settlements : "fee_type"
    business_types ||--o{ car_project_investments : "investment_type"
    business_types ||--o{ bike_project_investments : "investment_type"
    business_types ||--o{ car_project_files : "file_type"
    business_types ||--o{ bike_project_files : "file_type"
    business_types ||--o{ misc_records : "record_type"

    auth_user ||--o{ car_projects : "owner"
    auth_user ||--o{ bike_projects : "owner"
    auth_user ||--o{ car_settlements : "created_by"
    auth_user ||--o{ bike_settlements : "created_by"
    auth_user ||--|| user_profiles : "user"
    user_profiles }o--o{ roles : "user_profiles_roles"
```

> 实线为数据库层真实外键；`business_partners` 与结算/投入之间是虚线，表示仅录入时参考、不建立引用。项目、录入人、角色等外键为 `db_constraint=False` 的软关联，关系由应用层维护。

---

## 3. 业务规则

### 1. 项目（小区）

| 规则 | 触发 | 违反时 |
|------|------|--------|
| `project_id` 必填、去首尾空格、全表唯一 | 新增/修改 | 400 `请填写小区ID` / `该小区ID已存在` |
| `project_id` 创建后不可修改 | 修改 | 400 `小区ID创建后不可修改；如需更换编号，请新建项目并把业务数据迁过去` |
| `end_at >= built_at` | 新增/修改 | 400 `撤场时间不能早于建站时间` |
| 状态为「已撤场」必须填 `end_at` | 新增/修改 | 400 `项目状态为「已撤场」时必须填写撤场时间` |
| 撤场前名下不能有「进行中」合同 | 运营中 → 已撤场 | 400 `该项目还有 N 份进行中的合同（编号…），请先全部终止后再撤场`，最多列 5 个编号 |
| 新建时 `owner` 缺省为当前用户 | 新增 | — |
| 删除前逐表计数合同、结算、投入、项目文件 | 删除 | 400 `该项目已被 X 条合同、Y 条结算、Z 条投入、W 条文件记录引用，不能删除` |
| 名称、省市区、地址只在此维护 | 合同/结算/投入/文件读取 | 业务表不冗余存储，改名自动跟随 |

实现：`core/serializers.py:114-177`、`core/views/projects.py:52-110`。

#### 状态机

```text
运营中 ──(撤场：合同全部已终止 + 填撤场时间)──► 已撤场
   ▲                                              │
   └──────────(改回运营中)────────────────────────┘
```

- 撤场是「栈式退出」：项目先进、合同后进；合同先终止、项目后撤场。
- 已撤场期间，合同不能从「已终止」恢复为「进行中」；项目改回运营中后可以恢复。
- 已撤场项目禁止新增合同、项目文件；结算与投入不受限制——撤场后仍需登记尾款、质保期费用和历史固定成本。历史记录仍可查看、改备注、下载附件。

### 2. 合同

| 规则 | 违反时 |
|------|--------|
| 项目必须已在项目表登记 | 400 `项目不存在，请先在项目表中创建该项目` |
| 项目必须在当前用户数据范围内（先判范围，再判状态） | 400 `该项目不在你的数据范围内` |
| 新增或换项目时，目标项目不能是「已撤场」 | 400 `项目「XX」已撤场，不能新增合同` |
| `start_date <= end_date` | 400 `结束日期不能早于开始日期` |
| 押金状态非「未支付」时金额必须 > 0 | 400 `押金状态不是「未支付」时，押金金额必须大于 0` |
| 押金「已支付」/「已退还」必须有支付日期 | 400 `押金已支付或已退还时必须填写支付日期` |
| 押金「已退还」必须有退还日期 | 400 `押金已退还时必须填写退还日期` |
| 退还日期不能早于支付日期 | 400 `押金退还日期不能早于支付日期` |
| 合同从「已终止」恢复「进行中」时，目标项目不能已撤场 | 400 `项目已撤场，合同不能恢复为「进行中」` |
| 附件四件套只读，只能通过上传接口写 | PATCH 传入会被忽略 |
| `device_count >= 0`，`deposit_amount >= 0` | 400 字段错误 |

实现：`core/serializers.py:225-299`。

> 押金四联是财务对账的基础：只改状态不填日期，会让「已支付」「已退还」成为无法核对的空壳，按状态汇总的报表全部失真。

### 3. 结算

| 规则 | 违反时 |
|------|--------|
| 项目必须存在且在数据范围内 | 400 `项目不存在…` / `该项目不在你的数据范围内` |
| `period_start <= period_end` | 400 `结算结束日期不能早于开始日期` |
| `is_paid=true` 必须有 `paid_date` | 400 `标记为已付时必须填写付款日期` |
| 费用类型必须属于 `scope=settlement` | 400 `该类型不适用于结算` |
| 费用类型必须启用 | 400 `该费用类型已停用，请选择其他类型或先在「类型字典」中启用` |
| 编辑历史单据时允许保留已停用的原类型 | — |
| 字典中没有结算类型时给出引导 | 400 `还没有可用的结算费用类型，请先在「类型字典」中新增（适用范围选「结算」）` |
| `amount >= 0` | 400 字段错误 |
| `created_by` 仅创建时写入，修改不回写 | — |

列表的 `period_start` / `period_end` 筛选是**区间重叠**语义：结算结束 ≥ 所选起始，且结算开始 ≤ 所选结束。跨月单据不会被漏掉。

实现：`core/serializers.py:385-426`、`core/views/settlements.py:23-37`。

### 4. 项目投入

| 规则 | 违反时 |
|------|--------|
| 项目必须存在且在数据范围内 | 400 |
| 投入类型必须属于 `scope=investment` 且启用 | 400 `该类型不适用于投入` / `该投入类型已停用…` |
| 编辑时允许保留已停用的原类型 | — |
| `amount >= 0` | 400 |
| `paid_date` 可空（历史数据补录） | — |
| 回本起点取项目 `built_at`，不是某笔支出的付款日 | — |

投入的 `validate()` 是空实现（`core/serializers.py:478-479`），只有类型与项目规则。

### 5. 项目文件与杂项备查

| 规则 | 项目文件 | 杂项备查 |
|------|----------|----------|
| 项目必填、必须存在、在范围内 | 是 | 无项目字段 |
| 已撤场项目禁止新增文件 | 是 | — |
| 文件性质必须 `scope=project_file` 且启用 | 是 | — |
| 类型必须 `scope=misc` 且启用 | — | 是 |
| `valid_until >= file_date` / `sign_date` | 是 | 是 |
| 附件四件套只读 | 是 | 是 |
| 一条记录只挂一个小区，不做文件树 | 是 | — |

实现：`core/serializers.py:630-675`、`core/serializers.py:725-749`。

### 6. 类型字典

- `name + scope` 唯一；不同范围允许同名（例如两组都有「其他」）。
- 被业务表引用时不能删除（`on_delete=PROTECT`），只能停用。
- 停用只影响新建下拉，历史记录仍显示原名称。
- 改名自动同步历史单据（业务表存外键，不存名称）。
- `scope` 创建后不建议修改；修改会让已有记录落到错误分组。

### 7. 往来单位

- `name + bank_account` 唯一；`bank_account` 为空时不参与数据库唯一约束，由序列化器拦截「同名且都未填账号」。
- 同名不同账号允许（同一公司多个账户）。
- 不允许删除，只能停用：`400 往来单位不允许删除；如不再合作，请编辑并停用`。
- 业务表不引用本表，结算/投入只保存 6 个文本快照；本表改名、换账户不影响历史单据。

实现：`core/serializers.py:534-563`、`core/views/partners.py:53-63`。

### 8. 批量新增合同

```http
POST /api/car-contracts/batch-create/
fields: {"device_count": 10, ...}
project_ids: ["10001", "10002"]
files: <可选>
```

- `project_ids` 兼容 JSON 数组、逗号分隔字符串、单值；去重；丢弃空串与 `"null"`。
- 未知字段、只读字段整批 400，不静默忽略。
- 每条记录复用单条序列化器：押金、日期、撤场、范围全部生效。
- 全部校验通过后单事务写入；任一条失败整批回滚。
- 一份文件由多条记录共享；写入失败时回收已落盘文件。

实现：`core/views/contracts.py:77-220`。

### 9. 批量更新合同

```http
PUT /api/car-contracts/batch-update/
{"contract_code": "HT-2026-001", "update_all": false, "id": 123, "data": {...}}
```

- `update_all` 默认 `false`：只更新 `id` 指定的一条。同一编号可能在不同项目下有多份副本，未显式确认不批量覆盖。
- `update_all=true`：更新当前用户可见范围内所有同编号副本。
- `data` 只允许可写字段；只读字段、未知字段返回 400。
- 从已按范围裁剪的 QuerySet 出发，不能改到范围外的记录。
- `id` 与编号不匹配返回 400；编号不存在返回 404。
- 先全量校验再写，任一条失败整批不写。

实现：`core/views/contracts.py:222-320`、`core/serializers.py:316-329`。

### 10. 导入

导入只做**新增**。判重键命中已有记录时整行弃用：不写库、不更新已有记录，并在结果里报出行号与判重依据。这样导入不会成为绕过权限的隐形编辑通道——要改数据应该去页面上改。

| 规则 | 说明 |
|------|------|
| 仅 `.xlsx` | 其他格式解析失败 400 |
| 表头按名称匹配 | 调换列序不影响；缺必填列整批拒绝 |
| 第 2 行 `*` 开头视为标记行 | 删除标记行后数据从第 2 行开始也能正确读取 |
| 空行跳过 | 不计入 5000 行上限，不产生错误 |
| 单次最多 5000 个非空行 | 超限 400，提示分批 |
| 文件 ≤ 10MB、解压后 ≤ 100MB | 防压缩炸弹 |
| 空单元格丢弃 | 不写成 `0`/`False`，由模型默认值兜底；必填列留空该行报错 |
| 设备数必须整数 | 12.5 台报错，不截断 |
| 日期支持 `YYYY-MM-DD`、`YYYY/M/D`、Excel 日期 | 解析失败该行报错 |
| 账号、小区ID、合同编号去掉 Excel 的 `.0` 尾巴 | 避免账号变科学计数法、`10001.0` 查不到项目 |
| 项目按 `project_id` 判重 | 命中弃用该行，不新增也不改已有记录 |
| 合同按 `project_id + contract_code` 判重 | 同上 |
| 结算按项目/类型/周期/金额/收款方判重 | 同上；改过的金额算新记录，会新增一条 |
| 判重只看存在性 | 不读、不返回已有记录的内容 |
| 非 `all/line` 范围只能把负责人设为自己 | 否则该行报错 |
| 逐行提交 | 单行失败不影响其他行 |
| 弃用与失败分开计数 | `skipped_count` 是重复弃用，`error_count` 是数据有误 |
| 错误与弃用明细各最多返回 100 条 | 其余只计数 |

实现：`core/imports/header.py`（表头核对）、`core/imports/service.py`（逐条新增）。

**表头核对**：上传文件的列名集合必须与模板完全一致，缺列/多列/重复列整批拒绝，一条不写。
只比集合不比顺序——导入按列名取数，拖列不影响结果。

### 11. 删除与文件生命周期

| 对象 | 规则 |
|------|------|
| 项目 | 先计数合同/结算/投入/文件，任一非零拒绝；ORM `PROTECT` 兜底并发 |
| 合同 | 删除记录时删附件；若同一文件被同表其他记录引用（批量新增共享）则保留 |
| 项目文件 | 每条记录独占文件；删除时删物理文件 |
| 杂项备查 | 同上 |
| 类型字典 | `PROTECT`，被引用不能删除 |
| 往来单位 | 禁止删除，只能停用 |
| 用户 | 删除后项目的 `owner` 置空；无主项目只对 `all/line`/超管可见（**尚未实现「名下项目必须移交」保护**） |

替换附件：先落新文件、再删旧文件；顺序反了会在中途失败时丢失附件。移除附件同理，先清数据库字段再删物理文件，且先检查其他记录引用。

---

## 4. 权限与数据范围

### 12. 权限

#### 12.1 模型

```
用户 ──多对多──► 角色 ──JSON──► {"<模块>.<动作>": "<范围>"}
```

- 16 个模块，每个模块支持的动作不同（见 `core/rbac.py:43-60`）。
- 6 种动作：`view` / `create` / `update` / `delete` / `import` / `export`。
- 5 档范围：`none < own < dept < line < all`。
- 多角色取并集，同一键取最大范围。
- 一个键同时表达「能不能做」与「能对哪些数据做」。

#### 12.2 计算链（`core/rbac.py:259-303`）

```text
1. 未登录                          → {}
2. RBAC_ENABLED=false 且非超管      → 全部业务权限（剔除 users.*），范围 all
3. 超管                            → 全量矩阵
4. 有角色                          → 所有角色矩阵并集（取最大范围）
5. 无角色且 rbac_enabled=true       → {}（清空角色即失权）
6. 无角色且 rbac_enabled=false      → 由 25 个 can_* 布尔位推导
7. 最后一步                         → 无条件删除 users.* 四个键
```

第 6 条是升级兼容策略；第 7 条确保用户与角色管理永远只属于超管。

#### 12.3 授予上限（`core/role_api.py:69-101`）

- 非超管只能授出自己拥有的权限，且范围不能高于自己。
- `users.*` 不可授出。
- 内置角色仅超管可修改。
- 已有用户的角色不可删除。
- 更新角色时：保持不变或降权放行；新增键或抬高范围拒绝。

#### 12.4 数据范围落地（`core/scoping.py`）

| 范围 | 项目表 | 合同/结算/投入/项目文件 |
|------|--------|--------------------------|
| `all` | 不过滤 | 不过滤 |
| `line` | 不过滤（单业务线内等同 all） | 不过滤 |
| `own` | `owner = 当前用户` | `project_id IN (自己负责的项目)` |
| `dept` | `owner.profile.department = 当前用户部门` | 同上 |
| `none` | 空集 | 空集 |

- 「部门」取 `UserProfile.department`，不是 Django Group；未填部门 → 空集（不是全部）。
- 范围取自**本模块**，不回落项目模块。否则「合同本人可见」会退化成「项目全部可见」。
- 无项目归属的模块（杂项、往来单位、类型字典、日志、用户）只支持 `none` / `all`；配成 `own` / `dept` 返回空集。
- 覆盖出口：列表与详情、写入校验、批量新增、批量更新、导出、下拉选项、看板、导入范围校验。
- 数据范围外的详情返回 404，不返回 403。

> `MODULE_SCOPES` 对业务模块使用默认 `['none','own','dept','all']`，矩阵编辑器不下发 `line`；`line` 在计算层仍被接受并按 `all` 处理。这是当前实现与「5 档范围」文案的唯一差异，重写时可选择补齐下拉或彻底移除 `line`。

#### 12.5 fail-closed

- 视图未声明 `PERM_MODULE` 且无旧权限位 → 拒绝（403），不默认放行。
- 未登记的自定义 action：读操作按 `view`，写操作按 `update`。
- 登录、健康检查、API 文档显式 `AllowAny`，其余默认要求认证。

实现：`core/permissions.py:58-110`。

### 13. 审计

| 动作 | 记录内容 |
|------|----------|
| 新增 | 操作人、表名、记录 ID、可读描述 |
| 修改 | 变更前后差异（只记变化的字段） |
| 删除 | 删除前完整快照 |
| 上传/下载/移除文件 | 操作人、记录 ID、描述 |

- `username` 冗余存储，用户删除后日志仍可追溯。
- 外键快照记业务值（`project_id`）或名称（费用类型），不记自增 id。
- `created_at` / `updated_at` 不参与差异比较。
- 审计写入失败只记 warning，不影响主业务。
- IP 取值：只有设置 `REQUEST_NUM_PROXIES > 0` 时才采信 `X-Forwarded-For`，并按层数从右往左取；否则用 `REMOTE_ADDR`。

实现：`core/platform/audit.py`（Mixin）、`core/models.py:1058-1131`（`OperationLog.log`）。

### 14. 规则一致性矩阵

| 规则 | 前端 | 序列化器 | 视图/权限 | 数据库 |
|------|------|----------|-----------|--------|
| 必填、长度、枚举 | 表单校验 | DRF 字段 | — | NOT NULL |
| 日期顺序 | 提示 | `validate` | — | — |
| 押金四联 | 联动提示 | `validate` | — | — |
| 项目存在性 | 下拉限制 | `validate_project_id` | 范围校验 | 软外键 |
| 数据范围 | 菜单/列表 | 写入校验 | `scope_queryset` | — |
| 撤场前置 | 按钮禁用 | `validate` | — | — |
| project_id 不可变 | 输入框只读 | `validate` | — | 唯一约束 |
| 唯一约束 | 提示 | 友好报错 | — | UNIQUE |
| 删除保护 | 确认框 | — | 计数 | PROTECT（部分） |
| 文件引用共享 | — | — | 引用检查 | — |
| 审计 | — | — | Mixin | — |

前端只做体验，不作为安全边界。

---

## 5. API 契约

### 1. 认证

#### 登录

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

#### 携带令牌

```http
Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
```

令牌默认 30 天有效，每次登录会刷新签发时间；过期后自动删除并返回 401。可通过 `TOKEN_TTL_DAYS` 调整，`0` 表示不过期。

#### 其他认证端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/logout/` | 删除当前令牌 |
| GET | `/api/auth/userinfo/` | 返回与登录相同的 `user / permissions / matrix / roles` |
| PUT | `/api/auth/userinfo/` | 修改 `real_name`、`email`；带 `old_password` + `new_password` 时改密并作废全部令牌 |

登录与密码重置按 `10/min` 限流（`DEFAULT_THROTTLE_RATES`）。

### 2. 统一约定

#### 分页

列表接口默认每页 20 条，支持 `page` 与 `page_size`（上限 200）：

```json
{"count": 128, "next": "http://host/api/car-contracts/?page=2", "previous": null, "results": []}
```

#### 错误响应

| 状态码 | 场景 | 响应体 |
|--------|------|--------|
| 400 | 字段校验失败 | `{"field_name": ["错误消息"]}` 或 `{"non_field_errors": ["..."]}` |
| 400 | 业务流程失败（导入、批量、导出超限） | `{"error": "可读消息"}` |
| 401 | 未登录或令牌过期 | `{"detail": "身份认证信息未提供。"}` |
| 403 | 无模块动作权限 | `{"detail": "没有操作权限"}` |
| 404 | 记录不存在或不在数据范围内 | `{"detail": "未找到。"}` |

> 数据范围外的记录按 404 处理，不返回 403，避免通过状态码探测他人数据是否存在。

#### 通用查询参数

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

### 3. 端点总表

动作权限指该端点要求的 `<模块>.<动作>`；`view` 为查看，`create` 为新增，`update` 为修改，`delete` 为删除。

#### 3.1 项目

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

#### 3.2 合同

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

#### 3.3 结算与投入

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/car-settlements/` | `car_settlements.view` / `.create` | 列表 / 新增；`created_by` 自动写 |
| GET/PUT/PATCH/DELETE | `/api/car-settlements/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| GET | `/api/car-settlements/export-excel/` | `car_settlements.export` + `view` | 导出 |
| GET/POST | `/api/car-investments/` | `car_investments.view` / `.create` | 列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/car-investments/{id}/` | 对应动作 | 详情 / 修改 / 删除 |
| GET | `/api/car-investments/export-excel/` | `car_investments.export` + `view` | 导出 |

`bike-settlements`、`bike-investments` 同构。

#### 3.4 项目文件与杂项备查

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

#### 3.5 往来单位与类型字典

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET/POST | `/api/business-partners/` | `partners.view` / `.create` | 列表 / 新增 |
| GET/PUT/PATCH/DELETE | `/api/business-partners/{id}/` | 对应动作 | 详情 / 修改 / 删除（不可删，只能停用） |
| GET | `/api/business-partners/active/` | `partners.view` | 启用项下拉 |
| GET | `/api/business-partners/export-excel/` | `.export` + `view` | 导出 |
| GET/POST | `/api/business-types/` | `settings.view` / `.create` | 类型字典列表 / 新增；`scope` 必填 |
| GET/PUT/PATCH/DELETE | `/api/business-types/{id}/` | 对应动作 | 详情 / 改名 / 排序 / 停用 |

#### 3.6 用户、角色与元数据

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

#### 3.7 审计、看板与预警

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/operation-logs/` | `logs.view` | 日志列表 |
| GET | `/api/operation-logs/{id}/` | `logs.view` | 日志详情 |
| GET | `/api/operation-logs/by-table/` | `logs.view` | 按 `table_name` + `record_id` 查某条记录的历史 |
| GET | `/api/operation-logs/export-excel/` | `logs.export` + `view` | 导出 |
| GET | `/api/dashboard/` | `dashboard.view` | 统计汇总；范围取 `dashboard.view` |
| GET | `/api/warning/contract-expiry/` | 登录即可 | 到期合同；`days` 默认取 `CONTRACT_EXPIRE_WARNING_DAYS`（60） |
| GET | `/api/health/` | 无需认证 | 探活；数据库不可用返回 503 |

#### 3.8 密码重置

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| POST | `/api/password-reset/request/` | 登录即可 | 提交申请 `{reason}` |
| GET | `/api/password-reset/list/` | 仅超管 | 申请列表；7 天内可查看临时密码 |
| POST | `/api/password-reset/{id}/handle/` | 仅超管 | 处理 `{action: "approve"\|"reject", remark}` |

#### 3.9 模板与导入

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

### 4. 批量新增合同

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

### 5. 批量更新合同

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

### 6. 文件接口

#### 上传 / 替换

```http
POST /api/car-contracts/{id}/upload-file/
Content-Type: multipart/form-data

file: <二进制>
```

- 单文件上限 66MB（`DATA_UPLOAD_MAX_MEMORY_SIZE` / 视图校验）。
- 扩展名白名单：常见文档、图片、压缩包；拒绝 `html`、`svg`、`js` 等可执行内容。
- 存储名 `UUID + 原扩展名`，数据库记录原始文件名、相对路径、字节数、上传时间。
- 替换时先落新文件，再删旧文件；旧文件若被同表其他记录引用则保留。

#### 下载

```http
GET /api/car-contracts/{id}/download-file/
```

返回二进制流，`Content-Disposition: attachment; filename*=UTF-8''...`；`Content-Length` 取磁盘实际大小。路径经 `realpath + commonpath` 校验，越界返回 404。

#### 移除

```http
POST /api/car-contracts/{id}/remove-file/
```

清空四件套并删除物理文件；若文件被同表其他记录引用，只清空当前记录，不删物理文件。

### 7. 导入协议

#### 模板结构

| 行 | 内容 |
|----|------|
| 第 1 行 | 表头，按名称匹配 |
| 第 2 行 | `*必填` 标记行（可删除；删除后数据从第 2 行开始） |
| 第 3 行起 | 用户数据 |

示例写在 A1 单元格批注里，不占数据行。账号列设为文本格式，避免 Excel 转科学计数法。

#### 限额

| 项 | 上限 | 超限响应 |
|----|------|----------|
| 单次非空数据行 | 5000 | 400 `单次最多导入 5000 行，请分批导入` |
| 上传文件大小 | 10MB | 400 |
| xlsx 解压后总大小 | 100MB | 400（防压缩炸弹） |
| 返回错误条数 | 100 | 其余只计数 |

#### 判重与新增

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

#### 响应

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

### 8. 导出协议

- 列表导出复用列表筛选与数据范围，列定义由各 ViewSet 的 `EXPORT_COLUMNS` 决定。
- 单次上限 50000 行，超限返回 400，提示缩小筛选范围。
- 布尔值输出「是/否」；空值输出空字符串。
- 以 `= + - @` 开头的文本前置单引号，防公式注入。
- 文件名 `{模块名}_{YYYYmmdd_HHMMSS}.xlsx`，响应头做 UTF-8 编码。

---

## 6. 外部契约与数据迁移

### 3. 必须保持的外部契约

这些是「换实现不能换协议」的部分，改动会导致现有前端、脚本、历史数据失效。

#### 3.1 URL 与 HTTP

- 路径、方法、状态码照 api.md 第 3 节。
- 列表响应必须是 `{count, next, previous, results}`。
- 校验错误 400、未认证 401、无权限 403、范围外 404。
- 文件下载用 `Content-Disposition: attachment`，文件名 UTF-8 编码。

#### 3.2 字段名与枚举字面量

- JSON 字段名与数据库列名一致（`project_id`、`contract_code`、`payee_name`…）。
- 枚举值是中文或固定英文，不能翻译：
  - 项目状态：`运营中` / `已撤场`
  - 合同状态：`进行中` / `已终止`
  - 押金状态：`未支付` / `已支付` / `已退还`
  - 合同类型：`项目合同` / `框架协议` / `补充协议` / `施工` / `借款` / `通知` / `撤场转让`
  - 类型字典 scope：`settlement` / `investment` / `project_file` / `misc`
  - 密码重置状态：`pending` / `approved` / `rejected`
- 权限键：`<模块>.<动作>`，模块名照 `rbac.MODULES`，动作名 `view/create/update/delete/import/export`。

#### 3.3 文件路径

- 数据库存相对 `MEDIA_ROOT` 的 POSIX 路径，例如 `contracts/car/<uuid>.pdf`。
- 物理文件名是 UUID + 原扩展名；原始文件名单独存 `file_name`。
- 替换/移除/删除前必须检查同表其他记录是否引用同一路径。

#### 3.4 导入表头

表头文字是用户可见契约，必须逐字保留（含全角括号）：

- 项目：`小区ID`、`小区名称`、`标识`、`合作模式`、`公众号`、`运营公司`、`省份`、`城市`、`区县`、`详细地址`、`状态`、`建站时间`、`撤场时间`、`负责人(用户名)`、`启用(是/否)`、`备注`
- 合同：`小区ID`、`设备数量`、`甲方`、`乙方`、`丙方`、`合同编号`、`合同名称`、`合同类型`、`状态`、`签订日期`、`开始日期`、`结束日期`、`押金金额`、`押金状态`、`押金支付日期`、`押金退还日期`、`备注`
- 结算：`小区ID`、`结算开始日期`、`结算结束日期`、`费用类型`、`金额`、`收款方名称`、`收款开户行`、`收款账号`、`付款方名称`、`付款开户行`、`付款账号`、`是否已付(是/否)`、`付款日期`、`付款方式`、`付款流水号`、`备注`

这三行由 `core/tests/test_exchange_contracts.py` 逐字校验，与契约不一致会让测试失败。

完整顺序与是否必填见 `core/exports/contracts.py` 的 `PROJECT_FIELDS`、`CONTRACT_FIELDS`、`SETTLEMENT_FIELDS`，或直接下载模板。每个字段声明了列名、是否必填、解析类型与示例值。

### 6. 数据迁移

#### 6.1 同库迁移（推荐）

保留原数据库，只换应用层：

1. 新服务连接只读副本，先跑查询类接口对账。
2. 写操作双写或切流；对比两边的审计日志与统计结果。
3. 确认一致后切换读流量，再切写流量。
4. 保留旧服务一个版本周期，便于回滚。

优点：不需要搬数据，`project_id`、文件路径、审计记录原样保留。

#### 6.2 跨库迁移

1. 用 `python manage.py dumpdata core --indent 2 > core.json` 导出业务表（不含 `auth_user` 密码哈希时需单独处理）。
2. 目标库按 database.md 建表；注意：
   - SQLite 的 `JSON` 是 text，PostgreSQL 是 jsonb，MySQL 是 json。
   - `DECIMAL(12,2)` 在三种库上语义一致。
   - 布尔值在 MySQL 是 `tinyint(1)`。
   - 唯一约束的条件索引（`business_partners` 的 `bank_account IS NOT NULL`）在 MySQL 需要用生成列或应用层保证。
3. 迁移顺序：`auth_user` → `roles` → `user_profiles` → `car/bike_projects` → `business_types` → `business_partners` → 合同/结算/投入/项目文件/杂项 → 日志。
4. 附件单独复制 `media/`，保持相对路径不变。
5. 校验：每表行数、金额合计、`project_id` 无孤儿、附件路径全部存在。

#### 6.3 只导出业务数据

如果不打算保留审计日志与用户密码：

- 导出项目、合同、结算、投入、项目文件、杂项、类型字典、往来单位。
- 用户重建后，项目的 `owner` 需要按用户名重新映射。
- 审计日志可丢弃，或保留为只读历史表。

---

## 7. 验收清单

### 7. 验收清单

以下场景覆盖了最容易重写错的行为。每条都要在目标系统上跑一遍。

| # | 场景 | 期望 |
|---|------|------|
| 1 | 未登录访问 `/api/car-projects/` | 401 |
| 2 | 只有 `view` 权限的用户 POST 合同 | 403 `没有操作权限` |
| 3 | `own` 范围用户读取他人项目详情 | 404，不是 403 |
| 4 | `own` 范围用户把他人的 `project_id` 写进合同 | 400 `该项目不在你的数据范围内` |
| 5 | 有进行中合同的项目改为「已撤场」 | 400，列出合同编号 |
| 6 | 项目已撤场后新增合同 | 400 `项目「XX」已撤场，不能新增合同` |
| 7 | 合同押金状态改「已支付」但不填日期 | 400 |
| 8 | 合同结束日期早于开始日期 | 400 |
| 9 | 结算标记已付但不填付款日期 | 400 |
| 10 | 结算选一个 `scope=investment` 的类型 | 400 `该类型不适用于结算` |
| 11 | 删除有合同引用的项目 | 400，返回四表条数 |
| 12 | 删除被批量新增共享的合同附件 | 物理文件保留，其他记录仍可下载 |
| 13 | 上传 `.html` 文件 | 400，扩展名不允许 |
| 14 | 下载路径包含 `../` | 404 |
| 15 | 导入缺少「小区名称」列 | 400 `表头缺少必填列：小区名称` |
| 16 | 同一份合同导入两次 | 第二次整行弃用，不新增也不改已有记录 |
| 17 | 同一份结算导入两次 | 第二次弃用，金额不翻倍 |
| 18 | 导入第 5001 个非空行 | 400 `单次最多导入 5000 行` |
| 19 | 导出 50001 行 | 400，提示缩小范围 |
| 20 | `RBAC_ENABLED=false` 的普通用户访问用户管理 | 403 |
| 21 | 非超管给自己授 `users.update` | 拒绝或最终不生效 |
| 22 | 两个角色分别给 `own` 和 `dept` | 合并为 `dept` |
| 23 | 未填部门的用户配 `dept` 范围 | 列表为空，不是全部 |
| 24 | 合同批量新增中有一条项目不存在 | 整批 400，一条都不写 |
| 25 | 批量更新 `update_all=false` 且不传 `id` | 400 |

`python manage.py test` 里的后端测试是更细的行为基准；重写时可把它们当作规格文档逐条翻译。

---

## 8. 已知坑

### 8. 已知坑

1. **软外键不生效**：`db_constraint=False` 让数据库不拦孤儿记录。重写时如果加了真实外键，历史脏数据会导致迁移失败；建议保留应用层校验，或先清洗数据。
2. **`project_id` 不可变**：接口层必须显式拒绝，不能只靠前端只读。改号只能走受控命令，一改全改。
3. **文件共享引用**：合同批量新增的多条记录可能指向同一物理文件。删除任一条时不能直接删文件，必须先查引用。
4. **权限 fail-closed**：新增视图忘记声明权限时，默认必须拒绝。默认放行会让新接口对全体登录用户开放。
5. **数据范围取自本模块**：不能拿项目模块的范围去过滤合同。否则「合同本人可见」会变成「项目全部可见」。
6. **导入只新增，判重即弃用**：命中判重键的行整行丢弃，绝不更新已有记录——否则导入会变成绕过权限的隐形编辑通道。弃用要在结果里报出行号，不能静默吞掉。
7. **空单元格不写库**：不折成 `0`/`False`，由模型默认值兜底。用户想改某列必须页面编辑，不要把「清空」寄托在导入上。
8. **导入逐行提交**：不要为了「原子性」改成整批事务，否则一条坏数据会让 5000 行全部失败。
9. **押金四联**：金额、状态、支付日期、退还日期互相约束；只校验状态会造出无法对账的空壳。
10. **撤场是终态**：已撤场项目不能恢复合同为「进行中」，否则绕过「撤场前合同全终止」。
11. **导出公式注入**：以 `= + - @` 开头的文本必须转义，否则用户打开 Excel 会执行公式。
11. **时区**：数据库存 UTC，接口按 `Asia/Shanghai` 输出；`built_at` 是用户录入的平台时间，不要二次转换。
12. **`line` 范围**：计算层等同 `all`，但矩阵编辑器不下发该选项；重写时先决定保留还是移除，不要两套行为并存。

---
