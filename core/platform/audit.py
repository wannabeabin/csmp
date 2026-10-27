"""操作审计 Mixin：在增删改与文件动作后写入 OperationLog。

只负责审计，不承担导出或文件上传；需要导出的 ViewSet 显式组合
``ExcelExportMixin``，避免「只想记日志」也被迫依赖 openpyxl。
"""

from __future__ import annotations

import logging

from ..models import OperationLog

logger = logging.getLogger(__name__)


class OperationLogMixin:
    """自动记录操作日志的 Mixin，覆盖 create/update/destroy"""

    LOG_TABLE_NAME = ''  # 子类覆盖
    LOG_DESC_FIELDS = []  # 用于生成 record_desc 的字段

    def _get_desc(self, instance):
        """从实例生成可读描述"""
        parts = []
        for field in self.LOG_DESC_FIELDS:
            val = getattr(instance, field, None)
            if val:
                parts.append(str(val))
        return ' - '.join(parts) if parts else str(instance)

    def _snapshot(self, instance):
        """生成实例快照

        外键取业务值（如 project_id）而不是本地自增 id，日志里才能看出
        「从哪个小区改到了哪个小区」。自动维护的时间戳不参与比对。
        """
        clean = {}
        text_fields = getattr(self, 'SNAPSHOT_TEXT_FIELDS', {})
        for field in instance._meta.concrete_fields:
            if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False):
                continue
            attr = field.attname if field.is_relation else field.name
            if field.attname in text_fields:
                # 外键默认记 id，日志里看不出含义；按约定改记名称
                related = getattr(instance, text_fields[field.attname], None)
                clean[field.attname] = str(related) if related is not None else None
                continue
            value = getattr(instance, attr, None)
            if isinstance(value, (list, dict)):
                clean[field.attname] = str(value)
            else:
                clean[field.attname] = value
        return clean

    # ---- 日志写入辅助（子类复用，避免各处重复实现）----
    def _log_create(self, instance):
        try:
            OperationLog.log(
                self.request, 'create', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance),
            )
        except Exception:
            logger.warning('操作日志写入失败（create）', exc_info=True)

    def _log_update(self, instance, old_snapshot):
        new_snapshot = self._snapshot(instance)
        changes = None
        if old_snapshot:
            diffs = {}
            for k, v in new_snapshot.items():
                if old_snapshot.get(k) != v:
                    diffs[k] = {'old': old_snapshot.get(k), 'new': v}
            if diffs:
                changes = diffs
        try:
            OperationLog.log(
                self.request, 'update', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance), changes,
            )
        except Exception:
            logger.warning('操作日志写入失败（update）', exc_info=True)

    def _log_delete(self, record_id, desc, old_snapshot):
        try:
            OperationLog.log(
                self.request, 'delete', self.LOG_TABLE_NAME,
                record_id, desc, {'before': old_snapshot},
            )
        except Exception:
            logger.warning('操作日志写入失败（delete）', exc_info=True)

    def perform_create(self, serializer):
        instance = serializer.save()
        self._log_create(instance)

    def perform_update(self, serializer):
        old_snapshot = self._snapshot(serializer.instance) if serializer.instance else None
        instance = serializer.save()
        self._log_update(instance, old_snapshot)

    def perform_destroy(self, instance):
        # 先删后记：删除失败（锁等待、连接中断）时不能留下「已删除」的假日志，
        # 与项目视图保持同一口径
        record_id = instance.id
        desc = self._get_desc(instance)
        old_snapshot = self._snapshot(instance)
        instance.delete()
        self._log_delete(record_id, desc, old_snapshot)
