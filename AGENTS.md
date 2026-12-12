# CSMP 开发规则（常驻上下文）

本文件只放每次会话都必须遵守的约束。具体需求读原文与模块包，不要凭记忆实现。

接手项目或新开对话时，按根目录 `README.md` 的 `main()` 顺序执行：先读本文件，再读 `docs/项目接管说明.md`；当前状态、角色边界、开发流程、门禁、部署与已知取舍都在那里。

## 文档权威顺序

1. `spec/CSMP-业务逻辑需求.md`：需求唯一真源，只读。
2. `AGENTS.md`：开发流程与铁律，不能修改业务需求。
3. `spec/requirements.csv`、`spec/packs/`：由原文生成，冲突时原文赢。
4. `tests/`：可执行验收，冲突时原文赢；改测试需批准。
5. `tasks/`：当前任务范围。
6. `docs/发现与待办.md`、`docs/歧义清单.md`：问题与歧义记录，不覆盖原文。
7. `docs/项目接管说明.md`：入口与状态快照，不新增规则。

需求决定「做什么」，本文件决定「怎么做」，交接文档只负责「现在怎样、从哪开始」。

## 唯一真源

- `spec/CSMP-业务逻辑需求.md` 只读，禁止修改；需求变更只能改编号条目。
- `spec/requirements.csv` 是 291 条需求的索引，由 `tools/extract_requirements.py` 生成。
- `spec/packs/` 由 `tools/gen_packs.py` 生成，禁止手改；与原文冲突时以原文为准。

## 技术基线

- Python 3.11+ / Django 5.2 / DRF；开发用 SQLite，CI 并行 PostgreSQL。
- 单进程 WSGI；无缓存、无消息队列、无定时任务。
- 前端独立开发：Vue 3 + Vite + Element Plus，规则见 `docs/前端开发任务书.md`；后端只提供 JSON API 与 CORS，不托管前端页面。

## 铁律（违反即为缺陷）

1. 金额全程 `Decimal(12,2)`，禁止 float；请求响应都是字符串；求和只在应用层做。
2. 可空文本空值只存 NULL；空串表示清空；不可空字段传空串或 null 一律 400。
3. `PUT` 必须提交全部可写字段，漏传 400；`PATCH` 省略即不改；只读字段出现即 400。
4. 一条规则只有一处实现：撤场闸门、类型 scope 校验、审计写入、附件清理。
5. 批量等于单条 N 次调用，不得另写字段清单或校验分支；唯一例外见 CT-27/28/31。
6. 项目表不建 `is_active`；可用性只由 `status` 表达。
7. 附件三张表统一：新增必带、只能替换、不能移除；删除记录前先查同表引用。
8. 外键指向 `id`，不指向业务编号；`project_id` 是普通唯一列。
9. 时间按 UTC 存、北京时间解释；今天一律用 `timezone.localdate()`。
10. 删除被拒必须带引用数量；审计写入失败吞掉并记 warning，不影响业务。
11. 未知字段、非法枚举、未声明筛选参数一律 400，不得静默忽略。
12. 不新增需求之外的端点、字段、状态；导出列由接口字段派生。

## 测试规范

- 测试函数名必须等于 `test_<ID>`：如 `test_PR_01`、`test_PR_17b_1`。
- 需求 ID 以 `spec/requirements.csv` 的 `test_name` 为准，不假设连续编号（如 IV-14a/b/c）；写任务卡前先查表。
- 一个需求 ID 至少一条测试；文件名按模块：`tests/test_pr.py`、`tests/test_ct.py`。
- 测试由需求生成，实现方只能新增，不能修改已有测试；改测试需人工批准。
- 顺序：先写失败测试，再实现，最后跑门禁。

## 任务卡（一次会话只做一张）

```text
必读：AGENTS.md、docs/项目接管说明.md、spec/packs/<模块>
目标：实现 <需求 ID 列表>
允许修改：<文件列表>
验收断言：<可直接写成测试的断言>
禁止：新增端点/字段；改测试；吞异常；引入 float；跨模块复制规则
完成：SQLite 与 PostgreSQL 测试通过 + check_coverage 该模块无缺失 + strict 门禁
```

## 多 agent 协作（worktree 模式）

- 一个模块一个 worktree：`git worktree add .worktrees/Mxx -b feat/mxx-<name>`。
- 一张卡对应 `tasks/Mxx-*.md`；只改卡内列出的文件。
- 新模块代码放 `csmp/api/<prefix>.py` 与 `csmp/api/<prefix>_urls.py`，测试放 `tests/test_<prefix>.py`。
- 不得修改 `csmp/urls.py`、`settings.py`、迁移与已有测试；需要时停下报告调度方。
- 交付必须附：SQLite 与 PostgreSQL 的 Django test runner 输出、`check_coverage` 结果、schema 结果、diff 摘要、未决问题。
- 前端任务卡在 `tasks/FE*.md`，只改 `frontend/**`；不得修改后端接口、字段、错误文案；发现契约缺口先记 `F-ID`。
- 调度方合并前跑 strict 门禁并审 diff；红了一律退回，不采信「已完成」的自述。

## 发现记录（强制）

- 卡外发现的问题、歧义、旧代码缺陷，**先写入 `docs/发现与待办.md`**，用 `F-ID`；不得顺手改卡外文件。
- 交付报告必须列出本次新增或更新的 `F-ID`；没有就写「无」。
- 执行方只追加 `open` 条目；状态由调度方维护。

## 门禁命令

- `python manage.py test tests --settings=config.test_settings`
- `python manage.py migrate --noinput`（干净 worktree / 新 CI 先建库，再跑 schema）
- `python tools/extract_requirements.py`
- `python tools/gen_packs.py`
- `python tools/check_coverage.py --module <Mxx>`
- `python tools/check_schema.py`
- `powershell -File tools/gate.ps1`

## 阶段（对应原文 1.5）

1. 看懂业务：第 1~2 章。
2. 建库与字典初始化：第 3~5 章；完成后库里只有 10 条类型字典。
3. 打底：第 6~8 章；匿名访问全 401，未注册路径 404。
4. 写功能：第 9~12 章。
5. 收尾：第 13~15 章；空服务器从零可用。

上一阶段门禁不过，不进下一阶段。

## 禁止

- 不做存量数据迁移、不写演示数据、不写示例单据。
- 不打开 admin、接口文档、可浏览 API。
- 不引入角色、权限位、数据范围。
- 不做按往来单位汇总、不做凭证/账龄/合并报表。
