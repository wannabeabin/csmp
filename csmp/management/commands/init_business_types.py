"""初始化 BT-04 的 10 条类型字典。

只在 business_types 为空时执行；非空整体跳过，不补齐、不覆盖。
本命令供部署脚本 start 第 4 步调用，不写审计日志。
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from csmp.models import BusinessType

PRESETS = [
    ("settlement", "电费", 1),
    ("settlement", "服务费", 2),
    ("settlement", "场地费", 3),
    ("settlement", "押金", 4),
    ("investment", "施工费", 1),
    ("investment", "资源费", 2),
    ("project_file", "结算表单", 1),
    ("misc", "框架合同", 1),
    ("contract", "项目合同", 1),
    ("contract", "框架合同", 2),
]


class Command(BaseCommand):
    help = "初始化 10 条预置类型字典（仅当表为空）"

    def handle(self, *args, **options) -> None:
        if BusinessType.objects.exists():
            self.stdout.write("类型字典非空，跳过初始化")
            return
        try:
            with transaction.atomic():
                BusinessType.objects.bulk_create(
                    [
                        BusinessType(scope=scope, name=name, sort_order=sort_order, is_active=True)
                        for scope, name, sort_order in PRESETS
                    ]
                )
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"初始化失败，已回滚: {exc}")
            raise
        self.stdout.write(f"已写入 {len(PRESETS)} 条预置类型")
