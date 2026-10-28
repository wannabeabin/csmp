# 数据库设计文档 v2.0

> 充电桩合同结算管理系统 — 正式版数据库设计文档
>
> 本文档仅保留最终版结构，不含修改记录与版本变更历史。

---

## 第一部分：系统功能概述

本系统为充电桩业务管理平台，以项目（小区）为主数据，围绕合同、结算、项目投入三条业务线展开，同时管理项目文件、杂项备查与类型字典，覆盖从合同签订到费用结算再到回本分析的全流程。

### 1.1 功能模块一览

| 模块 | 功能说明 |
|------|----------|
| 合同管理 | 汽车合同与单车合同分别录入，支持批量新增/批量更新、合同文件上传、Excel 导入导出 |
| 结算管理 | 汽车结算与单车结算分别录入，收付双方各存名称/开户行/账号（文本快照），支持按条件导出 |
| 项目投入管理 | 汽车与单车固定成本登记（投入类型由类型字典维护），用于回本分析。回本起点取项目的建站时间（开始产生收入的时刻），不是某笔支出的到货日 |
| 项目文件管理 | 汽车与单车分别建表，一条记录挂一个小区的一份资料（产权证明、租赁合同、验收单等），记录签署双方与有效期，可上传电子件 |
| 杂项备查 | 公司级资料台账（证照、资质、保险单、往来函件），不关联小区，同样支持签署双方、有效期与电子件 |
| 类型字典 | 结算费用、投入类型、文件性质、备查类型四组可选值统一维护，业务表存外键，改名自动同步 |
| 往来单位管理 | 公司账户信息登记，作为结算/投入录入时的下拉候选，不被业务表引用 |
| 操作日志 | 全表增删改自动审计，记录操作人、操作类型、变更内容 |
| 用户权限管理 | 角色驱动的动作级权限：模块 × 动作 × 数据范围，支持多角色并集与授予上限 |
| Excel 导入导出 | 模板下载、批量导入、查询结果导出 |
| 首页看板 | 合同/结算统计汇总，数据可视化展示 |
| 合同到期预警 | 根据合同结束日期自动预警即将到期的合同 |

---

## 第二部分：数据库表结构

系统共 17 张物理数据表，另有 6 个抽象基类（`FileAttachment`、`BaseProject`、`BaseContract`、`BaseSettlement`、`BaseProjectInvestment`、`BaseProjectFile`）不生成物理表，其字段被子类完整继承。以下按业务分组说明；`BusinessPartner` 在 `models.py` 中定义在最前，为便于阅读放到项目之后。

> **通用约定**
>
> - 所有表均含 Django 自动生成的主键 `id`（`BigAutoField`，64 位自增；由 `DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'` 统一指定），下文字段表中不再重复列出。
> - 「类型」是与数据库无关的逻辑类型：`VARCHAR(n)`、`TEXT`、`INTEGER`、`BIGINT`、`DECIMAL(m,d)`、`BOOLEAN`、`DATE`、`DATETIME`、`JSON`。SQLite / PostgreSQL / MySQL 的物理类型由 ORM 自行映射。
> - 「必填」按业务口径：模型 `blank=False` 为「是」，`blank=True` 为「否」；`created_at` / `updated_at` 标为「系统自动」。
> - 字段表与索引表由 `python scripts/docs.py sync` 从 `core/models.py` 生成，**不要手改结构列**；「说明」列按字段名保留人工内容，可直接编辑。
> - 修改模型后运行 `python scripts/docs.py sync`，再运行 `python scripts/docs.py check` 验证；`scripts/check.sh` 已包含该检查。
> - 完整业务规则（状态机、校验顺序、权限算法、导入导出语义）见 [business-rules.md](business-rules.md)。

---

### 2.1 car_projects（汽车项目）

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

### 2.2 bike_projects（单车项目）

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

### 2.3 business_partners（往来单位）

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

### 2.4 car_contracts（汽车合同）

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

### 2.5 bike_contracts（单车合同）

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

### 2.6 car_settlements（汽车结算）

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

### 2.7 bike_settlements（单车结算）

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

### 2.8 business_types（类型字典）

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

### 2.9 car_project_investments（汽车项目投入）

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

### 2.10 bike_project_investments（单车项目投入）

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

### 2.11 car_project_files（汽车项目文件）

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

### 2.12 bike_project_files（单车项目文件）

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

### 2.13 misc_records（杂项备查）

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

### 2.14 roles（角色）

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

### 2.15 user_profiles（用户扩展）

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

### 2.16 password_reset_requests（密码重置申请）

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

### 2.17 operation_logs（操作日志）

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

## 第三部分：设计要点

### 3.1 抽象基类设计模式

系统使用六个抽象基类消除字段重复定义，子类完整继承基类全部字段：

| 抽象基类 | 子类 | 共用字段范围 |
|----------|------|-------------|
| `BaseProject` | `CarProject`、`BikeProject` | 平台小区ID、小区名称、标识、合作模式、公众号、运营公司、省市区地址、生命周期、建站/撤场时间 |
| `BaseContract` | `CarContract`、`BikeContract` | 合同索引：签约主体、合同编号与期限、押金、附件；条款细节见合同原件 |
| `BaseSettlement` | `CarSettlement`、`BikeSettlement` | 结算周期、费用类型、金额、收付双方、付款信息、录入人 |
| `BaseProjectInvestment` | `CarProjectInvestment`、`BikeProjectInvestment` | 项目信息、投入类型、金额、日期、收付双方、付款信息 |
| `BaseProjectFile` | `CarProjectFile`、`BikeProjectFile` | 文件性质、名称编号、签署双方、有效期、备注、附件、录入人 |
| `FileAttachment` | `BaseContract`、`BaseProjectFile`、`MiscRecord` | 附件四件套：原始文件名、存储路径、大小、上传时间 |

抽象基类设置 `abstract = True`，不生成物理表，子类各自生成独立的物理表。

### 3.2 角色驱动的动作级权限

权限不再由用户直接持有一组布尔开关，而是通过角色间接获得：

```
用户 --多对多--> 角色 --JSON 矩阵--> <模块>.<动作> = <范围>
```

- **动作级**：查看、新增、修改、删除、导入、导出分别授权，解决「能编辑就能删除」的粗粒度问题
- **范围内置**：每个权限值同时携带数据范围（none/own/dept/line/all），并在查询层真正落地过滤，不只是标记
- **多角色并集**：一个用户可同时是「财务」和「项目经理」，权限取各角色并集，范围取最大值
- **清空即失权**：`rbac_enabled=True` 后清空角色等于没有任何业务权限，不会回退到旧布尔位（否则「取消角色」反而提权）
- **兼容回退**：`rbac_enabled=False` 且无角色的老用户，权限仍由 25 个 `can_*` 布尔位推导，保证升级期间业务不中断

**范围落地**：`own` / `dept` 通过项目表的 `owner` 字段过滤，`all` 不过滤，`line` 在单业务线模块内等同 `all`。没有项目归属的模块（杂项备查、往来单位、类型字典、日志、用户）只支持 `none` / `all`，配成 `own` / `dept` 时返回空集而不是全部。

过滤统一在 `core/scoping.py` 实现，并覆盖全部查询出口：

| 出口 | 处理方式 |
|------|----------|
| 列表 / 详情 | `ScopedQuerysetMixin.get_queryset()` 按动作取范围 |
| 写入 | 序列化器 `_check_project_scope()` 校验目标项目在范围内 |
| 批量新增 | 整批校验 `project_ids`，越界返回 400，并指明第几条 |
| 导出 | `scope_queryset()` 与列表同一口径 |
| 下拉选项 | 复用 `get_queryset()` |
| 看板 | 按 `dashboard.view` 的范围取业务线项目 ID；缓存按用户区分，避免跨范围串数据 |
| 导入 | 已存在项目校验范围，新建项目自动归导入人 |

### 3.3 权限校验的两道防线

| 防线 | 位置 | 职责 |
|------|------|------|
| 动作级 | `HasActionPermission` + `PERM_MODULE` | 按 HTTP 方法与 ViewSet action 映射，决定「能不能做」 |
| 视图内校验 | 导入导出、密码重置、看板、到期预警 | 这些入口不是标准 ViewSet，需按业务线/模块单独判断 |

前端路由守卫只负责隐藏入口，不承担安全职责。任何登录用户都可以直接调 API，因此权限判断必须全部落在后端。

### 3.4 项目主数据单一来源

`car_projects` / `bike_projects` 是小区信息的唯一写入点。合同、结算、投入、项目文件四组业务表不再冗余存储 `project_name`、`province`、`city`、`district`、`address`，统一通过外键 `project`（`to_field='project_id'`）读取：

- **写入口唯一**：改名、搬迁只需改项目表一处，不会出现「合同里叫 A、结算里叫 B」的数据漂移
- **强制存在性**：创建合同/结算/投入/项目文件时，`project_id` 必须已在项目表登记，序列化器直接返回 400，杜绝凭空造项目
- **删除保护**：`ProjectViewSet.destroy()` 先逐表计数（合同/结算/投入/文件），有引用则返回 400 并列出各表条数；`on_delete=PROTECT` 作为并发写入的兜底，避免检查与删除之间的竞态
- **查询友好**：`project_id` 仍是平台字符串，`obj.project_id` 直接返回小区ID，无需二次取值；跨表查询用 `project__project_name`、`project__city`
- **历史快照取舍**：合同不再保留签约时的地址副本，以项目表当前值为准（业务数据为空时迁移成本最低；若后续需要留痕，应在合同表单独增加快照字段，而不是复用项目字段）
- **两条业务线互不关联**：汽车与电单车在平台上各自建站、独立发号，`car_projects` 与 `bike_projects` 之间不存在对应关系；两张表各自对 `project_id` 做唯一约束，跨表可重复。跨线统计（同一小区汽车+单车汇总）不在需求范围内，若日后需要，应新增统一的小区编码字段，而非用小区名模糊匹配

### 3.5 收付双方存文本快照，不引用往来单位

`business_partners` 只是一份「常用收付单位」清单，结算表与投入表**不引用它**，而是各自存 6 个纯文本列：

| 收款方 | 付款方 |
|--------|--------|
| `payee_name` 收款方名称 | `payer_name` 付款方名称 |
| `payee_bank_name` 收款开户行 | `payer_bank_name` 付款开户行 |
| `payee_bank_account` 收款账号 | `payer_bank_account` 付款账号 |

- **录入靠下拉，落库靠文本**：前端下拉选中后把三项填进表单，用户可再手改；确认提交后这 6 列就是死数据
- **历史不可变**：对方改名、换账户、甚至被停用或删除，都不会回写已录入的单据，对账时看到的就是当时那笔收付
- **无需回查**：列表、导出、按单位汇总直接读这 6 列，不再 JOIN 往来单位表
- **两侧同时存在**：一条记录就是一笔收付，`payee_*` 与 `payer_*` 可以同时有值，不互斥
- **全部可空**：历史数据补录、只有金额的草稿都能保存

### 3.6 db_constraint=False 软关联策略

业务表到项目表、录入人到用户表的 ForeignKey 与 OneToOneField 设置 `db_constraint=False`，不在数据库层创建物理外键约束；类型字典（`fee_type`、`investment_type`、`file_type`、`record_type`）保留真实外键，防止删掉仍被引用的类型：

- **优势**：避免外键约束导致的级联删除风险，数据迁移和批量导入更灵活，历史数据可先录入后补关联
- **关联维护**：关联关系在应用层通过 ORM 查询维护，`on_delete` 策略仍由 Django ORM 在应用层执行
- **适用场景**：业务表到项目表、录入人到用户表使用软关联，存在性、数据范围、撤场状态全部在应用层校验；结算与投入不保留 `contract_id`，单据只按小区归属

### 3.7 UUID 文件命名防重名

合同、项目文件、杂项备查三张表共用 `FileAttachment` 抽象基类的四个字段，**字段名统一**（不再有 `contract_file_*` 前缀），上传逻辑也只维护一份：

- `file_name`：用户上传时的原始文件名，用于前端展示与下载时的默认文件名
- `file_path`：相对 `MEDIA_ROOT` 的存储路径，UUID 命名，防止重名覆盖
- `file_size`：文件大小（字节），用于前端展示与 66MB 上限校验
- `file_uploaded_at`：文件上传时间

### 3.8 OperationLogMixin 自动审计

通过 Mixin 模式在视图层自动写入操作日志，无需在每个视图中手动调用：

- 记录操作类型：新增/修改/删除/文件上传/文件下载/文件移除
- 自动捕获操作人、用户名（冗余）、IP 地址
- `changes` 字段以 JSON 格式存储变更前后快照，支持详细对比
- `username` 冗余存储，确保用户账号删除后日志仍可追溯
- `record_desc` 存储可读描述（如合同编号+小区名），便于人工查阅

### 3.9 可空字段支持历史数据补录

大量字段设置 `blank=True, null=True`，允许为空：

- **日期字段**（如 `sign_date`、`paid_date`）：历史数据可能缺失，支持后续补录
- **付款信息字段**（如 `payment_method`、`payment_reference`）：未付款时自然为空
- **设计原则**：必填字段仅限业务上不可缺失的核心标识（如 `project`、`contract_code`、`period_start`、`fee_type`、`amount`、`title`、`file_type`、`record_type`），其余均允许为空以适应历史数据迁移

### 3.10 ExcelExportMixin 通用查询结果导出

通过 Mixin 模式实现通用的 Excel 导出能力：

- 查询结果导出：`export-excel` 走 `filter_queryset(get_queryset())`，与列表同一口径
- 列定义：各 ViewSet 声明 `EXPORT_COLUMNS` / `EXPORT_FILENAME`，表头与顺序由视图决定
- 模板下载在 `core/exports/template.py`、批量导入在 `core/imports/`，模板列与导入核对同源（`core/exports/contracts.py`），目前支持项目、合同、结算六类
- 权限控制：按模块的 `import` / `export` 权限键鉴权；旧布尔位仅在无角色且 `rbac_enabled=False` 时参与推导

---

## 第四部分：枚举与约束汇总

### 4.1 枚举字典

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

### 4.2 唯一约束

| 表 | 约束字段 | 条件 | 说明 |
|----|----------|------|------|
| `car_projects` / `bike_projects` | `project_id` | — | 业务主键，两条业务线各自唯一、互不关联 |
| `roles` | `code` | — | 角色编码唯一 |
| `business_types` | `name` + `scope` | — | 同一适用范围内名称唯一，不同范围可有同名「其他」 |
| `business_partners` | `name` + `bank_account` | `bank_account IS NOT NULL` | 同名同账号唯一；空账号由序列化器按「同名且都为空」拦截 |
| `user_profiles` | `user` | — | OneToOne，一个用户一条扩展记录 |
| `auth_user` | `username` | — | Django 内置表 |

### 4.3 写入约束总表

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

> 上表是摘要；每条规则的触发顺序、错误消息与 HTTP 状态码见 [business-rules.md](business-rules.md)。

### 4.4 实体关系图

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
