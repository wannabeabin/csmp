"""结算费用类型收敛为四项：电费、服务费、场地费、押金

原来的「分成」「其他」不再使用：合同表已移除分成相关字段，结算只登记
结果金额；「其他」作为兜底容易被滥用，会让统计口径变模糊。

已被结算记录引用的类型不物理删除，改为停用 —— 硬删会让历史单据指向
不存在的类型，编辑时被「类型不存在」拦住。
"""
from django.db import migrations


# 保留下来的类型及其排序（押金从 50 前移到 40，去掉空档）
KEEP_ORDER = {'押金': 40}
DROP_TYPES = ('分成', '其他')


def forwards(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    CarSettlement = apps.get_model('core', 'CarSettlement')
    BikeSettlement = apps.get_model('core', 'BikeSettlement')

    for name, order in KEEP_ORDER.items():
        FeeType.objects.filter(name=name).update(sort_order=order)

    for name in DROP_TYPES:
        fee = FeeType.objects.filter(name=name).first()
        if fee is None:
            continue
        used = (
            CarSettlement.objects.filter(fee_type=fee).exists()
            or BikeSettlement.objects.filter(fee_type=fee).exists()
        )
        if used:
            FeeType.objects.filter(pk=fee.pk).update(is_active=False)
        else:
            fee.delete()


def backwards(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    for name, order in (('分成', 40), ('其他', 60)):
        FeeType.objects.update_or_create(
            name=name, defaults={'sort_order': order, 'is_active': True},
        )
    FeeType.objects.filter(name='押金').update(sort_order=50)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_project_id_required'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
