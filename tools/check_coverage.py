# -*- coding: utf-8 -*-
"""覆盖率门禁：需求 ID 与测试函数名一一对应。

约定：需求 PR-01 对应测试函数 test_PR_01；PR-17b-1 对应 test_PR_17b_1。
默认全量检查；--module M02 只检查该模块；--allow-empty 在尚无任何测试时放行。
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

TEST_RE = re.compile(r"def\s+(test_[A-Z]{2}_[A-Za-z0-9_]+)\s*\(")


def load_requirements(csv_path: Path) -> list[dict]:
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def collect_tests(tests_dir: Path) -> set[str]:
    found: set[str] = set()
    if not tests_dir.exists():
        return found
    for path in tests_dir.rglob("*.py"):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8", errors="replace")
        found.update(TEST_RE.findall(text))
    return found


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="spec/requirements.csv")
    ap.add_argument("--tests", default="tests")
    ap.add_argument("--module", default=None, help="只检查某个模块，如 M02")
    ap.add_argument("--allow-empty", action="store_true", help="尚无任何测试时放行")
    ap.add_argument("--write-status", action="store_true", help="把覆盖状态写回 CSV")
    args = ap.parse_args()

    rows = load_requirements(Path(args.csv))
    all_rows = rows
    if args.module:
        rows = [r for r in rows if r["module"] == args.module]

    tests = collect_tests(Path(args.tests))
    if not tests and args.allow_empty:
        print("[SKIP] tests/ 下还没有测试；--allow-empty 已放行（进入阶段三后必须去掉）")
        return 0

    expected = {r["test_name"] for r in rows}
    covered = expected & tests
    missing = sorted(expected - tests, key=lambda x: x)
    all_expected = {r["test_name"] for r in all_rows}
    unknown = sorted(
        t for t in tests if t.startswith("test_") and t not in all_expected
    )

    by_module: dict[str, list[str]] = {}
    for r in rows:
        by_module.setdefault(r["module"], [])
        if r["test_name"] in tests:
            by_module[r["module"]].append(r["test_name"])

    print(f"需求条数: {len(rows)}  已覆盖: {len(covered)}  缺失: {len(missing)}")
    for module in sorted({r["module"] for r in rows}):
        total = sum(1 for r in rows if r["module"] == module)
        print(f"  {module}: {len(by_module.get(module, []))}/{total}")

    if missing:
        print("\n缺失测试（按 ID）:")
        for test_name in missing:
            req_id = test_name[len("test_"):].replace("_", "-")
            print(f"  - {req_id}")

    if unknown:
        print("\n未对应任何需求 ID 的测试（检查拼写或删除）:")
        for name in unknown:
            print(f"  - {name}")

    if args.write_status:
        status = {r["id"]: ("covered" if r["test_name"] in tests else "todo") for r in all_rows}
        with Path(args.csv).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=all_rows[0].keys())
            writer.writeheader()
            for r in all_rows:
                r = dict(r)
                r["status"] = status[r["id"]]
                writer.writerow(r)
        print(f"\n[OK] 状态已写回 {args.csv}")

    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
