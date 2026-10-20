"""
数据范围过滤

把角色矩阵里的范围值（own / dept / all）落到查询上。

- ``own``  → 项目负责人是本人
- ``dept`` → 项目负责人的部门与本人相同
- ``all``  → 不过滤
- ``line`` → 单业务线模块里等同 all
- ``none`` → 空集

各模块的过滤路径不同：项目表直接按 owner 过滤，合同/结算/投入经
``project`` 外键过滤，文件经 ``project_document_links`` 关联过滤。
没有项目归属的模块（杂项、往来单位、日志、用户）只支持 all / none。

所有查询出口（列表、详情、导出、看板、结算单、下拉、导入校验）
都必须走本模块，任何一处漏掉都会造成越权。
"""
from django.db.models import Q

from . import rbac
from .models import (
    CarProject,
    BikeProject,
    ProjectDocumentLink,
)

# 项目主数据模块 → 模型
PROJECT_MODELS = {
    'car_projects': CarProject,
    'bike_projects': BikeProject,
}

# 通过 project 外键关联项目的业务模块 → 所属项目模型
PROJECT_BOUND_MODULES = {
    'car_contracts': CarProject,
    'car_settlements': CarProject,
    'car_investments': CarProject,
    'bike_contracts': BikeProject,
    'bike_settlements': BikeProject,
    'bike_investments': BikeProject,
}

def supported_scopes(module):
    """某模块可配置的范围，供前端限制下拉选项"""
    return rbac.supported_scopes(module)


def _user_department(user):
    profile = rbac.get_profile(user)
    return getattr(profile, 'department', None) if profile else None


def projects_in_scope(user, project_model, scope):
    """按指定范围返回项目查询集

    单独暴露是为了让看板这类「一个模块聚合两条业务线」的场景
    能用 dashboard 自己的范围，而不是回落到各业务线的范围。
    """
    if user.is_superuser or scope in ('all', 'line'):
        return project_model.objects.all()
    if scope == 'none':
        return project_model.objects.none()
    if scope == 'own':
        return project_model.objects.filter(owner=user)
    if scope == 'dept':
        department = _user_department(user)
        if not department:
            # 没填部门的人配了 dept 范围 → 看不到任何数据，而不是看到全部
            return project_model.objects.none()
        return project_model.objects.filter(owner__profile__department=department)
    return project_model.objects.none()


def scoped_projects(user, module, action='view'):
    """返回该用户在某模块下可见的项目查询集

    module 必须是 car_projects / bike_projects 之一。
    """
    project_model = PROJECT_MODELS.get(module)
    if project_model is None:
        return None
    return projects_in_scope(user, project_model, rbac.scope_of(user, module, action))


def visible_ids_by_module(user, module, action='view'):
    """返回 (汽车小区ID列表, 单车小区ID列表)

    None 表示该业务线不受限制（all），调用方据此跳过过滤，
    避免为「全部可见」的用户多加两条子查询。
    """
    scope = rbac.scope_of(user, module, action)
    if user.is_superuser or scope in ('all', 'line'):
        return None, None

    car_ids = list(projects_in_scope(user, CarProject, scope).values_list('project_id', flat=True))
    bike_ids = list(projects_in_scope(user, BikeProject, scope).values_list('project_id', flat=True))
    return car_ids, bike_ids


def visible_project_ids(user, module, action='view'):
    """可见项目的 project_id 列表（平台小区ID）"""
    qs = scoped_projects(user, module, action)
    if qs is None:
        return []
    return list(qs.values_list('project_id', flat=True))


def scope_queryset(queryset, user, module, action='view'):
    """按数据范围裁剪查询集

    未登记范围的模块（如往来单位）只支持 all/none，
    配成 own/dept 时返回空集，避免越权。
    """
    if user.is_superuser:
        return queryset

    scope = rbac.scope_of(user, module, action)
    if scope in ('all', 'line'):
        return queryset
    if scope == 'none':
        return queryset.none()

    # 项目表：直接按主键过滤
    if module in PROJECT_MODELS:
        projects = scoped_projects(user, module, action)
        return queryset.filter(id__in=projects.values('id'))

    # 合同 / 结算 / 投入：经 project 外键过滤
    project_model = PROJECT_BOUND_MODULES.get(module)
    if project_model is not None:
        project_module = (
            'car_projects' if project_model is CarProject else 'bike_projects'
        )
        ids = scoped_projects(user, project_module, action).values('project_id')
        return queryset.filter(project_id__in=ids)

    # 项目文件：一份文件可关联多业务线项目，取并集
    if module == 'documents':
        car_ids = scoped_projects(user, 'car_projects', action).values('project_id')
        bike_ids = scoped_projects(user, 'bike_projects', action).values('project_id')
        document_ids = ProjectDocumentLink.objects.filter(
            Q(business_line='car', project_id__in=car_ids)
            | Q(business_line='bike', project_id__in=bike_ids)
        ).values('document_id')
        return queryset.filter(id__in=document_ids)

    # 其余模块没有项目归属，own/dept 无法表达 → 空集
    return queryset.none()


def project_in_scope(user, module, project_id, action='view'):
    """判断某个 project_id 是否在用户范围内，用于写入前校验"""
    if user.is_superuser:
        return True
    scope = rbac.scope_of(user, module, action)
    if scope in ('all', 'line'):
        return True
    if scope == 'none':
        return False

    project_model = PROJECT_MODELS.get(module)
    if project_model is None:
        project_model = PROJECT_BOUND_MODULES.get(module)
    if project_model is None:
        return False

    project_module = (
        'car_projects' if project_model is CarProject else 'bike_projects'
    )
    return scoped_projects(user, project_module, action).filter(
        project_id=project_id
    ).exists()


def scope_summary(user):
    """当前用户在各模块的范围，便于前端提示与排查"""
    return {
        module: rbac.scope_of(user, module, 'view')
        for module, _, _ in rbac.MODULES
    }
