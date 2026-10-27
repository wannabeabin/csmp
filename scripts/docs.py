#!/usr/bin/env python3
"""文档同步与漂移检查。

用法：
    python scripts/docs.py sync  [--dry-run] [--bootstrap] [--prune] [--no-openapi]
    python scripts/docs.py check [--no-openapi]

退出码：0 一致；1 发现漂移；2 无法生成（标记异常、未知字段类型等）。
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
for path in (BASE_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django  # noqa: E402

django.setup()

from docgen import openapi as openapi_module  # noqa: E402
from docgen import render_md  # noqa: E402
from docgen.bundle import build_bundle  # noqa: E402
from docgen.check import (  # noqa: E402
    compare_database_md,
    compare_openapi,
    compare_schema,
    format_diffs,
    load_json,
)
from docgen.introspect import build_schema  # noqa: E402


SCHEMA_PATH = BASE_DIR / 'docs' / 'schema.json'
DATABASE_PATH = BASE_DIR / 'docs' / 'database.md'
OPENAPI_PATH = BASE_DIR / 'docs' / 'openapi.yaml'
BUNDLE_PATH = BASE_DIR / 'docs' / 'rewrite-spec.md'


def _configure_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure:
            try:
                reconfigure(encoding='utf-8', errors='replace')
            except ValueError:
                pass


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        'w', encoding='utf-8', newline='', dir=path.parent,
        prefix=f'.{path.name}.', suffix='.tmp', delete=False,
    ) as handle:
        handle.write(content)
        temp_name = handle.name
    os.chmod(temp_name, 0o644)
    os.replace(temp_name, path)


def _read(path: Path) -> str:
    with path.open('r', encoding='utf-8', newline='') as handle:
        return handle.read()


def _show_diff(old: str, new: str, label: str) -> None:
    diff = difflib.unified_diff(
        old.splitlines(), new.splitlines(), fromfile=f'{label}（当前）',
        tofile=f'{label}（生成）', lineterm='', n=2,
    )
    print('\n'.join(diff))


def _render_bundle() -> str:
    return build_bundle(BASE_DIR / 'docs')


def _sync_bundle() -> None:
    text = _render_bundle()
    if not BUNDLE_PATH.exists() or _read(BUNDLE_PATH) != text:
        _write_atomic(BUNDLE_PATH, text)
        print('[docs] rewrite-spec.md 已更新')


def sync(args) -> int:
    schema = build_schema()
    tables = {table['table']: table for table in schema['tables']}
    print(f'[docs] 模型共 {len(tables)} 张表')

    schema_text = json.dumps(schema, ensure_ascii=False, indent=2) + '\n'
    schema_changed = not SCHEMA_PATH.exists() or load_json(SCHEMA_PATH) != schema

    doc_text = _read(DATABASE_PATH)
    working = render_md.bootstrap(doc_text, tables) if args.bootstrap else doc_text
    if args.bootstrap and working != doc_text:
        print('[docs] 已插入字段/索引标记块')

    try:
        new_doc, warnings = render_md.replace_blocks(working, tables, prune=args.prune)
    except ValueError as error:
        print(f'[ERROR] {error}', file=sys.stderr)
        return 2

    for warning in warnings:
        print(f'[WARN] {warning}')
    doc_changed = new_doc != doc_text

    if args.dry_run:
        if schema_changed:
            print('[dry-run] docs/schema.json 需要更新')
        if doc_changed:
            _show_diff(doc_text, new_doc, 'docs/database.md')
        print('[dry-run] 未写入任何文件')
        return 1 if (schema_changed or doc_changed) else 0

    if schema_changed:
        _write_atomic(SCHEMA_PATH, schema_text)
        print(f'[docs] schema.json 已更新（{len(tables)} 张表）')
    if doc_changed:
        _write_atomic(DATABASE_PATH, new_doc)
        changed_blocks = sum(1 for block in render_md.find_blocks(new_doc))
        print(f'[docs] database.md 已回写（{changed_blocks} 个标记块）')

    if not args.no_openapi:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / 'openapi.yaml'
            try:
                openapi_module.export_yaml(temp_path)
                generated = _read(temp_path)
                generated_data = openapi_module.load_yaml(temp_path)
            except Exception as error:  # spectacular 的异常类型不稳定，统一按无法生成处理
                print(f'[ERROR] OpenAPI 导出失败：{error}', file=sys.stderr)
                return 2
            openapi_changed = (
                not OPENAPI_PATH.exists()
                or openapi_module.canonical(generated_data)
                != openapi_module.canonical(openapi_module.load_yaml(OPENAPI_PATH))
            )
        if openapi_changed:
            _write_atomic(OPENAPI_PATH, generated)
            print('[docs] openapi.yaml 已更新')

    _sync_bundle()

    if not schema_changed and not doc_changed:
        print('[docs] 文档已是最新')
    return 0


def check(args) -> int:
    schema = build_schema()
    tables = {table['table']: table for table in schema['tables']}
    diffs: list[str] = []

    if not SCHEMA_PATH.exists():
        diffs.append('schema.json 不存在，请运行 python scripts/docs.py sync')
    else:
        diffs.extend(compare_schema(schema, load_json(SCHEMA_PATH)))

    if not DATABASE_PATH.exists():
        diffs.append('docs/database.md 不存在')
    else:
        try:
            diffs.extend(compare_database_md(_read(DATABASE_PATH), tables))
        except ValueError as error:
            print(f'[ERROR] {error}', file=sys.stderr)
            return 2

    if not args.no_openapi:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / 'openapi.yaml'
            try:
                openapi_module.export_yaml(temp_path)
                expected = openapi_module.load_yaml(temp_path)
            except Exception as error:
                print(f'[ERROR] OpenAPI 生成失败：{error}', file=sys.stderr)
                return 2
            openapi_diffs, _ = compare_openapi(OPENAPI_PATH, expected)
            diffs.extend(openapi_diffs)

    if not BUNDLE_PATH.exists():
        diffs.append('rewrite-spec.md 不存在，请运行 python scripts/docs.py sync')
    else:
        try:
            if _read(BUNDLE_PATH) != _render_bundle():
                diffs.append('rewrite-spec.md 与分册不一致，请运行 python scripts/docs.py sync')
        except ValueError as error:
            print(f'[ERROR] {error}', file=sys.stderr)
            return 2

    if diffs:
        print(format_diffs(diffs))
        print(f'{len(diffs)} 项不一致；运行 python scripts/docs.py sync')
        return 1

    checked = f'{len(tables)} 张表、schema.json、database.md、rewrite-spec.md'
    if not args.no_openapi:
        checked += '、openapi.yaml'
    print(f'[docs] 一致：{checked}')
    return 0


def bundle(args) -> int:
    _sync_bundle()
    return 0


def main() -> int:
    _configure_stdout()
    parser = argparse.ArgumentParser(description='同步或检查文档与模型的一致性')
    subparsers = parser.add_subparsers(dest='command', required=True)

    sync_parser = subparsers.add_parser('sync', help='从模型生成 schema.json 并回写 database.md')
    sync_parser.add_argument('--dry-run', action='store_true', help='只显示差异，不写文件')
    sync_parser.add_argument('--bootstrap', action='store_true', help='首次为现有文档插入标记块')
    sync_parser.add_argument('--prune', action='store_true', help='允许丢弃已删除字段的人工说明')
    sync_parser.add_argument('--no-openapi', action='store_true', help='跳过 OpenAPI 导出')
    sync_parser.set_defaults(func=sync)

    check_parser = subparsers.add_parser('check', help='检查文档是否与模型一致')
    check_parser.add_argument('--no-openapi', action='store_true', help='跳过 OpenAPI 检查')
    check_parser.set_defaults(func=check)

    bundle_parser = subparsers.add_parser('bundle', help='生成单文件重写规格书')
    bundle_parser.set_defaults(func=bundle)

    args = parser.parse_args()
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError) as error:
        print(f'[ERROR] {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
