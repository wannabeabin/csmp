# 充电桩合同与结算管理系统

自用的项目合同及结算管理系统，支持汽车充电桩和电单车两种业务线。

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Django 5.2 + Django REST Framework 3.18 |
| 前端 | Vue 3 + Vite + Element Plus |
| 数据库 | SQLite（默认）/ PostgreSQL / MySQL / MariaDB；达梦、人大金仓预留驱动接入（需自行补 `DATABASES` 配置） |
| 状态管理 | Pinia |
| 图表 | ECharts |
| Excel | openpyxl + xlsx |

## 功能模块

| 模块 | 说明 |
|------|------|
| 用户系统 | Token 登录、细粒度权限控制、密码重置申请 |
| 首页看板 | 数据概览、费用分布、状态分布、合同到期预警（默认 60 天，`CONTRACT_EXPIRE_WARNING_DAYS` 可调） |
| 项目管理 | 汽车/单车项目（小区）主数据，合同、结算、投入、项目文件统一关联，支持 Excel 批量导入平台数据 |
| 合同管理 | 汽车/单车合同、批量新增（一份合同多个项目）与批量更新、筛选搜索、Excel 导入导出、合同文件上传/下载 |
| 结算管理 | 汽车/单车结算、收付双方信息、Excel 导入导出 |
| 项目文件 | 汽车/单车分别建表，一条记录挂一个小区的一份资料，记录签署双方与有效期，可上传电子件 |
| 杂项备查 | 公司级资料台账（证照、资质、保险单等），不关联小区 |
| 类型字典 | 结算费用、投入类型、文件性质、备查类型四组可选值统一维护，改名不影响历史记录 |
| 项目投入 | 汽车/单车固定成本登记（投入类型由类型字典维护），用于回本分析 |
| 往来单位 | 公司账户信息登记，不区分收付角色；公司名+账号唯一，只停用不删除 |
| 操作日志 | 全表增删改与文件上传/下载自动审计，只读，不提供删除接口 |
| Excel 导出 | 业务列表查询结果一键导出；类型字典、用户、角色不提供导出 |
| 用户管理 | 用户增删改查、角色分配——整个模块只对超级管理员开放 |
| 角色权限 | 角色 CRUD 与「模块 × 动作 × 范围」矩阵，同样只对超级管理员开放 |

## 项目结构

```
.
├── manage.py                      # Django 入口
├── cli.py                         # 服务管理脚本（跨平台 Python）
├── config/                      # Django 项目配置
│   ├── settings.py
│   ├── urls.py
│   ├── startup.py               # 启动时的生产配置校验（不阻塞 migrate）
│   ├── wsgi.py
│   └── asgi.py
├── core/                        # 核心业务 App
│   ├── models.py                # 数据模型（17 张表 + 6 个抽象基类）
│   ├── serializers.py           # DRF 序列化器
│   ├── urls.py                  # 路由注册（ViewSet 与自定义端点）
│   ├── rbac.py                  # 权限矩阵、数据范围、内置角色
│   ├── scoping.py               # 查询层数据范围过滤
│   ├── permissions.py           # 动作级权限类
│   ├── views/                   # 视图层（按业务域拆分）
│   │   ├── common.py            # 范围过滤、审计、导出、上传下载 mixin
│   │   ├── projects.py          # 项目
│   │   ├── contracts.py         # 合同（含批量新增、文件上传）
│   │   ├── settlements.py       # 结算
│   │   ├── investments.py       # 投入
│   │   ├── files.py             # 项目文件
│   │   ├── misc.py              # 杂项备查
│   │   ├── partners.py          # 往来单位
│   │   ├── logs.py              # 操作日志
│   │   └── dashboard.py         # 首页看板
│   ├── auth_api.py              # 认证 API
│   ├── warning_api.py           # 合同到期预警
│   ├── import_export_api.py     # Excel 导入导出
│   ├── type_api.py              # 类型字典（四类用途共用）
│   ├── user_api.py              # 用户管理
│   ├── role_api.py              # 角色管理
│   ├── meta_api.py              # 权限矩阵、选项字典、日志表等元数据
│   ├── password_reset_api.py    # 密码重置
│   ├── admin.py                 # Admin 后台
│   └── management/commands/     # 管理命令
├── frontend/                    # 前端项目
│   ├── src/
│   │   ├── api/index.js         # API 封装
│   │   ├── router/index.js      # 路由 + 权限守卫
│   │   ├── stores/user.js       # 用户状态（Pinia）
│   │   ├── utils/request.js     # Axios 封装
│   │   ├── layout/index.vue     # 主布局
│   │   └── views/               # 页面组件（projects/ 为项目主数据页）
│   └── package.json
├── 数据库设计文档_v2.0.md        # 数据库设计文档（正式版）
└── requirements.txt             # Python 依赖
```

## 快速开始

### 环境要求

- Python >= 3.10
- Node.js >= 20.19（Vite 8 要求；22.x 需 >= 22.12）

### 方式一：使用服务管理脚本（推荐）

**双击运行（交互式菜单）：**

直接双击 `cli.py`（Windows 下关联 Python 即可），进入交互式菜单，输入数字选择功能：

```
============================================
  CSMP 充电桩合同与结算管理系统
  服务管理
============================================
  当前状态: 已停止
--------------------------------------------
  1. 启动服务
  2. 停止服务
  3. 重启服务
  4. 查看状态
  5. 备份数据（数据库 + 文件库）
  6. 恢复数据（数据库 + 文件库）
  7. 安装 / 更新依赖
  8. 检查环境
  9. 退出
============================================

请输入选项数字:
```

**命令行运行：**

```bash
python cli.py start     # 启动服务
python cli.py stop      # 停止服务
python cli.py restart   # 重启服务
python cli.py status    # 查看状态
python cli.py backup    # 备份数据库 + 文件库
python cli.py restore   # 恢复（交互选择）
python cli.py deps      # 检查/安装依赖
python cli.py check     # 只检查环境
```

脚本自动完成：安装依赖 → 构建前端 → 数据库迁移 → 收集静态文件 → 启动服务

首次启动若缺少 `.env`，脚本会自动生成一份（随机 `DJANGO_SECRET_KEY`、`DEBUG=False`、`ALLOWED_HOSTS=*`），无需手工复制。

> Windows / Linux / macOS 通用，需先安装 Python 3.10+
> 交互模式下操作完成后会提示按回车键返回，窗口不会一闪而过

### 方式二：手动启动

```bash
# 后端
cp .env.example .env                       # 手动启动需先准备配置（CLI 启动会自动生成）
pip install -r requirements.txt --break-system-packages
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8000

# 前端（项目统一使用 pnpm，锁文件为 pnpm-lock.yaml）
cd frontend
pnpm install
pnpm dev
```

### 初始管理员

**只有 `python cli.py start` 会自动创建**：首次启动时若库中没有超级管理员，`cli.py` 会创建一个：

- 用户名取环境变量 `CSMP_ADMIN_USERNAME`（默认 `admin`）
- 密码取 `CSMP_ADMIN_PASSWORD`；**未设置时随机生成，并在启动日志中只打印一次**
- 不再内置 `admin123` 这类固定口令，避免部署后被人直接用默认密码登录

| 环境变量 | 说明 |
|----------|------|
| `CSMP_ADMIN_USERNAME` | 初始超管用户名，默认 `admin` |
| `CSMP_ADMIN_PASSWORD` | 初始超管密码，留空则随机生成 |
| `CSMP_ADMIN_EMAIL` | 初始超管邮箱 |

> **Docker 部署不会自动创建超管**：镜像启动命令只执行 `migrate` + `gunicorn`，不包含 `_ensure_admin`。
> 首次部署后需手动创建：
>
> ```bash
> docker compose exec web python manage.py createsuperuser
> ```
>
> 首次登录后请立即修改密码。登录令牌默认 30 天过期，可通过 `TOKEN_TTL_DAYS` 调整。

## 服务管理

### 交互式菜单（推荐）

直接运行 `python cli.py` 或双击文件，通过数字菜单操作所有功能。

### 命令行

| 命令 | 说明 |
|------|------|
| `python cli.py start` | 启动服务（自动检查依赖、构建前端、迁移数据库） |
| `python cli.py stop` | 停止服务 |
| `python cli.py restart` | 重启服务 |
| `python cli.py status` | 运行状态、数据库与文件库大小、两类备份份数与最新一份 |
| `python cli.py backup [--db-only\|--files-only]` | 备份数据库与 `media/` 文件库（同一时间戳配对，保留最近 30 份） |
| `python cli.py restore [文件] [--db-only\|--files-only]` | 恢复数据库与文件库（危险操作，需输入 RESTORE，恢复前自动备份当前内容） |
| `python cli.py deps` | 按 `requirements.txt` 的哈希检查并安装 Python 依赖 |
| `python cli.py check` | 只检查环境（Python / 依赖 / Node / 前端 / 数据库 / 文件库 / 备份），不修改 |

## API 概览

| 模块 | 路径前缀 | 说明 |
|------|----------|------|
| 认证 | `/api/auth/` | 登录、登出、用户信息 |
| 项目 | `/api/car-projects/` `/api/bike-projects/` | 增删改查、下拉选项、Excel 导入导出 |
| 汽车合同 | `/api/car-contracts/` | 增删改查、批量新增/更新、按编号查询、文件上传/下载 |
| 单车合同 | `/api/bike-contracts/` | 同上 |
| 汽车结算 | `/api/car-settlements/` | 增删改查、收付双方信息、Excel 导入导出 |
| 单车结算 | `/api/bike-settlements/` | 同上 |
| 汽车投入 | `/api/car-investments/` | 固定成本登记 |
| 单车投入 | `/api/bike-investments/` | 同上 |
| 项目文件 | `/api/car-project-files/` `/api/bike-project-files/` | 增删改查、文件上传/下载/移除 |
| 杂项备查 | `/api/misc-records/` | 增删改查、文件上传/下载/移除 |
| 往来单位 | `/api/business-partners/` | 公司账户信息、启用项下拉 |
| 类型字典 | `/api/business-types/` | 四类适用范围（新增/改名/排序/停用） |
| 首页看板 | `/api/dashboard/` | 统计数据 |
| 到期预警 | `/api/warning/contract-expiry/` | 默认 60 天内到期合同，可传 `days` 覆盖 |
| 导入导出 | `/api/{type}/template/` `/import/` `/export/` | 模板下载、导入、导出 |
| Excel 导出 | `/api/{endpoint}/export-excel/` | 业务列表导出（类型字典、用户、角色不提供） |
| 用户管理 | `/api/users/` | 用户 CRUD、权限配置（仅超管；`/api/users/options/` 下拉除外） |
| 密码重置 | `/api/password-reset/request/` `/list/` `/<pk>/handle/` | 申请、列表、处理（列表与处理仅超管可用） |
| 操作日志 | `/api/operation-logs/` | 审计日志查询、按记录追溯 |
| 角色管理 | `/api/roles/` | 角色 CRUD、权限矩阵（仅超管） |
| 权限元数据 | `/api/meta/permission-matrix/` | 模块、动作、范围定义与本人授予上限；另有 `/api/meta/permissions/`、`/api/meta/business-types/`、`/api/meta/log-tables/` |
| 健康检查 | `/api/health/` | 探活，无需认证 |

### 在线文档

服务启动后可直接访问：

| 地址 | 说明 |
|------|------|
| `/api/docs/` | Swagger UI，可在线调试（点 Authorize 填 `Token <你的令牌>`） |
| `/api/redoc/` | ReDoc，适合阅读 |
| `/api/schema/` | OpenAPI 3 原始 schema（YAML） |

文档按「认证 / 项目 / 合同 / 结算 / 投入 / 文件 / 往来单位 / 看板 / 用户与角色 / 系统」分组。内网默认开启，公网部署建议设 `API_DOCS_ENABLED=false`。

## 数据库表

共 17 张物理表 + 6 个抽象基类：

| 表名 | 说明 |
|------|------|
| `car_projects` / `bike_projects` | 汽车/单车项目（小区）主数据 |
| `business_partners` | 往来单位（公司账户信息） |
| `car_contracts` / `bike_contracts` | 汽车/单车合同 |
| `car_settlements` / `bike_settlements` | 汽车/单车结算 |
| `car_project_investments` / `bike_project_investments` | 汽车/单车项目投入 |
| `car_project_files` / `bike_project_files` | 汽车/单车项目文件 |
| `misc_records` | 杂项备查（公司级资料） |
| `business_types` | 类型字典（四类用途共用） |
| `roles` | 角色与权限矩阵 |
| `user_profiles` | 用户扩展（权限配置） |
| `password_reset_requests` | 密码重置申请 |
| `operation_logs` | 操作日志（审计） |

详细字段说明见 [数据库设计文档 v2.0](数据库设计文档_v2.0.md)。

### 项目改号

`project_id` 是合同、结算、投入、项目文件关联项目的依据，界面上创建后不可修改。
确需改号（录错、平台重新发号、项目合并）时用命令，它在同一事务里把项目表与
四张引用表一起改：

```bash
# 先看影响面
python3 manage.py rename_project P0010 P010 --line car --dry-run

# 确认后执行
python3 manage.py rename_project P0010 P010 --line car
```

`--line` 必须指定：汽车与单车的编号是两套独立号段，同一个号在两边可能都存在。
命令会校验新旧编号、拒绝改到已存在的编号，并写一条操作日志。

## 导入说明

| 事项 | 说明 |
|------|------|
| 文件格式 | 仅支持 `.xlsx`（Excel 2007 及以上），单次最多 5000 行 |
| 表头 | 按表头名称匹配列，调换列序不影响；缺少必填列会整批拒绝 |
| 项目导入 | 按 `project_id` 匹配：已存在则**更新**；空单元格会被忽略，想清空某列需要重新录入，不能靠留空 |
| 合同导入 | 按 `project_id` + `contract_code` 业务键匹配：已存在则**更新**，重复导入同一份文件不会新增记录，结果保持一致 |
| 结算导入 | 按 `project_id` / 费用类型 / 结算周期 / 金额 / 收款方名称判重：命中的记录**跳过**，重复导入不会重复插入，金额不会翻倍 |
| 费用类型 | 结算导入按名称匹配「结算」分组的类型；同名类型属于不同分组时不会取错 |
| 负责人 | 项目导入的「负责人(用户名)」填登录用户名；只有「全部 / 单业务线」范围的用户可以把项目指派给别人，本人 / 本部门范围只能填自己 |
| 导出文件 ≠ 模板 | 列表导出是报表（含小区名称、省份/城市、负责人展示名等列），列标签与模板不完全一致；拿导出文件回导时，匹配不上的列会被忽略（如结算的「是否已付」）。要批量修改数据，请下载模板重新填 |


## 权限说明

权限按「角色 + 动作 + 数据范围」三层管理：

```
用户 --多对多--> 角色 --JSON 矩阵--> <模块>.<动作> = <范围>
```

**动作（6 种）**：查看、新增、修改、删除、导入、导出

**数据范围（5 档）**：`none` 无 / `own` 本人 / `dept` 本部门 / `line` 本业务线 / `all` 全部

范围是**真正生效**的过滤条件，不只是标记：

| 范围 | 效果 |
|------|------|
| `own` | 只看自己负责的项目，以及挂在那些项目下的合同、结算、投入、文件 |
| `dept` | 只看同部门同事负责的项目；未填部门则看不到任何数据 |
| `all` | 不过滤 |
| `none` | 空集 |

过滤覆盖列表与详情、写入、批量新增、导出、下拉选项、看板、导入七类出口，统一由 `core/scoping.py` 处理。往来单位、杂项备查、类型字典、日志、用户等没有项目归属的模块只支持 `none` / `all`。

**模块（16 个）**：首页看板、汽车/单车项目、汽车/单车合同、汽车/单车项目文件、汽车/单车结算、汽车/单车投入、杂项备查、往来单位、类型字典、操作日志、用户管理

内置 4 个角色：

| 角色 | 权限概要 |
|------|----------|
| 管理员 | 全部模块全部动作，含用户管理 |
| 财务 | 结算与投入可编辑，合同只读可导出 |
| 业务员 | 项目与合同可录入修改，不能删除 |
| 只读 | 全部数据只读，可导出 |

一个用户可分配多个角色，最终权限取并集（同键取最大范围）。清空角色即无任何业务权限。

权限矩阵由 `GET /api/meta/permission-matrix/` 下发，前端角色编辑器据此渲染；新增模块只改 `core/rbac.py` 的 `MODULES`。

**权限总开关**：在 `.env` 中设 `RBAC_ENABLED=false` 并重启服务，所有登录用户立即拥有全部业务权限与全量数据范围（查询不再按 own/dept 裁剪），适合小团队或权限尚未配置的阶段。用户与角色管理仍只对超管开放——它决定谁能登录、谁能授权，不属于业务数据。操作日志与录入人照常记录，不受开关影响。

```bash
# .env
RBAC_ENABLED=false
```

**用户与角色管理只留给超级管理员**：`users.view / create / update / delete` 四个键在计算非超管权限时一律剔除，无论角色矩阵里怎么配——

- 用户 CRUD、角色 CRUD、密码重置申请的查看与处理，全部只有超管能做
- 前端「用户管理」「角色管理」菜单按 `can_manage_users` 显隐，非超管不显示；用户页的写操作按钮同理
- `/api/users/options/`（项目负责人下拉）保持登录可用，业务表单不受影响
- 授予子集规则（非超管只能授出自己拥有的权限、`users.*` 不许授出、旧布尔位等同「全部」）保留在授予逻辑中，由单元级测试锁住，作为将来放开入口时的安全网

> `can_*` 布尔位为兼容保留：用户没有角色且 `rbac_enabled=False` 时按其推导权限，分配角色后不再生效。默认值已全部改为 `False`，新建账号在分配角色前看不到任何数据。

## 部署到生产

### 环境配置（.env）

`python cli.py start` 首次启动会自动生成 `.env`（随机 `DJANGO_SECRET_KEY`、`DEBUG=False`、`ALLOWED_HOSTS=*`）。
手动部署时需先复制模板再修改对应值，脚本会自动读取：

```bash
cp .env.example .env
```

| 变量 | 说明 |
|------|------|
| `DJANGO_SECRET_KEY` | **生产必须改为随机值**（生成命令见 `.env.example` 内注释） |
| `DJANGO_DEBUG` | 是否开启调试，**默认 `False`**（生产安全）；本地开发可在 `.env` 设为 `True` |
| `DB_ENGINE` | `sqlite`（默认）/ `postgres` / `mysql` / `mariadb` |
| `DB_NAME` `DB_USER` `DB_PASSWORD` `DB_HOST` `DB_PORT` | 非 SQLite 时的数据库连接信息 |
| `ALLOWED_HOSTS` | 允许的主机名，逗号分隔（生产建议限制） |
| `CORS_ALLOWED_ORIGINS` | 允许的跨域来源，逗号分隔（留空时**仅 `DEBUG=True`** 放开全部来源；`DEBUG=False` 不放开跨域，需显式配置） |
| `PORT` | 服务监听端口（默认 8000） |
| `GUNICORN_WORKERS` | gunicorn 工作进程数（默认 2，SQLite 下不宜过大） |
| `TOKEN_TTL_DAYS` | 登录令牌有效期（天，默认 30；0 表示不过期） |
| `HTTPS_ENABLED` | 设为 `true` 时启用 HSTS、Secure Cookie、SSL 重定向 |
| `LOG_LEVEL` | 日志级别（默认 `INFO`） |
| `API_DOCS_ENABLED` | 是否开启 `/api/docs/` 等文档端点（默认 `true`） |
| `SQLITE_PATH` | SQLite 库文件路径（默认 `db.sqlite3`），容器部署时指向挂载卷 `/app/data/db.sqlite3` |
| `CSMP_ADMIN_USERNAME` / `CSMP_ADMIN_PASSWORD` | `cli.py start` 首次启动时自动创建的超管账号，密码留空则随机生成（Docker 部署需手动 `createsuperuser`） |
| `CONTRACT_EXPIRE_WARNING_DAYS` | 合同到期预警天数（默认 60） |
| `FILE_UPLOAD_MAX_MEMORY_SIZE` | 上传内存阈值，字节（默认 2.5MB） |

### 前端构建

```bash
cd frontend
pnpm build
```

构建产物在 `frontend/dist/`，Django 自动托管。

### 后端部署

```bash
pip install -r requirements.txt   # 已包含 gunicorn（Windows 自动跳过）
pip install "psycopg[binary]>=3.1"   # 使用 PostgreSQL 时需安装驱动（psycopg2-binary 亦可）
python manage.py migrate
python manage.py collectstatic --noinput
gunicorn config.wsgi:application -b 0.0.0.0:8000 -w 2 --timeout 120
```

> `cli.py start` 会自动检测：Linux/macOS 优先用 gunicorn，未安装或 Windows 则回退 `runserver` 并给出提示。

### 数据备份

```bash
python cli.py backup              # 数据库 + media 文件库
python cli.py backup --db-only    # 只备数据库
python cli.py backup --files-only # 只备文件库
```

备份与恢复的完整说明（多数据库支持、恢复演练、注意事项）见 [运维手册 - 备份与恢复](#备份与恢复)。

### 数据库切换

无需改代码，只需在 `.env` 中修改 `DB_ENGINE` 及对应连接信息。

> 切换前先装驱动：PostgreSQL 用 `pip install "psycopg[binary]>=3.1"`，
> MySQL/MariaDB 用 `pip install mysqlclient`。`requirements.txt` 不含数据库驱动，
> 只装默认依赖就切库，`migrate` 会因缺少驱动直接失败。

```bash
# PostgreSQL
DB_ENGINE=postgres
DB_NAME=csmp
DB_USER=csmp
DB_PASSWORD=your_db_password
DB_HOST=localhost
DB_PORT=5432
```

```bash
# MySQL / MariaDB
DB_ENGINE=mysql
DB_NAME=csmp
DB_USER=csmp
DB_PASSWORD=your_db_password
DB_HOST=localhost
DB_PORT=3306
```

改完 `.env` 后执行 `python manage.py migrate` 即可建表。SQLite 已有数据迁移到其他数据库需另行导出导入（`python manage.py dumpdata` / `loaddata`），`migrate` 只建表结构不搬运数据。

### 新服务器迁移失败排查

迁移链本身是自洽的（空库可完整跑通），现场失败基本都出在环境配置。按报错对号入座：

| 报错 | 原因 | 处理 |
|---|---|---|
| `ModuleNotFoundError: No module named 'drf_spectacular'`（或 `rest_framework` / `corsheaders` / `django_filters`） | 依赖没装全。常见于从旧机器搬环境、或项目升级后 requirements 新增了包 | `pip install -r requirements.txt`；`cli.py` 启动时会自动检测并补装 |
| `Error loading psycopg2 or psycopg module` | 切了 PostgreSQL 但没装驱动 | `pip install "psycopg[binary]>=3.1"` |
| `Error loading MySQLdb module` | 切了 MySQL 但没装驱动 | `pip install mysqlclient`（Linux 需先装 `default-libmysqlclient-dev gcc`） |
| `ImproperlyConfigured: 服务无法启动，生产配置不完整` | `DEBUG=False` 但缺密钥或主机名 | 只在启动服务时拦，**不影响 `migrate`**；补齐 `DJANGO_SECRET_KEY`（≥50 位）与 `ALLOWED_HOSTS` |
| `unable to open database file` | `SQLITE_PATH` 所在目录不存在或无写权限 | 目录已会自动创建，仍失败则检查属主：`chown -R 1000:1000 ./data`（容器内 UID 视镜像而定） |
| `permission denied for schema public` | PG 账号没有建表权限 | `GRANT ALL ON SCHEMA public TO csmp;` |
| `InconsistentMigrationHistory` / `NodeNotFoundError` | 把旧库备份恢复到新版本上，`django_migrations` 里的记录与当前迁移文件对不上 | 查 `SELECT app, name FROM django_migrations ORDER BY id;`，不要直接 `--fake`；迁移文件被合并过的库需重建或逐条补记录 |
| `table "xxx" already exists` | 库里有表，但没有迁移记录（如手工建表、只恢复了业务表） | 确认表结构一致后 `python manage.py migrate --fake-initial` |

快速定位：

```bash
# 当前库与迁移文件的差距
python manage.py showmigrations core

# 看迁移实际执行到哪一步、报错在哪条
python manage.py migrate --verbosity 2

# 确认配置能加载（不连库）
python manage.py check
```

> `DEBUG=False` 的密钥/主机名校验已从 `settings.py` 移到服务启动入口（`config/startup.py`），
> 这样忘记配置时 `migrate` 仍可正常执行，启动服务时才明确报错，不会再被误判成"数据库迁移失败"。

## 运维手册

### 健康检查

```bash
curl -s http://127.0.0.1:8000/api/health/
# {"status":"ok","database":"ok","version":"2.0.0","time":"2026-..."}
```

数据库不可用时返回 `503` 且 `status=degraded`。接口不校验令牌，适合容器 `HEALTHCHECK`、Nginx upstream 检查或外部监控轮询。

### 备份与恢复

```bash
python cli.py backup                            # 数据库 + 文件库，同一时间戳
python cli.py backup --db-only                  # 只备份数据库
python cli.py backup --files-only               # 只备份 media 文件

python cli.py restore                           # 交互式选择一组备份
python cli.py restore backups/db_xxx.sqlite3    # 指定数据库备份（自动带上同时间的文件库）
python cli.py restore backups/media_xxx.tar.gz  # 指定文件库备份
python cli.py restore --files-only              # 只恢复文件库，数据库不动
```

产物：

| 类型 | 文件 |
|------|------|
| 数据库 | `backups/db_YYYYmmdd_HHMMSS_ffffff.sqlite3`（PG 为 `.dump`，MySQL 为 `.sql`） |
| 文件库 | `backups/media_YYYYmmdd_HHMMSS_ffffff.tar.gz` |

数据库与文件库用同一个时间戳，恢复时自动配对。恢复流程：确认 → **自动备份当前数据库和文件库** → 停止服务 → 恢复数据库 → 恢复文件库 → 提示启动。恢复前的 `db_pre_restore_*` / `media_pre_restore_*` 是回退点，确认无误后再删除。

文件恢复先解压到临时目录并校验（拒绝 `../` 越界路径、链接与设备文件），通过后才替换 `media/`；容器里 `media/` 是挂载点、不能整体改名时，自动回退为「清空内容后逐个移动」。

支持的数据库与工具：

| 数据库 | 备份 | 恢复 | 依赖 |
|--------|------|------|------|
| SQLite | backup API（在线） | backup API | 无 |
| PostgreSQL | `pg_dump -Fc` | `pg_restore --clean` | `pg_dump` / `pg_restore` |
| MySQL / MariaDB | `mysqldump` | `mysql < file` | `mysqldump` / `mysql` |

> **建议每季度做一次恢复演练**：把生产备份恢复到测试库，确认能正常启动、数据完整。只备份不验证，等于没有备份。

> 数据库里的记录指向 `media/` 中的文件路径，两者必须一起备份、一起恢复。只恢复数据库而文件库停留在另一个时间点，附件会大面积 404。

### 日志

| 位置 | 说明 |
|------|------|
| 控制台 | 前台运行或 `docker compose logs -f` |
| `service.log` | `cli.py` 启动过程的输出（依赖安装、前端构建、迁移、启动结果），5MB 轮转为 `service.log.1` |
| `logs/app.log` | 文件日志，5MB 轮转，保留 5 份 |

级别由 `LOG_LEVEL` 控制（`DEBUG` / `INFO` / `WARNING` / `ERROR`）。`django.request` 单独收敛到 `WARNING`，避免调试信息刷屏。

### 容器部署

```bash
cp .env.example .env          # 至少修改 DJANGO_SECRET_KEY、DJANGO_DEBUG=false
docker compose up -d --build
docker compose logs -f
```

- 镜像多阶段构建，前端在 Node 阶段产出 `dist`，运行镜像只带 Python 与静态产物
- 容器启动时自动执行 `migrate`；**不会自动创建超管**，首次部署需手动执行 `docker compose exec web python manage.py createsuperuser`
- 数据持久化在宿主目录：`data/`（SQLite）、`media/`、`logs/`、`backups/`
- 内置 `HEALTHCHECK`，每 30 秒请求一次 `/api/health/`

升级流程：

```bash
git pull
docker compose up -d --build
```

## 质量检查

```bash
bash scripts/check.sh
```

依次执行：Django 系统检查、迁移一致性检查、后端单元测试、前端 ESLint、前端构建。可接入任意 CI（Gitee Go、GitHub Actions）作为流水线脚本。

单独运行：

```bash
python manage.py test          # 后端测试（274 个用例）
cd frontend && pnpm lint       # 前端静态检查
cd frontend && pnpm format     # 按 .prettierrc 格式化
```

测试覆盖：项目主数据与受控改号、合同/结算/投入字段校验、角色与权限授予上限、数据范围隔离、文件上传下载安全、Excel 导入导出、类型字典。

## 许可证

内部使用，不对外开源。
