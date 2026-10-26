"""把 Django 模型导出成与数据库无关的结构描述。

只依赖 ``core`` 应用里的具体模型；``auth_user`` 等外部表仅作为外键目标
出现，不单独导出。输出的字段顺序与模型声明顺序一致，供 ``schema.json``
与 Markdown 字段表共用。
"""

from __future__ import annotations

from decimal import Decimal

from django.apps import apps
from django.db import models
from django.db.models import NOT_PROVIDED


# 逻辑类型映射：文档写通用类型，不绑定某一种数据库。
# 例如 PostgreSQL 的 varchar(50) 与 MySQL 的 varchar(50) 在文档里统一为
# VARCHAR(50)，重写时按目标库自行选择物理类型。
def _char_type(field: models.Field) -> str:
    max_length = getattr(field, 'max_length', None)
    return f'VARCHAR({max_length})' if max_length else 'VARCHAR'


def _text_type(field: models.Field) -> str:
    max_length = getattr(field, 'max_length', None)
    return f'TEXT({max_length})' if max_length else 'TEXT'


def _decimal_type(field: models.DecimalField) -> str:
    return f'DECIMAL({field.max_digits},{field.decimal_places})'


def _relation_type(field: models.Field) -> str:
    target = field.target_field.model._meta.db_table
    if isinstance(field, models.ManyToManyField):
        return f'M2M → {target}'
    if isinstance(field, models.OneToOneField):
        return f'OneToOne → {target}'
    return f'ForeignKey → {target}'


TYPE_RULES = (
    (models.ManyToManyField, _relation_type),
    (models.OneToOneField, _relation_type),
    (models.ForeignKey, _relation_type),
    (models.CharField, _char_type),
    (models.TextField, _text_type),
    (models.DecimalField, _decimal_type),
    (models.BigIntegerField, lambda f: 'BIGINT'),
    (models.SmallIntegerField, lambda f: 'SMALLINT'),
    (models.IntegerField, lambda f: 'INTEGER'),
    (models.BooleanField, lambda f: 'BOOLEAN'),
    (models.DateTimeField, lambda f: 'DATETIME'),
    (models.DateField, lambda f: 'DATE'),
    (models.TimeField, lambda f: 'TIME'),
    (models.JSONField, lambda f: 'JSON'),
    (models.UUIDField, lambda f: 'UUID'),
    (models.BinaryField, lambda f: 'BLOB'),
)


def field_type(field: models.Field) -> str:
    """按字段类别给出通用逻辑类型；未登记类型直接报错，避免静默猜错。"""
    for field_class, resolver in TYPE_RULES:
        if isinstance(field, field_class):
            return resolver(field)
    raise TypeError(
        f'未登记的字段类型 {field.__class__.__name__}（{field.model.__name__}.{field.name}），'
        f'请在 scripts/docgen/introspect.py 的 TYPE_RULES 中补充映射'
    )


def _literal_default(value) -> tuple[str, str]:
    """返回 ``(文本值, 值类型)``；值类型决定文档里是否加引号。"""
    if isinstance(value, Decimal):
        return str(value), 'decimal'
    if isinstance(value, bool):
        return ('True' if value else 'False'), 'bool'
    if isinstance(value, (int, float)):
        return str(value), 'number'
    if isinstance(value, str):
        return value, 'string'
    if value is None:
        return 'NULL', 'null'
    return str(value), 'other'


def field_default(field: models.Field) -> dict:
    """返回 ``{kind, value, value_type}``；不调用 callable，避免副作用。"""
    if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
        return {'kind': 'auto', 'value': 'auto_now' if field.auto_now else 'auto_now_add',
                'value_type': 'auto'}
    if field.has_default():
        value = field.default
        if callable(value):
            return {'kind': 'callable', 'value': getattr(value, '__name__', str(value)),
                    'value_type': 'callable'}
        text, value_type = _literal_default(value)
        return {'kind': 'literal', 'value': text, 'value_type': value_type}
    if field.primary_key:
        return {'kind': 'auto', 'value': 'implicit', 'value_type': 'auto'}
    return {'kind': 'none', 'value': None, 'value_type': 'none'}


def field_choices(field: models.Field) -> list[dict]:
    choices = getattr(field, 'choices', None)
    if not choices:
        return []
    result = []
    for value, label in choices:
        # 分组 choices（optgroup）展开成扁平列表，文档只需要值→标签
        if isinstance(label, (list, tuple)):
            for child_value, child_label in label:
                result.append({'value': str(child_value), 'label': str(child_label)})
        else:
            result.append({'value': str(value), 'label': str(label)})
    return result


def field_foreign_key(field: models.Field) -> dict | None:
    if not (field.is_relation and (field.many_to_one or field.one_to_one)):
        return None
    remote = field.remote_field
    return {
        'to_table': field.target_field.model._meta.db_table,
        'to_field': field.target_field.name,
        'on_delete': getattr(remote.on_delete, '__name__', str(remote.on_delete)),
        'db_constraint': bool(getattr(remote, 'db_constraint', True)),
        'related_name': getattr(remote, 'related_name', None),
    }


def _condition_text(condition) -> str | None:
    """把 Q 对象转成可读条件；文档与 schema 都不执行它。"""
    if condition is None:
        return None
    try:
        return str(condition)
    except Exception:  # pragma: no cover - Q.__str__ 极少数自定义节点会失败
        return repr(condition)


def _collect_indexes(model: models.Model) -> list[dict]:
    """合并显式索引、唯一约束、字段标志与外键自动索引。

    同一组字段只保留一条，``origin`` 取最强来源：
    declared > unique_constraint > field_unique > field_db_index > foreign_key。
    隐式索引不写数据库生成名，避免不同数据库的哈希后缀造成 diff。
    """
    merged: dict[tuple[str, ...], dict] = {}

    priority = {
        'declared': 5,
        'unique_constraint': 4,
        'field_unique': 3,
        'field_db_index': 2,
        'foreign_key': 1,
    }

    def add(fields, *, name=None, unique=False, origin='declared', condition=None):
        key = tuple(fields)
        if not key:
            return
        current = merged.get(key)
        candidate = {
            'name': name,
            'fields': list(fields),
            'unique': unique,
            'origin': origin,
            'condition': condition,
        }
        if current is None or priority[origin] > priority[current['origin']]:
            merged[key] = candidate
        elif current is not None and unique:
            current['unique'] = True

    for index in model._meta.indexes:
        add(index.fields, name=index.name, unique=getattr(index, 'unique', False),
            origin='declared', condition=_condition_text(index.condition))

    for constraint in model._meta.constraints:
        if isinstance(constraint, models.UniqueConstraint):
            add(constraint.fields, name=constraint.name, unique=True,
                origin='unique_constraint',
                condition=_condition_text(constraint.condition))

    for field in model._meta.concrete_fields:
        if field.primary_key:
            continue
        if field.unique and not field.is_relation:
            add([field.name], name=None, unique=True, origin='field_unique')
        elif getattr(field, 'db_index', False) and not field.is_relation:
            add([field.name], name=None, unique=False, origin='field_db_index')
        if field.is_relation and (field.many_to_one or field.one_to_one):
            add([field.name], name=None, unique=bool(field.unique), origin='foreign_key')

    return sorted(merged.values(), key=lambda item: (item['fields'], item['origin']))


def _abstract_base(model: models.Model) -> str | None:
    for parent in model.__mro__[1:]:
        meta = getattr(parent, '_meta', None)
        if meta is not None and getattr(meta, 'abstract', False):
            return parent.__name__
    return None


def _field_entry(field: models.Field) -> dict:
    return {
        'name': field.name,
        'column': getattr(field, 'column', None),
        'django_type': field.__class__.__name__,
        'type': field_type(field),
        'null': bool(getattr(field, 'null', False)),
        'blank': bool(getattr(field, 'blank', False)),
        'primary_key': bool(getattr(field, 'primary_key', False)),
        'unique': bool(getattr(field, 'unique', False)),
        'db_index': bool(getattr(field, 'db_index', False)),
        'auto': bool(getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False)),
        'default': field_default(field),
        'choices': field_choices(field),
        'help_text': str(getattr(field, 'help_text', '') or ''),
        'foreign_key': field_foreign_key(field),
    }


def table_entry(model: models.Model) -> dict:
    fields = []
    for field in model._meta.fields:
        if field.auto_created and field.primary_key:
            continue
        fields.append(_field_entry(field))
    for field in model._meta.many_to_many:
        fields.append(_field_entry(field))

    return {
        'model': f'{model._meta.app_label}.{model.__name__}',
        'table': model._meta.db_table,
        'verbose_name': str(model._meta.verbose_name),
        'abstract_base': _abstract_base(model),
        'fields': fields,
        'indexes': _collect_indexes(model),
    }


def collect_tables() -> list[dict]:
    """导出 ``core`` 下的全部具体模型，按表名排序。"""
    tables = []
    for model in apps.get_app_config('core').get_models():
        if model._meta.abstract or model._meta.proxy or model._meta.auto_created:
            continue
        tables.append(table_entry(model))
    return sorted(tables, key=lambda item: item['table'])


def build_schema() -> dict:
    return {
        'schema_version': 1,
        'tables': collect_tables(),
    }
