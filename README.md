# CSMP

汽车与两轮车充电桩运营的**站点经营关系台账**后端：站点、合同、结算、投入、文件、往来单位、类型字典与操作日志。

后端 291 条业务需求已完成；前端 FE01~FE03b 全部完成，并完成 FE04~FE07 界面与结构微调（Vue 3 + Element Plus），联调记录见 `docs/前端联调记录.md`。

---

## 如果你是接手 Agent：按 `main()` 的顺序执行

```text
main()
  1. read  AGENTS.md                          # 红线与流程
  2. read  docs/项目接管说明.md                # 当前状态、环境、角色、风险
  3. read  docs/发现与待办.md                  # Open 应为 0
  4. read  docs/歧义清单.md                    # 已定口径
  5. read  spec/requirements.csv               # 需求索引
  6. read  本次任务的 pack / task card / 测试   # 只读相关部分
  7. run   双库门禁                             # 先证明环境可用
  8. report 理解与结果                          # 等确认后再改代码
```

**不要**一上来通读 291 条需求，也不要先改代码。

---

## 文档权威顺序

| 优先级 | 文档 | 作用 |
|---|---|---|
| 1 | `spec/CSMP-业务逻辑需求.md` | 需求唯一真源，只读 |
| 2 | `AGENTS.md` | 开发流程与铁律 |
| 3 | `spec/requirements.csv`、`spec/packs/` | 由原文生成，冲突时原文赢 |
| 4 | `tests/` | 可执行验收，冲突时原文赢；改测试需批准 |
| 5 | `tasks/` | 当前任务范围 |
| 6 | `docs/发现与待办.md`、`docs/歧义清单.md` | 问题与歧义记录，不覆盖原文 |
| 7 | `docs/项目接管说明.md` | 入口与状态快照，不新增规则 |

一句话：**需求决定“做什么”，AGENTS 决定“怎么做”，交接文档只负责“现在怎样、从哪开始”。**

---

## 三条基线命令

```powershell
python manage.py test tests --settings=config.test_settings
python tools/check_coverage.py
powershell -File tools/gate.ps1 -Strict
```

PostgreSQL 全量与部署命令见 `docs/项目接管说明.md` 第 8、9 章。

---

## 文档地图

| 文档 | 用途 |
|---|---|
| `AGENTS.md` | 常驻规则、铁律、测试规范、门禁 |
| `docs/项目接管说明.md` | 交接入口：状态、环境、角色、流程、部署、风险 |
| `spec/CSMP-业务逻辑需求.md` | 291 条需求原文，只读 |
| `spec/requirements.csv` | 需求索引与测试名 |
| `spec/packs/` | 按模块切分的需求包 |
| `docs/发现与待办.md` | F-ID 发现台账 |
| `docs/歧义清单.md` | Q-ID 歧义与最终口径 |
| `docs/前端开发任务书.md` | 前端范围、接口映射、UI 规则、验收与门禁 |
| `docs/前端联调记录.md` | FE03b 全量联调事实、Nginx/CORS 清单、已知问题 |
| `docs/历史发现回溯.md` | M01~M05 历史发现归档 |
| `tasks/` | 模块任务卡（M01~M17、FE01~FE07、BF01~BF04）；历史投递说明在 `tasks/deliveries/` |
| `cli.py` | 启动、停止、备份、恢复、自检 |

---

## 当前状态（快照）

- 291/291 需求完成，M01~M17 已合并；
- SQLite 与 PostgreSQL 各 333 条测试全绿；
- 覆盖率 291/291，Schema 17 表 / 34 外键 / 8 唯一约束；
- 前端 FE01、FE02a、FE02b、FE02c、FE03a、FE03b 全部完成；FE04~FE07 界面与结构微调已完成；
- Open 发现 0 条；
- 权威分支 `main`。

以上数字会变化，以 `git log -1` 和门禁结果为准；快照过期时以门禁为准。

---

## 给新对话的开场白

```text
你是 CSMP 项目的接手负责人。先不要改代码，按 README.md 的 main() 顺序执行：
1. 读 AGENTS.md，复述与本任务相关的红线；
2. 读 docs/项目接管说明.md，复述当前状态、权威分支、双库门禁命令、已知风险；
3. 读 docs/发现与待办.md 与 docs/歧义清单.md，确认 Open 数量与已定口径；
4. 读 requirements.csv 和本次任务对应的 pack / task card / 测试；
5. 跑 SQLite 与 PostgreSQL 全量、覆盖率、schema、strict 门禁；
6. 回答：文档冲突时谁优先？下一步建议是什么？
在我确认前不要修改任何文件。
```

---

## 前端

前端独立构建，不使用 Gitee 的 v1 归档，按五批推进，完成后另有 4 张界面与结构维护卡：

| 批次 | 任务卡 | 范围 | 状态 |
|---|---|---|---|
| 第一批 | `tasks/FE01-前端基础与项目.md` | 脚手架、登录/改密、布局、项目 | 已完成 |
| 第二批 A | `tasks/FE02a-合同基础.md` | 合同列表/详情/CRUD/附件/按编号查/导出 | 已完成 |
| 第二批 B | `tasks/FE02b-合同批量.md` | 批量新增、批量更新、逐条错误 | 已完成 |
| 第二批 C | `tasks/FE02c-结算与投入.md` | 结算、投入的 CRUD/筛选/汇总/导出 | 已完成 |
| 第三批 A | `tasks/FE03a-文件杂项往来类型.md` | 项目文件、杂项、往来单位、类型字典 | 已完成 |
| 第三批 B | `tasks/FE03b-用户日志预警收尾.md` | 用户、密码重置、日志、预警、个人设置、收尾 | 已完成（联调记录见 `docs/前端联调记录.md`） |
| 维护 | `tasks/FE04-侧栏间距微调.md` ~ `tasks/FE07-前端目录对齐.md` | 侧栏间距收紧、侧栏可隐藏与分组标题开关、移除装饰块、页面容器目录对齐 | 已完成 |

技术栈：Vue 3 + Vite + Element Plus + Pinia + Axios，npm。详细规则见 `docs/前端开发任务书.md`。

## 快速运行

```powershell
python cli.py start
python cli.py status
python cli.py backup
python cli.py restore backups/db_YYYYMMDD_HHMMSS.sqlite3 --yes
python cli.py stop
```

要求 Python 3.11 及以上；详细部署、备份恢复与已知取舍见 `docs/项目接管说明.md`。
