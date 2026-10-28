"""表头核对：上传文件的第 1 行必须与模板契约完全对齐

导入的第一道关卡。核对不通过整批拒绝，一行都不写库——表头都对不上时
继续往下解析只会把数据写到错误的列里。
"""

from __future__ import annotations

from ..exports.contracts import DataTypeConfig


def read_headers(header_row) -> list[str]:
    """取出非空的表头文本，保持列顺序"""
    headers = []
    for value in header_row or ():
        if value is None:
            continue
        text = str(value).strip()
        if text:
            headers.append(text)
    return headers


def check_headers(header_row, config: DataTypeConfig) -> list[str]:
    """核对表头，返回不一致的描述；空列表表示通过

    只比对**列名集合**，不要求顺序一致：导入按列名取数，用户把「备注」
    拖到第一列不影响结果，没必要因此整批拒绝。
    """
    actual = read_headers(header_row)
    if not actual:
        return ['表头为空，请下载最新模板后填写']

    expected = config.headers
    expected_set = set(expected)
    actual_set = set(actual)

    problems = []
    missing_required = [
        spec.label for spec in config.fields
        if spec.required and spec.label not in actual_set
    ]
    if missing_required:
        problems.append(f'缺少必填列：{"、".join(missing_required)}')
    missing_optional = [
        spec.label for spec in config.fields
        if not spec.required and spec.label not in actual_set
    ]
    if missing_optional:
        problems.append(
            f'缺少列：{"、".join(missing_optional)}（请重新下载模板，不要删减列）'
        )
    extra = [label for label in actual if label not in expected_set]
    if extra:
        problems.append(f'模板之外的列：{"、".join(extra)}')
    duplicated = [label for label in dict.fromkeys(actual) if actual.count(label) > 1]
    if duplicated:
        problems.append(f'重复的列：{"、".join(duplicated)}')
    return problems


def build_column_map(header_row, config: DataTypeConfig) -> dict[int, object]:
    """列下标 → 字段定义

    按列名映射而不是按列位置，模板增列或用户调换列序都不会错位。
    """
    label_to_spec = {spec.label: spec for spec in config.fields}
    mapping = {}
    for index, value in enumerate(header_row or ()):
        if value is None:
            continue
        spec = label_to_spec.get(str(value).strip())
        if spec is not None and spec.name not in {s.name for s in mapping.values()}:
            mapping[index] = spec
    return mapping
