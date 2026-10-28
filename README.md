# 充电桩合同与结算管理系统

自用的项目合同及结算管理系统，支持汽车充电桩和电单车两条业务线。以项目（小区）为主数据，围绕合同、结算、项目投入、项目文件展开，覆盖从合同签订到费用结算再到回本分析的全流程。

## 文档地图

> **要换语言重写？** 先看 [docs/rewrite-guide.md](docs/rewrite-guide.md) 的 6 步施工表；想一次读完或直接交给 AI，用 [docs/rewrite-spec.md](docs/rewrite-spec.md)（全量合并版，自动生成）。

| 文档 | 内容 | 什么时候读 |
|------|------|------------|
| [docs/rewrite-guide.md](docs/rewrite-guide.md) | 6 步施工表、外部契约、迁移路径、25 条验收 | **重写从这开始** |
| [docs/rewrite-spec.md](docs/rewrite-spec.md) | 上述内容的全量合并版（约 1800 行，自动生成） | 一次读完 / 交给 AI |
| [docs/database.md](docs/database.md) | 17 张表的字段、索引、关系、枚举与约束 | 建库、改模型（重写第 1 步） |
| [docs/architecture.md](docs/architecture.md) | 分层、模块边界、请求链路、领域模型、事务与文件存储 | 接手项目、重写第 2 步 |
| [docs/business-rules.md](docs/business-rules.md) | 状态机、校验规则、权限算法、数据范围、审计 | 改业务逻辑（重写第 3-4 步） |
| [docs/api.md](docs/api.md) | 认证、统一响应、端点清单、批量/文件/导入导出协议 | 前后端联调（重写第 5 步） |
| [docs/operations.md](docs/operations.md) | 环境变量、部署、备份恢复、切库、排障 | 部署与运维 |
| [docs/schema.json](docs/schema.json) | 机器可读的表结构快照（由模型生成） | 生成目标语言模型 |
| [docs/openapi.yaml](docs/openapi.yaml) | OpenAPI 3 契约（由代码生成） | 生成客户端/服务端骨架 |

字段表与 `schema.json` 由 `python scripts/docs.py sync` 从 `core/models.py` 生成；`scripts/check.sh` 会检查文档是否与模型漂移。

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

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Django 5.2 + Django REST Framework 3.18 |
| 前端 | Vue 3 + Vite + Element Plus |
| 数据库 | SQLite（默认）/ PostgreSQL / MySQL / MariaDB；达梦、人大金仓预留驱动接入（需自行补 `DATABASES` 配置） |
| 状态管理 | Pinia |
| 图表 | ECharts |
| Excel | openpyxl + xlsx |
| API 文档 | drf-spectacular（Swagger / ReDoc / OpenAPI 3） |

## 项目结构

```
.
├── manage.py                      # Django 入口
├── cli.py                         # 服务管理脚本（跨平台 Python）
├── config/                        # Django 项目配置
│   ├── settings.py
│   ├── urls.py
│   ├── startup.py                 # 启动时的生产配置校验（不阻塞 migrate）
│   ├── wsgi.py
│   └── asgi.py
├── core/                          # 核心业务 App
│   ├── models.py                  # 数据模型（17 张表 + 6 个抽象基类）
│   ├── serializers.py             # DRF 序列化器与写入校验
│   ├── urls.py                    # 路由注册（ViewSet 与自定义端点）
│   ├── rbac.py                    # 权限矩阵、数据范围、内置角色
│   ├── scoping.py                 # 查询层数据范围过滤
│   ├── permissions.py             # 动作级权限类
│   ├── platform/                  # 平台能力：范围、审计、导出、文件
│   ├── views/                     # 视图层（按业务域拆分）
│   ├── auth_api.py                # 认证
│   ├── warning_api.py             # 合同到期预警
│   ├── exports/                   # 导出：字段契约、模板、列表导出
│   ├── imports/                   # 导入：表头核对、解析、逐条新增（重复行弃用）
│   ├── type_api.py                # 类型字典
│   ├── user_api.py                # 用户管理
│   ├── role_api.py                # 角色管理
│   ├── meta_api.py                # 权限矩阵、选项字典等元数据
│   ├── password_reset_api.py      # 密码重置
│   └── tests/                     # 后端测试
├── frontend/                      # Vue 3 前端
│   ├── src/
│   └── package.json
├── docs/                          # 文档（数据库、API、业务规则、运维、重写指南）
├── scripts/
│   ├── check.sh                   # 一键质量检查
│   ├── docs.py                    # 文档同步 / 漂移检查
│   └── docgen/                    # 模型内省、Markdown 渲染、OpenAPI 导出
├── requirements.txt
└── docker-compose.yml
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
  9. 同步数据库文档
  10. 退出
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
python cli.py docs      # 从模型同步数据库文档
```

脚本自动完成：安装依赖 → 构建前端 → 数据库迁移 → 收集静态文件 → 启动服务。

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
| `python cli.py docs` | 从模型同步 `docs/schema.json`、`docs/database.md` 与 `docs/openapi.yaml` |

部署、备份恢复、数据库切换与排障见 [docs/operations.md](docs/operations.md)。

## 质量检查

```bash
bash scripts/check.sh
```

依次执行：Django 系统检查、迁移一致性检查、文档同步检查、后端单元测试、前端 ESLint、前端构建。可接入任意 CI（Gitee Go、GitHub Actions）作为流水线脚本。

单独运行：

```bash
python manage.py test               # 后端测试
python scripts/docs.py check        # 文档与模型是否一致
python scripts/docs.py sync         # 改完模型后同步文档
cd frontend && pnpm lint            # 前端静态检查
cd frontend && pnpm format          # 按 .prettierrc 格式化
```

测试覆盖：项目主数据与受控改号、合同/结算/投入字段校验、角色与权限授予上限、数据范围隔离、文件上传下载安全、Excel 导入导出、类型字典、文档同步。

## 许可证

内部使用，不对外开源。
