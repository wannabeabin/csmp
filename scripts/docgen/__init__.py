"""文档生成工具：把 Django 模型导出为 schema.json 与 Markdown 字段表。"""

from .introspect import build_schema

__all__ = ['build_schema']
