"""兼容别名：平台组件已迁到 ``core.platform``。

保留本文件是为了让旧的 ``from core.views.common import ...`` 继续可用；
新代码请直接导入 ``core.platform.*``。这里不再 re-export 模型、序列化器
或 DRF 工具，避免它重新变成“什么都从这里拿”的万能工具箱。
"""

from ..platform.audit import OperationLogMixin
from ..platform.excel import (
    MAX_EXPORT_ROWS,
    AmountSummaryMixin,
    ExcelExportMixin,
    excel_text,
)
from ..platform.files import (
    ALLOWED_UPLOAD_EXTENSIONS,
    FileUploadDownloadMixin,
    _check_upload_ext,
)
from ..platform.scoping import ScopedQuerysetMixin

__all__ = [
    'ALLOWED_UPLOAD_EXTENSIONS',
    'MAX_EXPORT_ROWS',
    'AmountSummaryMixin',
    'ExcelExportMixin',
    'FileUploadDownloadMixin',
    'OperationLogMixin',
    'ScopedQuerysetMixin',
    '_check_upload_ext',
    'excel_text',
]
