"""Markdown 字段表/索引表的解析、渲染与标记块回写。

文档里的人工说明不重新生成：按字段名从旧表读取，匹配不上才回落到
模型的 ``help_text``。这样结构由模型保证，语义仍由人维护。
"""

from __future__ import annotations

import re
from dataclasses import dataclass


MARKER_RE = re.compile(r'^<!--\s*docs:(fields|indexes):(start|end)(.*?)-->\s*$')
ATTR_RE = re.compile(r'(\w+)=([^\s]+)')

FIELD_HEADER = '| 字段名 | 类型 | 必填 | 默认值 | 说明 |'
INDEX_HEADER = '| 索引字段 | 说明 |'


@dataclass
class Block:
    kind: str          # fields / indexes
    start: int         # marker 所在行号
    end: int
    attrs: dict

    @property
    def table(self) -> str:
        return self.attrs.get('table', '')


def parse_marker(line: str) -> dict | None:
    match = MARKER_RE.match(line.strip())
    if not match:
        return None
    kind, position, raw_attrs = match.groups()
    return {
        'kind': kind,
        'position': position,
        'attrs': dict(ATTR_RE.findall(raw_attrs or '')),
    }


def find_blocks(text: str) -> list[Block]:
    """按出现顺序返回全部标记块；孤立/重复标记抛错，避免静默改错位置。"""
    lines = text.splitlines()
    blocks: list[Block] = []
    opened: dict[tuple[str, str], int] = {}
    for number, line in enumerate(lines):
        marker = parse_marker(line)
        if not marker:
            continue
        key = (marker['kind'], marker['attrs'].get('table', ''))
        if marker['position'] == 'start':
            if key in opened:
                raise ValueError(f'第 {number + 1} 行：{key} 的 start 标记重复')
            opened[key] = number
        else:
            if key not in opened:
                raise ValueError(f'第 {number + 1} 行：{key} 的 end 标记没有对应的 start')
            blocks.append(Block(marker['kind'], opened.pop(key), number, marker['attrs']))
    if opened:
        leftovers = '、'.join(f'{kind}:{table}' for kind, table in opened)
        raise ValueError(f'以下标记块缺少 end：{leftovers}')
    return blocks


def split_row(line: str) -> list[str]:
    """按未转义的 ``|`` 切分表格行，去掉首尾空单元格。"""
    body = line.strip()
    if body.startswith('|'):
        body = body[1:]
    if body.endswith('|'):
        body = body[:-1]
    cells = re.split(r'(?<!\\)\|', body)
    return [cell.strip().replace('\\|', '|') for cell in cells]


def escape_cell(value) -> str:
    if value is None:
        return '—'
    return str(value).replace('|', '\\|').replace('\n', '<br>')


def parse_table(lines: list[str]) -> list[list[str]]:
    """解析块内的第一张表，返回数据行（不含表头与分隔行）。"""
    rows = []
    seen_separator = False
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith('|'):
            if rows:
                break
            continue
        cells = split_row(stripped)
        if all(re.fullmatch(r':?-{2,}:?', cell or '') for cell in cells):
            seen_separator = True
            continue
        if not seen_separator:
            continue  # 表头
        rows.append(cells)
    return rows


def _old_descriptions(rows: list[list[str]], value_index: int, desc_index: int) -> dict[str, str]:
    result = {}
    for cells in rows:
        if len(cells) <= max(value_index, desc_index):
            continue
        key = cells[value_index].strip()
        if not key or key in result:
            continue
        result[key] = cells[desc_index].strip()
    return result


def _required(field: dict) -> str:
    if field['primary_key'] or field['auto']:
        return '系统自动'
    # 「必填」按业务口径：blank=False 表示表单必须填；
    # null=True 但 blank=False 的字段（极少）仍算必填。
    return '否' if field['blank'] else '是'


def _default(field: dict) -> str:
    default = field['default']
    kind = default['kind']
    value = default['value']
    if kind == 'auto':
        return {'auto_now_add': '自动填充', 'auto_now': '自动更新'}.get(value, '自动')
    if kind == 'callable':
        return {'dict': '{}', 'list': '[]'}.get(value, f'{value}()')
    if kind == 'none':
        return 'NULL' if field['null'] else '—'
    value_type = default.get('value_type')
    if value_type == 'string':
        return f"'{value}'"
    return str(value)


def _description(field: dict, old: dict[str, str]) -> str:
    existing = old.get(field['name'])
    if existing:
        return existing
    if field['help_text']:
        return field['help_text']
    return f'【待补充：{field["name"]}】'


def _ordered_fields(table: dict, old_rows: list[list[str]]) -> list[dict]:
    """沿用旧表行序，新字段插在 created_at 前，避免每次生成都大搬家。"""
    fields = table['fields']
    by_name = {field['name']: field for field in fields}
    ordered = [by_name[row[0]] for row in old_rows if row and row[0] in by_name]
    seen = {field['name'] for field in ordered}
    remaining = [field for field in fields if field['name'] not in seen]
    if not ordered:
        return remaining

    anchor = next(
        (index for index, field in enumerate(ordered) if field['name'] == 'created_at'),
        len(ordered),
    )
    return ordered[:anchor] + remaining + ordered[anchor:]


def render_fields(table: dict, old_rows: list[list[str]]) -> list[str]:
    old = _old_descriptions(old_rows, 0, 4)
    lines = [FIELD_HEADER, '|--------|------|------|--------|------|']
    for field in _ordered_fields(table, old_rows):
        lines.append(
            '| {name} | {type} | {required} | {default} | {desc} |'.format(
                name=field['name'],
                type=escape_cell(field['type']),
                required=_required(field),
                default=escape_cell(_default(field)),
                desc=escape_cell(_description(field, old)),
            )
        )
    return lines


def _normalize_index_key(value: str) -> str:
    """把 ``(name, bank_account)`` 与 ``name + bank_account`` 归一成同一种写法。"""
    text = value.strip()
    if text.startswith('(') and text.endswith(')'):
        text = text[1:-1]
    parts = [part.strip() for part in text.replace('，', ',').split(',')]
    return ' + '.join(part for part in parts if part)


def _old_index_descriptions(rows: list[list[str]]) -> dict[str, str]:
    result = {}
    for cells in rows:
        if len(cells) < 2:
            continue
        key = _normalize_index_key(cells[0])
        if key and key not in result:
            result[key] = cells[1].strip()
    return result


def _index_label(index: dict) -> str:
    return ' + '.join(index['fields'])


def _ordered_indexes(table: dict, old_rows: list[list[str]]) -> list[dict]:
    """沿用旧表行序，新索引追加在末尾。"""
    by_key = {_index_label(index): index for index in table['indexes']}
    ordered: list[dict] = []
    seen: set[str] = set()
    for row in old_rows:
        key = _normalize_index_key(row[0])
        index = by_key.get(key)
        if index is not None and key not in seen:
            ordered.append(index)
            seen.add(key)
    ordered.extend(index for key, index in by_key.items() if key not in seen)
    return ordered


def _index_description(index: dict, old: dict[str, str]) -> str:
    label = _index_label(index)
    existing = old.get(label)
    if existing:
        return existing
    if index['origin'] in ('unique_constraint', 'field_unique'):
        return '唯一约束'
    if index['origin'] == 'foreign_key':
        return '外键索引'
    if index['origin'] == 'field_db_index':
        return '按该字段筛选'
    if index['unique']:
        return '唯一约束 + 查询索引'
    return '查询索引'


def render_indexes(table: dict, old_rows: list[list[str]]) -> list[str]:
    old = _old_index_descriptions(old_rows)
    lines = [INDEX_HEADER, '|----------|------|']
    indexes = _ordered_indexes(table, old_rows)
    if not indexes:
        lines.append('| — | 无显式索引 |')
        return lines
    for index in indexes:
        lines.append(
            '| {label} | {desc} |'.format(
                label=escape_cell(_index_label(index)),
                desc=escape_cell(_index_description(index, old)),
            )
        )
    return lines


def _alias_signature(table: dict) -> list[tuple]:
    """归一化签名：忽略 car/bike 前缀与外键目标，只比较结构。"""
    signature = []
    for field in table['fields']:
        field_type = field['type']
        if field['foreign_key']:
            field_type = re.sub(r'→\s*(car|bike)_', '→ <line>_', field_type)
        signature.append((
            field['name'], field_type, field['null'], field['blank'],
            field['default']['kind'], str(field['default']['value']),
        ))
    indexes = sorted(tuple(index['fields']) for index in table['indexes'])
    return [tuple(signature), tuple(indexes)]


def check_alias(alias_table: dict, target_table: dict) -> list[str]:
    if _alias_signature(alias_table) != _alias_signature(target_table):
        return [
            f'{alias_table["table"]} 标注为与 {target_table["table"]} 同构，'
            f'但模型结构已分叉，请展开为显式字段表'
        ]
    return []


def replace_blocks(text: str, tables: dict[str, dict], *, prune: bool = False) -> tuple[str, list[str]]:
    """回写所有非 alias、非 free 的标记块，返回新文本与警告。"""
    lines = text.splitlines()
    blocks = find_blocks(text)
    warnings: list[str] = []
    replacements: list[tuple[int, int, list[str]]] = []

    for block in blocks:
        table = tables.get(block.table)
        if table is None:
            raise ValueError(f'标记块引用了不存在的表：{block.table}')
        if block.attrs.get('mode') == 'free':
            continue
        if block.attrs.get('alias'):
            target = tables.get(block.attrs['alias'])
            if target is None:
                raise ValueError(f'{block.table} 的 alias 指向不存在的表：{block.attrs["alias"]}')
            warnings.extend(check_alias(table, target))
            continue

        body = lines[block.start + 1:block.end]
        old_rows = parse_table(body)
        if block.kind == 'fields':
            rendered = render_fields(table, old_rows)
            known = {field['name'] for field in table['fields']}
            orphans = [row[0] for row in old_rows if row and row[0] not in known and row[0] != '—']
            if orphans and not prune:
                raise ValueError(
                    f'{block.table} 有已从模型删除的字段说明：{"、".join(orphans)}；'
                    f'确认丢弃请加 --prune'
                )
        else:
            rendered = render_indexes(table, old_rows)

        # 保留块内表格前后的空行，避免 Markdown 渲染差异
        replacements.append((block.start + 1, block.end, rendered))

    for start, end, rendered in reversed(replacements):
        lines[start:end] = rendered
    newline = '\r\n' if '\r\n' in text else '\n'
    return newline.join(lines) + (newline if text.endswith(('\n', '\r\n')) else ''), warnings


def _table_span(lines: list[str], heading_index: int) -> tuple[int, int] | None:
    """从 ``**字段表**``/``**索引**`` 标题往下找第一个内容块。"""
    index = heading_index + 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines):
        return None
    start = index
    if lines[index].strip().startswith('|'):
        while index + 1 < len(lines) and lines[index + 1].strip().startswith('|'):
            index += 1
        return start, index + 1
    # 非表格：一段普通文字，到空行或下一个 ** 标题为止
    while index + 1 < len(lines):
        nxt = lines[index + 1].strip()
        if not nxt or nxt.startswith('**') or nxt.startswith('---'):
            break
        index += 1
    return start, index + 1


def bootstrap(text: str, tables: dict[str, dict]) -> str:
    """给现有文档插入标记块；已有标记则跳过，可重复执行。"""
    lines = text.splitlines()
    # 从后往前插入，避免行号漂移
    sections = []
    pattern = re.compile(r'^###\s+2\.\d+\s+([a-z_]+)（')
    for number, line in enumerate(lines):
        match = pattern.match(line)
        if match:
            sections.append((number, match.group(1)))

    inserts: list[tuple[int, int, str, dict]] = []
    for position, (start, table_name) in enumerate(sections):
        end = sections[position + 1][0] if position + 1 < len(sections) else len(lines)
        section = lines[start:end]
        table = tables.get(table_name)
        if table is None:
            continue

        for heading, kind in (('**字段表**', 'fields'), ('**索引**', 'indexes')):
            for offset, line in enumerate(section):
                if line.strip() != heading:
                    continue
                span = _table_span(section, offset)
                if span is None:
                    break
                block_start, block_end = span
                content = '\n'.join(section[block_start:block_end])
                attrs = {'table': table_name}
                if kind == 'fields' and ('完全一致' in content or '结构同' in content):
                    match = re.search(r'(car|bike)_[a-z_]+', content)
                    if match:
                        attrs['alias'] = match.group(0)
                if kind == 'indexes' and ('相同' in content or '完全一致' in content):
                    match = re.search(r'(car|bike)_[a-z_]+', content)
                    if match:
                        attrs['alias'] = match.group(0)
                if kind == 'indexes' and '无显式索引' in content:
                    attrs = {'table': table_name, 'mode': 'free'}
                marker = ' '.join(f'{key}={value}' for key, value in attrs.items())
                inserts.append((
                    start + block_start,
                    start + block_end,
                    marker,
                    {'kind': kind, 'table': table_name},
                ))
                break

    for block_start, block_end, marker, meta in sorted(inserts, reverse=True):
        # 块内已有标记则跳过
        existing = '\n'.join(lines[block_start:block_end])
        if f'docs:{meta["kind"]}:start' in existing:
            continue
        lines.insert(block_end, f'<!-- docs:{meta["kind"]}:end {marker} -->')
        lines.insert(block_start, f'<!-- docs:{meta["kind"]}:start {marker} -->')

    newline = '\r\n' if '\r\n' in text else '\n'
    return newline.join(lines) + (newline if text.endswith(('\n', '\r\n')) else '')
