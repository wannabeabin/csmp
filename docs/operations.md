# 运维手册

部署、备份、切库与排障。面向负责把系统跑起来的人；业务规则见 [business-rules.md](business-rules.md)，接口契约见 [api.md](api.md)。

## 目录

- [环境变量](#环境变量)
- [部署到生产](#部署到生产)
- [备份与恢复](#备份与恢复)
- [数据库切换](#数据库切换)
- [新服务器迁移失败排查](#新服务器迁移失败排查)
- [健康检查](#健康检查)
- [日志](#日志)
- [容器部署](#容器部署)
- [项目改号](#项目改号)

## 环境变量

`python cli.py start` 首次启动会自动生成 `.env`（随机 `DJANGO_SECRET_KEY`、`DEBUG=False`、`ALLOWED_HOSTS=*`）。
手动部署时先复制模板再修改对应值，脚本会自动读取：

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
| `RBAC_ENABLED` | 权限总开关，`false` 时所有登录用户拥有全部业务权限与全量数据范围；用户与角色管理仍仅超管可用。默认 `true` |
| `NUM_PROXIES` | 信任的反向代理层数；只有部署在可信代理后才设置，用于审计日志取真实 IP。默认 `0`（Django 内为 `REQUEST_NUM_PROXIES`） |

## 部署到生产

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

备份与恢复的完整说明见 [备份与恢复](#备份与恢复)。

## 备份与恢复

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

## 数据库切换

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

## 新服务器迁移失败排查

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

## 健康检查

```bash
curl -s http://127.0.0.1:8000/api/health/
# {"status":"ok","database":"ok","version":"2.0.0","time":"2026-..."}
```

数据库不可用时返回 `503` 且 `status=degraded`。接口不校验令牌，适合容器 `HEALTHCHECK`、Nginx upstream 检查或外部监控轮询。

## 日志

| 位置 | 说明 |
|------|------|
| 控制台 | 前台运行或 `docker compose logs -f` |
| `service.log` | `cli.py` 启动过程的输出（依赖安装、前端构建、迁移、启动结果），5MB 轮转为 `service.log.1` |
| `logs/app.log` | 文件日志，5MB 轮转，保留 5 份 |

级别由 `LOG_LEVEL` 控制（`DEBUG` / `INFO` / `WARNING` / `ERROR`）。`django.request` 单独收敛到 `WARNING`，避免调试信息刷屏。

## 容器部署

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

## 项目改号

`project_id` 创建后不可通过接口修改。确需换号时使用受控命令，它会在同一事务内同步项目表与合同、结算、投入、项目文件：

```bash
# 先看影响面（不写库）
python manage.py rename_project OLD_ID NEW_ID --line car --dry-run

# 确认后执行
python manage.py rename_project OLD_ID NEW_ID --line car
```

改号前会检查新编号是否已被占用、旧编号是否存在；两条业务线各自独立，`--line` 必须显式指定 `car` 或 `bike`。
