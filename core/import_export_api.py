"""兼容别名：导入导出已拆到 ``core.import_export``。

保留此文件让 ``core.urls`` 与外部 import 继续可用；新代码请直接导入
``core.import_export``。实现按职责分为 schema / parsing / template /
import_view / export_view 五个模块。
"""

from .import_export import ExportView, ImportView, TemplateDownloadView

__all__ = ['ExportView', 'ImportView', 'TemplateDownloadView']
