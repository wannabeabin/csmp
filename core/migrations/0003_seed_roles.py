"""初始化内置角色，并把现有用户映射到最接近的角色

迁移完成后，用户权限改由角色驱动；26 个布尔位保留作兼容回退。
"""
from django.db import migrations


def seed_roles(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    UserProfile = apps.get_model('core', 'UserProfile')

    from core.rbac import BUILTIN_ROLES, assign_legacy_role

    role_map = {}
    for spec in BUILTIN_ROLES:
        role, _ = Role.objects.update_or_create(
            code=spec['code'],
            defaults={
                'name': spec['name'],
                'description': spec['description'],
                'permissions': spec['permissions'],
                'is_system': True,
                'sort_order': spec['sort_order'],
            },
        )
        role_map[spec['code']] = role

    # 已有用户按其布尔权限推断角色。超级管理员额外授予管理员角色，
    # 保证前端展示的角色与实际权限一致（超管本身不受权限矩阵限制）。
    for profile in UserProfile.objects.all():
        if profile.roles.exists():
            continue
        if getattr(profile.user, 'is_superuser', False):
            code = 'admin'
        else:
            code = assign_legacy_role(profile)
        profile.roles.add(role_map[code])


def unseed_roles(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    Role.objects.filter(code__in=['admin', 'finance', 'operator', 'viewer']).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_userprofile_department_role_userprofile_roles'),
    ]

    operations = [
        migrations.RunPython(seed_roles, unseed_roles),
    ]
