"""预置两个投入类型：施工费、资源费

投入类型初始为空、由管理员自行维护，但这两项是目前确定在用的科目，
直接作为初始数据写入，避免每个新环境都要手工补一遍。
其余科目仍在「费用类型」页（适用范围选「投入」）自行新增。
"""
from django.db import migrations

INVESTMENT_TYPES = [
    ('施工费', 10),
    ('资源费', 20),
]


def add_types(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    for name, order in INVESTMENT_TYPES:
        FeeType.objects.get_or_create(
            name=name, scope='investment',
            defaults={'sort_order': order, 'is_active': True},
        )


def remove_types(apps, schema_editor):
    """降级时清理这两项

    已被投入记录引用的不硬删（外键 PROTECT，硬删会中断降级并丢数据），
    改为停用后保留，等使用方自行处理。
    """
    FeeType = apps.get_model('core', 'SettlementFeeType')
    used_ids = set()
    for model_name in ('carprojectinvestment', 'bikeprojectinvestment'):
        Model = apps.get_model('core', model_name)
        used_ids.update(Model.objects.values_list('investment_type_id', flat=True))

    for fee in FeeType.objects.filter(
        scope='investment', name__in=[name for name, _ in INVESTMENT_TYPES],
    ):
        if fee.id in used_ids:
            fee.is_active = False
            fee.save(update_fields=['is_active'])
        else:
            fee.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0006_clear_investment_types'),
    ]

    operations = [
        migrations.RunPython(add_types, remove_types),
    ]
