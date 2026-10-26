"""OpenAPI 契约的导出与规范化比较。

导出用 drf-spectacular 的 management command，保证与运行时 ``/api/schema/``
同源；比较前去掉纯展示字段并排序，避免 YAML 排版、字典顺序和小版本差异
造成误报。
"""

from __future__ import annotations

import io
from pathlib import Path

import yaml
from django.core.management import call_command


# 这些键只影响文档展示，不影响接口契约；比较时忽略。
IGNORED_KEYS = {
    'description', 'summary', 'tags', 'servers', 'title',
    'example', 'examples', 'externalDocs',
}


def export_yaml(path: Path) -> None:
    buffer = io.StringIO()
    # spectacular 的 --format 只接受 openapi（YAML）与 openapi-json
    call_command('spectacular', '--file', str(path), '--format', 'openapi', stdout=buffer)
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError(f'OpenAPI 导出失败：{path} 未生成内容\n{buffer.getvalue()}')


def load_yaml(path: Path) -> dict:
    with path.open('r', encoding='utf-8') as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError(f'{path} 不是合法的 OpenAPI 文档')
    return data


def normalize(value):
    if isinstance(value, dict):
        return {
            key: normalize(child)
            for key, child in sorted(value.items())
            if key not in IGNORED_KEYS
        }
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value


def canonical(data: dict) -> str:
    return yaml.safe_dump(
        normalize(data), allow_unicode=True, sort_keys=True, default_flow_style=False,
    )


def compare(expected: dict, actual: dict) -> list[str]:
    """返回人类可读的差异；只比较契约结构，不比文案。"""
    expected_norm = normalize(expected)
    actual_norm = normalize(actual)
    if expected_norm == actual_norm:
        return []

    diffs: list[str] = []
    expected_paths = expected_norm.get('paths', {})
    actual_paths = actual_norm.get('paths', {})

    for path in sorted(set(expected_paths) - set(actual_paths)):
        diffs.append(f'openapi.yaml 缺少路径 {path}')
    for path in sorted(set(actual_paths) - set(expected_paths)):
        diffs.append(f'openapi.yaml 多出路径 {path}')

    for path in sorted(set(expected_paths) & set(actual_paths)):
        expected_methods = set(expected_paths[path])
        actual_methods = set(actual_paths[path])
        for method in sorted(expected_methods - actual_methods):
            diffs.append(f'openapi.yaml 缺少 {method.upper()} {path}')
        for method in sorted(actual_methods - expected_methods):
            diffs.append(f'openapi.yaml 多出 {method.upper()} {path}')
        for method in sorted(expected_methods & actual_methods):
            if expected_paths[path][method] != actual_paths[path][method]:
                diffs.append(f'openapi.yaml 的 {method.upper()} {path} 定义已变化')

    expected_schemas = expected_norm.get('components', {}).get('schemas', {})
    actual_schemas = actual_norm.get('components', {}).get('schemas', {})
    for name in sorted(set(expected_schemas) - set(actual_schemas)):
        diffs.append(f'openapi.yaml 缺少模型 {name}')
    for name in sorted(set(actual_schemas) - set(expected_schemas)):
        diffs.append(f'openapi.yaml 多出模型 {name}')
    for name in sorted(set(expected_schemas) & set(actual_schemas)):
        if expected_schemas[name] != actual_schemas[name]:
            diffs.append(f'openapi.yaml 的模型 {name} 已变化')

    return diffs or ['openapi.yaml 内容已变化']
