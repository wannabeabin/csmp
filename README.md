# 充电桩合同与结算管理系统

自用的项目合同及结算管理系统，支持汽车充电桩和电单车两种业务线。

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Django 5.2 + Django REST Framework 3.18 |
| 前端 | Vue 3 + Vite + Element Plus |
| 数据库 | SQLite（开发）/ PostgreSQL（生产推荐） |
| 状态管理 | Pinia |
| 图表 | ECharts |
| Excel | openpyxl + xlsx |

## 功能模块

- 🔐 **用户系统**：Token 登录、细粒度权限控制、密码重置申请
- 📊 **首页看板**：数据概览、费用分布、状态分布、合同到期预警（60天）
- 📋 **合同管理**：汽车/单车合同、批量新增、筛选搜索、Excel 导入导出
- 💰 **结算管理**：汽车/单车结算、记录录入人、按费用类型筛选、导入导出
- 📁 **项目文件**：文件上传、多小区关联、快速查询码
- 📝 **杂项备查**：杂项记录管理
- 🔄 **回本预测**：占位，后续完善
- 👥 **用户管理**：用户增删改查、可视化权限配置

## 项目结构

```
.
├── manage.py                    # Django 入口
├── config/                      # Django 项目配置
├── core/                        # 核心业务 App
│   ├── models.py                # 数据模型（7 张表 + 用户扩展 + 密码重置申请）
│   ├── serializers.py           # DRF 序列化器
│   ├── api_views.py             # 核心 API
│   ├── auth_api.py              # 认证相关 API
│   ├── warning_api.py           # 合同到期预警
│   ├── import_export_api.py     # Excel 导入导出
│   ├── user_api.py              # 用户管理
│   ├── password_reset_api.py    # 密码重置申请
│   ├── admin.py                 # Admin 后台
│   └── management/commands/     # 管理命令（重置超管密码等）
├── frontend/                    # 前端项目
│   ├── src/
│   │   ├── api/index.js         # API 封装
│   │   ├── router/index.js      # 路由 + 权限守卫
│   │   ├── stores/user.js       # 用户状态（Pinia）
│   │   ├── utils/request.js     # Axios 封装
│   │   ├── layout/index.vue     # 主布局
│   │   └── views/               # 页面组件
│   └── package.json
└── 数据表速查手册.md             # 数据库表结构速查
```

## 快速开始

### 环境要求
- Python >= 3.10
- Node.js >= 18

### 后端启动

```bash
# 安装依赖
pip install django djangorestframework django-filter django-cors-headers openpyxl --break-system-packages

# 数据库迁移
python manage.py migrate

# 创建超级管理员
python manage.py createsuperuser
# 或使用默认命令创建 admin/admin123
python manage.py reset_admin_password admin admin123

# 启动开发服务器
python manage.py runserver 0.0.0.0:8000
```

后端地址：http://localhost:8000
Admin 后台：http://localhost:8000/admin/

### 前端启动

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev
```

前端地址：http://localhost:5173

前端已配置代理，`/api` 和 `/media` 请求自动转发到 `http://localhost:8000`。

### 默认账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin123 | 超级管理员 |

> 生产环境请务必修改默认密码！

## API 概览

| 模块 | 路径前缀 | 说明 |
|------|----------|------|
| 认证 | `/api/auth/` | 登录、登出、用户信息 |
| 汽车合同 | `/api/car-contracts/` | 增删改查、批量新增、按合同号查询 |
| 单车合同 | `/api/bike-contracts/` | 同上 |
| 汽车结算 | `/api/car-settlements/` | 增删改查、自动记录录入人 |
| 单车结算 | `/api/bike-settlements/` | 同上 |
| 项目文件 | `/api/project-documents/` | 文件管理、按小区查询 |
| 杂项备查 | `/api/misc-records/` | 杂项管理 |
| 首页看板 | `/api/dashboard/` | 统计数据 |
| 到期预警 | `/api/warning/contract-expiry/` | 60天内到期合同 |
| 导入导出 | `/api/{type}/template/` `/import/` `/export/` | 模板下载、导入、导出 |
| 用户管理 | `/api/users/` | 用户 CRUD、权限配置 |
| 密码重置 | `/api/password-reset/` | 申请、列表、处理 |

## 管理命令

```bash
# 重置超管密码（超管忘密码时用）
python manage.py reset_admin_password
python manage.py reset_admin_password username
python manage.py reset_admin_password username new_password
```

## 数据库表

共 9 张表：

1. `car_contracts` - 汽车合同表
2. `bike_contracts` - 单车合同表
3. `car_settlements` - 汽车结算表
4. `bike_settlements` - 单车结算表
5. `project_documents_main` - 项目文件主表
6. `project_document_links` - 文件-小区关联表
7. `miscellaneous_records` - 杂项备查表
8. `user_profiles` - 用户扩展（权限配置）
9. `password_reset_requests` - 密码重置申请

详细字段说明见 `数据表速查手册.md`。

## 权限说明

共 17 项细粒度权限，超级管理员自动拥有全部权限：

- 页面查看类：`can_view_dashboard`、`can_view_car_contracts`、`can_view_bike_contracts`、`can_view_car_settlements`、`can_view_bike_settlements`、`can_view_documents`、`can_view_misc`、`can_view_payback`
- 编辑类：`can_edit_car_contracts`、`can_edit_bike_contracts`、`can_edit_car_settlements`、`can_edit_bike_settlements`、`can_edit_documents`、`can_edit_misc`
- 其他：`can_import`、`can_export`、`can_manage_users`

## 部署到生产

### 前端构建
```bash
cd frontend
npm run build
```
构建产物在 `frontend/dist/`，可直接用 Nginx 托管。

### 后端部署
推荐使用 Gunicorn + Nginx：

```bash
pip install gunicorn
gunicorn config.wsgi:application -b 0.0.0.0:8000 -w 4
```

### 数据库切换到 PostgreSQL
修改 `config/settings.py`：

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'your_db_name',
        'USER': 'your_db_user',
        'PASSWORD': 'your_db_password',
        'HOST': 'localhost',
        'PORT': '5432',
    }
}
```

## 许可证

内部使用，不对外开源。
