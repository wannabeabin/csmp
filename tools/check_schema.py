# -*- coding: utf-8 -*-
"""数据库结构断言。

对照原文第 4 章：17 张表、34 个外键、8 个唯一约束（6 业务 + 2 结构）、
4.6 要求显式建的业务索引。项目尚未初始化时默认 SKIP；--strict 下 SKIP 视为失败。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EXPECTED_TABLES = {
    "car_projects", "bike_projects",
    "car_contracts", "bike_contracts",
    "car_settlements", "bike_settlements",
    "car_project_investments", "bike_project_investments",
    "car_project_files", "bike_project_files",
    "misc_records", "business_partners", "business_types", "operation_logs",
    "user_profiles", "password_reset_requests", "auth_user",
}
EXPECTED_FK_COUNT = 34
EXPECTED_UNIQUE_COUNT = 8

NAMED_UNIQUES = {
    "uniq_car_contract_code_per_project",
    "uniq_bike_contract_code_per_project",
    "uniq_partner_name_account",
    "uniq_type_name_scope",
}
UNIQUE_BY_COLUMNS = [
    ("car_projects", ("project_id",)),
    ("bike_projects", ("project_id",)),
    ("auth_user", ("username",)),
    ("user_profiles", ("user_id",)),
]

EXPECTED_INDEXES: dict[str, list[tuple[str, ...]]] = {
    "car_projects": [(c,) for c in ["status", "city", "cooperation_mode", "project_name", "built_at", "end_at", "created_at"]],
    "bike_projects": [(c,) for c in ["status", "city", "cooperation_mode", "project_name", "built_at", "end_at", "created_at"]],
    "car_contracts": [(c,) for c in ["contract_code", "status", "sign_date", "end_date", "created_at", "device_count"]],
    "bike_contracts": [(c,) for c in ["contract_code", "status", "sign_date", "end_date", "created_at", "device_count"]],
    "car_settlements": [(c,) for c in ["is_paid", "period_start", "period_end", "amount", "created_at"]],
    "bike_settlements": [(c,) for c in ["is_paid", "period_start", "period_end", "amount", "created_at"]],
    "car_project_investments": [(c,) for c in ["paid_date", "amount", "created_at"]],
    "bike_project_investments": [(c,) for c in ["paid_date", "amount", "created_at"]],
    "car_project_files": [(c,) for c in ["file_date", "valid_until", "created_at"]],
    "bike_project_files": [(c,) for c in ["file_date", "valid_until", "created_at"]],
    "misc_records": [(c,) for c in ["sign_date", "valid_until", "created_at"]],
    "business_partners": [(c,) for c in ["is_active", "created_at"]],
    "business_types": [(c,) for c in ["scope", "is_active", "sort_order", "created_at"]],
    "operation_logs": [("action",), ("created_at",), ("table_name", "record_id")],
    "auth_user": [("is_active",)],
    "password_reset_requests": [(c,) for c in ["status", "created_at"]],
}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", default=os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings"))
    ap.add_argument("--strict", action="store_true", help="项目未初始化时也视为失败")
    args = ap.parse_args()

    try:
        import django
        from django.conf import settings  # noqa: F401
        from django.db import connection

        os.environ.setdefault("DJANGO_SETTINGS_MODULE", args.settings)
        django.setup()
    except Exception as exc:  # noqa: BLE001
        print(f"[SKIP] Django 项目尚未初始化（{type(exc).__name__}: {exc}）")
        print("       完成 M1 后，本检查将成为阻塞门禁。")
        return 1 if args.strict else 0

    failures: list[str] = []
    warnings: list[str] = []

    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor))
        actual = tables & EXPECTED_TABLES
        missing_tables = EXPECTED_TABLES - tables
        if missing_tables:
            failures.append(f"缺表: {sorted(missing_tables)}（先运行 python manage.py migrate）")
        extra_note = sorted(tables - EXPECTED_TABLES)
        print(f"表: {len(actual)}/{len(EXPECTED_TABLES)}")
        if extra_note:
            print(f"  其他表（框架自带）: {extra_note}")

        fk_total = 0
        unique_total = 0
        named_found: set[str] = set()
        union_by_table: dict[str, set[tuple[str, ...]]] = {}
        fk_columns: dict[str, list[str]] = {}

        for table in sorted(actual):
            cons = connection.introspection.get_constraints(cursor, table)
            for name, c in cons.items():
                cols = tuple(c.get("columns") or ())
                if c.get("unique") and not c.get("primary_key"):
                    unique_total += 1
                    union_by_table.setdefault(table, set()).add(cols)
                    named_found.add(name)
                if c.get("index") or c.get("unique"):
                    union_by_table.setdefault(table, set()).add(cols)

            if connection.vendor == "sqlite":
                cursor.execute(f'PRAGMA foreign_key_list("{table}")')
                rows = cursor.fetchall()
                fk_total += len(rows)
                fk_columns[table] = [row[3] for row in rows]
            else:
                fks = [c for c in cons.values() if c.get("foreign_key")]
                fk_total += len(fks)
                fk_columns[table] = [col for c in fks for col in (c.get("columns") or ())]

        print(f"外键: {fk_total}/{EXPECTED_FK_COUNT}")
        if fk_total != EXPECTED_FK_COUNT:
            failures.append(f"外键数量 {fk_total}，期望 {EXPECTED_FK_COUNT}")

        print(f"唯一约束: {unique_total}/{EXPECTED_UNIQUE_COUNT}")
        if unique_total != EXPECTED_UNIQUE_COUNT:
            failures.append(f"唯一约束数量 {unique_total}，期望 {EXPECTED_UNIQUE_COUNT}")

        missing_named = NAMED_UNIQUES - named_found
        if missing_named:
            failures.append(f"缺命名唯一约束: {sorted(missing_named)}")

        for table, cols in UNIQUE_BY_COLUMNS:
            if cols not in union_by_table.get(table, set()):
                failures.append(f"{table} 缺唯一约束 {cols}")

        for table, indexes in EXPECTED_INDEXES.items():
            if table not in actual:
                continue
            existing = union_by_table.get(table, set())
            for cols in indexes:
                if cols not in existing:
                    failures.append(f"{table} 缺索引 {cols}")

        # 4.6 声称外键列自带索引，但 PG/SQLite 都不会自动创建
        for table, cols in fk_columns.items():
            existing = union_by_table.get(table, set())
            for col in cols:
                if not any(idx and idx[0] == col for idx in existing):
                    warnings.append(f"{table}.{col} 是外键但无最左前缀索引")

    for w in warnings:
        print(f"[WARN] {w}")
    if failures:
        print("\n[FAIL] 结构不符合第 4 章:")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("[OK] 表、外键、唯一约束、索引符合第 4 章")
    return 0


if __name__ == "__main__":
    sys.exit(main())
