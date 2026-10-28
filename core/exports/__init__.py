"""导出能力：数据导出（复用列表查询）与导入模板下载

两件事共用同一份字段契约，但互不依赖：

* 数据导出 —— 列由各 ViewSet 的 ``EXPORT_COLUMNS`` 决定，数据来自
  列表那条查询链路，因此导出的就是用户当前看到的那一屏。
* 模板下载 —— 列由 :mod:`core.exports.contracts` 决定，只生成表头。
"""

from .contracts import DATA_TYPES, DataTypeConfig, FieldSpec, get_config
from .excel import MAX_EXPORT_ROWS, excel_text
from .mixin import ExcelExportMixin
from .template import TemplateDownloadView

__all__ = [
    'DATA_TYPES',
    'DataTypeConfig',
    'ExcelExportMixin',
    'FieldSpec',
    'MAX_EXPORT_ROWS',
    'TemplateDownloadView',
    'excel_text',
    'get_config',
]
