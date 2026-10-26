"""文档漂移检查：模型 → schema.json / database.md / openapi.yaml。"""

from __future__ import annotations

import json
from pathlib import Path

from . import openapi as openapi_module
from .render_md import (
    check_alias,
    find_blocks,
    parse_table,
    render_fields,
    render_indexes,
)


def load_json(path: Path) -> dict:
    with path.open('r', encoding='utf-8') as handle:
        return json.load(handle)


def compare_schema(expected: dict, actual: dict) -> list[str]:
    """逐表比较结构；返回空列表表示一致。"""
    diffs: list[str] = []
    expected_tables = {table['table']: table for table in expected['tables']}
    actual_tables = {table['table']: table for table in actual.get('tables', [])}

    for name in sorted(set(expected_tables) - set(actual_tables)):
        diffs.append(f'schema.json 缺少表 {name}')
    for name in sorted(set(actual_tables) - set(expected_tables)):
        diffs.append(f'schema.json 多出表 {name}')

    for name in sorted(set(expected_tables) & set(actual_tables)):
        expected_table = expected_tables[name]
        actual_table = actual_tables[name]
        if expected_table == actual_table:
            continue

        expected_fields = {field['name']: field for field in expected_table['fields']}
        actual_fields = {field['name']: field for field in actual_table['fields']}
        for field in sorted(set(expected_fields) - set(actual_fields)):
            diffs.append(f'schema.json: {name}.{field} 缺失')
        for field in sorted(set(actual_fields) - set(expected_fields)):
            diffs.append(f'schema.json: {name}.{field} 多出')
        for field in sorted(set(expected_fields) & set(actual_fields)):
            if expected_fields[field] != actual_fields[field]:
                diffs.append(f'schema.json: {name}.{field} 定义已变化')

        if expected_table['indexes'] != actual_table['indexes']:
            diffs.append(f'schema.json: {name} 索引定义已变化')

    if not diffs and expected != actual:
        diffs.append('schema.json 顶层结构已变化')
    return diffs


def _structure_rows(lines: list[list[str]], width: int) -> list[tuple[str, ...]]:
    return [tuple(row[:width]) for row in lines if row and row[0] != '—']


def compare_database_md(text: str, tables: dict[str, dict]) -> list[str]:
    """比较字段/索引表格的结构列，忽略人工说明。"""
    diffs: list[str] = []
    blocks = find_blocks(text)
    covered: set[str] = set()

    for block in blocks:
        table = tables.get(block.table)
        if table is None:
            diffs.append(f'database.md: 标记块引用了不存在的表 {block.table}')
            continue
        covered.add(block.table)

        if block.attrs.get('mode') == 'free':
            content = '\n'.join(text.splitlines()[block.start + 1:block.end])
            if block.kind == 'indexes' and '无显式索引' not in content:
                diffs.append(f'database.md: {block.table} 的索引块声明为 free，但正文未说明无显式索引')
            continue

        if block.attrs.get('alias'):
            target_name = block.attrs['alias']
            target = tables.get(target_name)
            if target is None:
                diffs.append(f'database.md: {block.table} 的 alias 指向不存在的表 {target_name}')
            else:
                diffs.extend(f'database.md: {item}' for item in check_alias(table, target))
            continue

        body = text.splitlines()[block.start + 1:block.end]
        actual = parse_table(body)
        if block.kind == 'fields':
            # 用文档现有行序生成期望值，避免模型声明顺序与文档排版顺序不同
            # 导致的整表错位；只比较前四列（字段名/类型/必填/默认值）。
            expected = parse_table(render_fields(table, actual))
            expected_rows = _structure_rows(expected, 4)
            actual_rows = _structure_rows(actual, 4)
            if expected_rows != actual_rows:
                expected_names = [row[0] for row in expected_rows]
                actual_names = [row[0] for row in actual_rows]
                missing = [name for name in expected_names if name not in actual_names]
                extra = [name for name in actual_names if name not in expected_names]
                if missing:
                    diffs.append(f'database.md: {block.table} 缺少字段 {", ".join(missing)}')
                if extra:
                    diffs.append(f'database.md: {block.table} 多出字段 {", ".join(extra)}')
                if not missing and not extra:
                    for expected_row, actual_row in zip(expected_rows, actual_rows):
                        if expected_row != actual_row:
                            diffs.append(
                                f'database.md: {block.table}.{expected_row[0]} 的类型/必填/默认值不一致'
                                f'（文档 {actual_row[1]}/{actual_row[2]}/{actual_row[3]}，'
                                f'模型 {expected_row[1]}/{expected_row[2]}/{expected_row[3]}）'
                            )
        else:
            expected = parse_table(render_indexes(table, actual))
            expected_keys = {row[0] for row in expected if row and row[0] != '—'}
            actual_keys = {row[0] for row in actual if row and row[0] != '—'}
            if expected_keys != actual_keys:
                missing = sorted(expected_keys - actual_keys)
                extra = sorted(actual_keys - expected_keys)
                if missing:
                    diffs.append(f'database.md: {block.table} 缺少索引 {", ".join(missing)}')
                if extra:
                    diffs.append(f'database.md: {block.table} 多出索引 {", ".join(extra)}')

    expected_tables = set(tables)
    for name in sorted(expected_tables - covered):
        diffs.append(f'database.md: 缺少表 {name} 的标记块')

    return diffs


def compare_openapi(path: Path, expected: dict) -> tuple[list[str], bool]:
    if not path.exists():
        return [f'openapi.yaml 不存在：{path}'], False
    actual = openapi_module.load_yaml(path)
    return openapi_module.compare(expected, actual), True


def format_diffs(diffs: list[str], limit: int = 40) -> str:
    shown = diffs[:limit]
    lines = [f'[FAIL] {item}' for item in shown]
    if len(diffs) > limit:
        lines.append(f'……另有 {len(diffs) - limit} 项未显示')
    return '\n'.join(lines)
