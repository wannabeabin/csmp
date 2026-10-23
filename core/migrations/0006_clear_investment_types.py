"""清空投入表的初始类型

投入类型并入字典时预置了 7 项（设备采购、设备扩容……），但各家的投入
口径差异很大，预置清单反而容易让用户先照着填、再回头改。改为初始为空，
由管理员按自己的科目在「费用类型」页（适用范围选「投入」）维护。

已有引用的类型不硬删：外键是 PROTECT，硬删会让历史记录指向不存在的类型；
这类改为停用，保留历史显示。
"""
from django.db import migrations

INVESTMENT_TYPES = [
    ('设备采购', 10),
    ('设备扩容', 20),
    ('安装施工', 30),
    ('报批报建', 40),
    ('配电改造', 50),
    ('运维维修', 60),
    ('其他', 70),
]

INVESTMENT_MODELS = ('carprojectinvestment', 'bikeprojectinvestment')


def drop_investment_types(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')

    used_ids = set()
    for model_name in INVESTMENT_MODELS:
        Model = apps.get_model('core', model_name)
        used_ids.update(
            Model.objects.values_list('investment_type_id', flat=True)
        )

    for fee in FeeType.objects.filter(scope='investment'):
        if fee.id in used_ids:
            # 已被投入记录引用：只能停用，删掉会让历史记录悬空
            if fee.is_active:
                fee.is_active = False
                fee.save(update_fields=['is_active'])
        else:
            fee.delete()


def restore_investment_types(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    for name, order in INVESTMENT_TYPES:
        FeeType.objects.get_or_create(
            name=name, scope='investment',
            defaults={'sort_order': order, 'is_active': True},
        )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_merge_investment_types'),
    ]

    operations = [
        migrations.RunPython(drop_investment_types, restore_investment_types),
    ]
