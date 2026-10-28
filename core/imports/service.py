"""导入执行：核对 → 逐条新增 → 汇总

每条数据都走「页面新增」的同一条路径：同一个序列化器、同一套字段校验、
同一个数据范围判断，只是不需要人手工填。因此页面上不允许的值，导入
也一定不允许，不会出现「页面存不进去、导入却能存」的漏洞。

导入只新增，不改已有数据。判重键（:attr:`DataTypeConfig.duplicate_fields`）
命中已有记录时**整行弃用**：不写库、不更新，并在结果里报出行号，让用户
知道哪几行没进去。这样导入不会变成一条绕过权限的隐形编辑通道——要改
数据应该去页面上改。

事务边界是单行：某一行失败只跳过该行并记录原因，不影响其他行。
表头核对失败是唯一整批拒绝的情况——列都对不上时继续解析只会把数据
写进错误的列。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from django.contrib.auth.models import User

from ..exports.contracts import DataTypeConfig
from ..models import BusinessType
from ..platform.audit import log_many
from ..rbac import scope_of
from .config import MAX_IMPORT_ROWS
from .header import build_column_map, check_headers
from .parsing import is_empty_row, is_marker_row, parse_cell

logger = logging.getLogger(__name__)


class ImportRejected(Exception):
    """表头与模板不一致：整批不导入"""


@dataclass
class ImportOutcome:
    """导入结果：新增多少、弃用多少、失败多少

    ``skipped`` 是「因重复被弃用」的行数，不算失败——这些数据库里已经有
    一份，再写一遍只会多出一条重复记录。``skipped_rows`` 逐行留下行号与
    判重依据，用户据此定位是哪几行没进去。
    """

    created: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)
    skipped_rows: list = field(default_factory=list)
    logs: list = field(default_factory=list)

    @property
    def message(self) -> str:
        parts = []
        if self.created:
            parts.append(f'新增 {self.created} 条')
        if self.skipped:
            parts.append(f'跳过重复 {self.skipped} 条')
        if self.errors:
            parts.append(f'失败 {len(self.errors)} 条')
        return '导入完成，' + ('，'.join(parts) if parts else '没有可新增的数据')


def resolve_fee_type(value):
    """把导入表里的费用类型名称解析成字典外键 id

    结算表已改为外键关联字典，Excel 里仍让用户填名称（比填 id 直观）。
    名称不存在或已停用时明确报错，不静默丢弃。
    """
    if isinstance(value, int):
        return value
    name = str(value).strip()
    # 必须限定 scope：不同适用范围可以有同名类型（如两组的「其他」），
    # 只按名称查会取到投入组的那条，结算导入便被判「类型不适用」
    fee_type = BusinessType.objects.filter(name=name, scope='settlement').first()
    if not fee_type:
        raise ValueError(
            f'结算费用类型「{name}」不存在，请先在「类型字典」的「结算」分组中维护'
        )
    if not fee_type.is_active:
        raise ValueError(
            f'结算费用类型「{name}」已停用，请先在「类型字典」中启用或改用其他类型'
        )
    return fee_type.id


def record_desc(config: DataTypeConfig, obj):
    """审计日志里的「A - B」描述，与各 ViewSet 的 LOG_DESC_FIELDS 对齐"""
    parts = []
    for name in config.desc_fields:
        value = getattr(obj, name, '')
        # 费用类型是外键，直接 str() 会得到模型实例的 repr
        if name == 'fee_type' and value is not None:
            value = getattr(value, 'name', '')
        parts.append(str(value or ''))
    return ' - '.join(part for part in parts if part)


def run_import(request, config: DataTypeConfig, workbook) -> ImportOutcome:
    """执行导入：逐行新增，重复行弃用并记录行号

    :raises ImportRejected: 表头与模板不一致，未写入任何数据
    """
    try:
        header_row, rows = _collect_rows(workbook.active)
    finally:
        # read_only 模式持有文件句柄，读完必须关，否则临时文件越积越多
        workbook.close()

    problems = check_headers(header_row, config)
    if problems:
        # 表头对不上就整批拒绝：列都认不全时继续解析只会把数据写错列
        raise ImportRejected('表头与模板不一致，' + '；'.join(problems))

    column_map = build_column_map(header_row, config)
    outcome = ImportOutcome()
    for row_number, row in rows:
        try:
            _import_row(request, config, row, column_map, row_number, outcome)
        except ValueError as error:
            outcome.errors.append(f'第{row_number}行：{error}')
        except Exception as error:  # 单行的意外错误不能中断整批
            logger.exception('导入 %s 第 %s 行失败', config.key, row_number)
            outcome.errors.append(f'第{row_number}行：{error}')

    _write_logs(request, config, outcome)
    return outcome


def _collect_rows(worksheet):
    """取表头与所有非空行，保留 Excel 里的真实行号

    两个坑：
    1. 不能硬编码「数据从第 3 行开始」——用户按模板删掉第 2 行「*必填」
       标记后（很常见），真实数据会被整段跳过。
    2. 不能把表格里的空行算进行数上限——Excel 常因格式残留留下几千个
       空行（max_row 虚高），只有几行数据的文件会被误判超限。
    """
    iterator = worksheet.iter_rows(values_only=True)
    try:
        header_row = next(iterator)
    except StopIteration:
        raise ImportRejected('文件中没有数据')

    rows = []
    for row_number, row in enumerate(iterator, start=2):
        if row_number == 2 and is_marker_row(row):
            continue
        if is_empty_row(row):
            continue
        rows.append((row_number, row))
        if len(rows) > MAX_IMPORT_ROWS:
            raise ImportRejected(f'单次最多导入 {MAX_IMPORT_ROWS} 行，请分批导入')
    if not rows:
        raise ImportRejected('文件中没有数据')
    return header_row, rows


def _import_row(request, config, row, column_map, row_number, outcome):
    data = {}
    for index, spec in column_map.items():
        if index < len(row):
            data[spec.name] = parse_cell(row[index], spec)
    # 空单元格统一丢弃：新建时由模型默认值兜底，不把空白写成 0/False
    data = {name: value for name, value in data.items() if value is not None}

    # 模板里标 * 的列不能留空。序列化器对「模型有 default」的字段不报
    # 必填（金额默认 0），只靠它会把空金额静默写成 0
    missing = [
        spec.label for spec in config.fields
        if spec.required and spec.name not in data
    ]
    if missing:
        raise ValueError(f'{"、".join(missing)} 不能为空')

    # 判重提示要在解析外键之前留一份原样值：费用类型解析后只剩 id，
    # 提示里写「费用类型 3」用户对不上模板里的「电费」
    display = dict(data)
    _resolve_references(request, config, data)

    duplicate = _duplicate_reason(config, data, display)
    if duplicate:
        outcome.skipped += 1
        outcome.skipped_rows.append(f'第{row_number}行：{duplicate}，该行未新增')
        return

    serializer = config.serializer(
        data=data,
        # scope_action 显式传 import：否则会按「新增」范围判断，
        # 只有导入权限、没有新增权限的用户会被整批拒绝
        context={'request': request, 'scope_action': 'import'},
    )
    if not serializer.is_valid():
        raise ValueError(_format_errors(serializer.errors))

    save_kwargs = {}
    for key, value in config.create_extra.items():
        save_kwargs[key] = request.user if value == 'request_user' else value
    # 新建项目默认由导入人负责，避免「本人」范围的人导完看不到
    if 'owner' in {spec.name for spec in config.fields} and 'owner' not in data:
        save_kwargs['owner'] = request.user

    obj = serializer.save(**save_kwargs)
    outcome.created += 1
    outcome.logs.append((obj.id, record_desc(config, obj), None))


def _resolve_references(request, config, data):
    """把单元格文本解析成外键：负责人用户名、费用类型名称"""
    for spec in config.fields:
        if spec.kind not in ('user', 'fee_type') or spec.name not in data:
            continue
        raw = data[spec.name]
        if spec.kind == 'fee_type':
            data[spec.name] = resolve_fee_type(raw)
            continue

        username = str(raw).strip()
        owner = User.objects.filter(username=username).first()
        if owner is None:
            raise ValueError(f'负责人「{username}」不存在，请填写登录用户名')
        # 非全量范围只能把自己设为负责人：否则导入后项目立刻落到
        # 自己的可见范围之外，用户会以为数据丢了
        if (scope_of(request.user, config.module, 'import') not in ('all', 'line')
                and owner.pk != request.user.pk):
            raise ValueError('你只能把负责人设为自己')
        data[spec.name] = owner.pk


def _duplicate_reason(config: DataTypeConfig, data, display):
    """命中判重键就返回一句「为什么弃用这一行」，未命中返回空串

    只查存在性、不读已有记录的内容，也不把它带进任何返回字段：导入者
    只需要知道「这条库里已经有了」，不需要看到别人的数据。
    """
    if not config.duplicate_fields:
        return ''
    if not all(name in data for name in config.duplicate_fields):
        # 判重键不全说明该行缺必填项，交给上面的必填校验报错，这里不猜
        return ''
    if not config.model.objects.filter(
        **{name: data[name] for name in config.duplicate_fields}
    ).exists():
        return ''

    labels = {spec.name: spec.label for spec in config.fields}
    pairs = '、'.join(
        f'{labels.get(name, name)} {display.get(name, data.get(name))}'
        for name in config.duplicate_fields
    )
    return f'{pairs} 已存在'


def _format_errors(errors):
    """把 DRF 的错误字典拍平成一行可读文本"""
    parts = []
    for field_name, value in errors.items():
        if isinstance(value, (list, tuple)):
            text = '；'.join(str(item) for item in value)
        elif isinstance(value, dict):
            text = '；'.join(str(item) for item in value.values())
        else:
            text = str(value)
        parts.append(text if field_name == 'non_field_errors' else f'{field_name}: {text}')
    return '；'.join(parts)


def _write_logs(request, config, outcome):
    """批量补写操作日志，与「全表增删改自动审计」保持一致"""
    if not outcome.logs:
        return
    try:
        log_many(request, 'create', config.log_table, outcome.logs)
    except Exception:
        logger.warning('导入操作日志写入失败（%s）', config.key, exc_info=True)
