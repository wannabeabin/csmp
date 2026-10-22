"""结算表的 fee_type 由名称字符串改为外键

原实现把类型名直接存在结算表里，改名会让历史单据对不上，也不易约束。
改为外键后，展示与统计统一走字典表，改名自动生效。

分两步落列：先建可空列，再改成非空。SQLite 不允许直接 ADD COLUMN
NOT NULL 且无默认值，这样写在各数据库上都能跑通。
"""
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0008_alter_bikesettlement_fee_type_and_more'),
    ]

    operations = [
        # 旧索引建在要删除的 fee_type 列上，SQLite 删列时会因索引失效而报错，
        # 必须先删索引。payee/payer 的两条与外键自动索引重复，一并清理。
        migrations.RemoveIndex(
            model_name='carsettlement',
            name='car_settlem_fee_typ_b64398_idx',
        ),
        migrations.RemoveIndex(
            model_name='carsettlement',
            name='car_settlem_payee_p_e65274_idx',
        ),
        migrations.RemoveIndex(
            model_name='carsettlement',
            name='car_settlem_payer_p_469713_idx',
        ),
        migrations.RemoveIndex(
            model_name='bikesettlement',
            name='bike_settle_fee_typ_8434b2_idx',
        ),
        migrations.RemoveIndex(
            model_name='bikesettlement',
            name='bike_settle_payee_p_6d34a1_idx',
        ),
        migrations.RemoveIndex(
            model_name='bikesettlement',
            name='bike_settle_payer_p_dcacc4_idx',
        ),
        migrations.RemoveField(
            model_name='carsettlement',
            name='fee_type',
        ),
        migrations.RemoveField(
            model_name='bikesettlement',
            name='fee_type',
        ),
        migrations.AddField(
            model_name='carsettlement',
            name='fee_type',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_settlements',
                to='core.settlementfeetype',
                verbose_name='费用类型',
            ),
        ),
        migrations.AddField(
            model_name='bikesettlement',
            name='fee_type',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_settlements',
                to='core.settlementfeetype',
                verbose_name='费用类型',
            ),
        ),
        migrations.AlterField(
            model_name='carsettlement',
            name='fee_type',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_settlements',
                to='core.settlementfeetype',
                verbose_name='费用类型',
            ),
        ),
        migrations.AlterField(
            model_name='bikesettlement',
            name='fee_type',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_settlements',
                to='core.settlementfeetype',
                verbose_name='费用类型',
            ),
        ),
    ]
