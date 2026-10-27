"""操作审计 Mixin：在增删改与文件动作后写入 OperationLog。

只负责审计，不承担导出或文件上传；需要导出的 ViewSet 显式组合
``ExcelExportMixin``，避免「只想记日志」也被迫依赖 openpyxl。
"""

from __future__ import annotations

import json
import logging

from django.conf import settings

from ..models import OperationLog

logger = logging.getLogger(__name__)


def request_meta(request):
    """从请求中提取操作人与来源 IP

    X-Forwarded-For 是客户端可伪造的请求头。只有部署在可信反向代理
    后、并显式设置 NUM_PROXIES（代理层数）时才采信，且按层数从右往左
    取，不能直接拿第一段——否则攻击者填一个假 IP 就能污染审计记录。
    """
    user = request.user if request.user.is_authenticated else None
    username = user.username if user else '匿名'
    num_proxies = getattr(settings, 'REQUEST_NUM_PROXIES', 0)
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff and num_proxies > 0:
        parts = [part.strip() for part in xff.split(',') if part.strip()]
        ip = parts[-num_proxies] if len(parts) >= num_proxies else (parts[0] if parts else '')
    else:
        ip = request.META.get('REMOTE_ADDR', '')
    return user, username, ip


def dump_changes(changes):
    """把变更内容序列化为 JSON 字符串"""
    if not changes:
        return None
    try:
        return json.dumps(changes, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(changes)


def log(request, action, table_name, record_id, record_desc='', changes=None):
    """记录一条操作日志"""
    user, username, ip = request_meta(request)
    return OperationLog.objects.create(
        user=user,
        username=username,
        action=action,
        table_name=table_name,
        record_id=record_id,
        record_desc=record_desc,
        changes=dump_changes(changes),
        ip_address=ip,
    )


def log_many(request, action, table_name, items):
    """批量记录操作日志（单次 INSERT）

    用于 Excel 导入等一次性产生大量记录的场景，避免逐条写入拖慢响应。

    :param items: 可迭代的 (record_id, record_desc, changes) 元组
    :return: 实际写入条数
    """
    user, username, ip = request_meta(request)
    objs = [
        OperationLog(
            user=user,
            username=username,
            action=action,
            table_name=table_name,
            record_id=record_id,
            record_desc=record_desc,
            changes=dump_changes(changes),
            ip_address=ip,
        )
        for record_id, record_desc, changes in items
    ]
    if objs:
        OperationLog.objects.bulk_create(objs)
    return len(objs)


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
            log(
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
            log(
                self.request, 'update', self.LOG_TABLE_NAME,
                instance.id, self._get_desc(instance), changes,
            )
        except Exception:
            logger.warning('操作日志写入失败（update）', exc_info=True)

    def _log_delete(self, record_id, desc, old_snapshot):
        try:
            log(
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
