# BF02 补齐 by-table 端点（F-64）

必读：`AGENTS.md`、`docs/项目接管说明.md`、`spec/packs/M14-操作日志.md`

目标：按原文 8.5 / 9.x 补齐 `GET /api/operation-logs/by-table/`（F-64）；F-57、F-58 按调度方决定不修。

允许修改：

- `csmp/api/operation_logs.py`
- `csmp/api/operation_log_urls.py`
- `tests/test_lg.py`
- `docs/发现与待办.md`
- `README.md`
- `docs/项目接管说明.md`

验收断言：

- `GET /api/operation-logs/by-table/?table_name=&record_id=` 仅超管（匿名 401、普通账号 403），返回与列表同一结构 `{count,next,previous,results}`，元素同详情。
- `table_name` 与 `record_id` 必填；表名必须在 `LOG_TABLE_CHOICES`；`record_id` 为正整数且不超 64 位；非上述参数（含 `action`、`ordering`）一律 400 并指出参数名。
- 分页参数 `page` / `page_size` 生效；写方法 405 且错误体为 `{"error": ...}`。
- 既有 `test_LG_10` 的 `by-table` 404 断言按原文修正为「端点存在且只读」。

禁止：新增需求之外的端点、字段；改 `spec/`；引入 float；跨模块复制校验逻辑（复用 `filtered_queryset`）。

完成：SQLite 与 PostgreSQL 全量通过 + `check_coverage` 291/291 + `check_schema --strict` + `gate.ps1 -Strict` 全绿。
