"""
系统选项字典 API

把后端模型里定义的选项（如结算费用类型）暴露给前端，
使前端下拉框的数据来源唯一，避免前后端各写一份导致不一致。
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import BaseSettlement, UserProfile, OperationLog
from . import rbac

# 权限分组：前端据此渲染配置表单，新增权限位只需改模型
PERMISSION_GROUP_TITLES = [
    ('view', '页面查看'),
    ('edit', '编辑权限'),
    ('other', '其他权限'),
]


def permission_groups():
    """按 can_view_ / can_edit_ / 其他 三组返回权限位元数据"""
    buckets = {key: [] for key, _ in PERMISSION_GROUP_TITLES}
    for field in UserProfile._meta.concrete_fields:
        if not field.name.startswith('can_'):
            continue
        if field.name.startswith('can_view_'):
            key = 'view'
        elif field.name.startswith('can_edit_'):
            key = 'edit'
        else:
            key = 'other'
        buckets[key].append({'name': field.name, 'label': str(field.verbose_name)})

    return [
        {'key': key, 'title': title, 'items': buckets[key]}
        for key, title in PERMISSION_GROUP_TITLES
        if buckets[key]
    ]


class SettlementFeeTypeOptionsView(APIView):
    """结算费用类型选项 —— 数据源为 BaseSettlement.FEE_TYPE_CHOICES"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            'fee_types': [value for value, _label in BaseSettlement.FEE_TYPE_CHOICES],
        })

class PermissionMetaView(APIView):
    """权限位元数据 —— 前端按此动态渲染用户权限配置表单"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(permission_groups())


class OperationLogTableMetaView(APIView):
    """操作日志的表名选项 —— 数据源为 OperationLog.TABLE_CHOICES

    前端不再硬编码，新增业务表只需在模型 choices 里登记。
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response([
            {'value': value, 'label': label}
            for value, label in OperationLog.TABLE_CHOICES
        ])


class PermissionMatrixMetaView(APIView):
    """权限矩阵元数据 —— 模块、动作、范围定义

    前端角色编辑器据此渲染「模块 × 动作」表格，新增模块只改 rbac.MODULES。
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(rbac.matrix_metadata())
