"""投入类型并入费用类型字典

原来投入类型硬编码在 BaseProjectInvestment.INVESTMENT_TYPE_CHOICES，新增
一个类型要改代码发版，也无法停用、排序、改名。并入字典后与结算共用一套
维护界面，用 scope 区分适用范围，两个下拉互不串台。

- 字典加 scope（settlement / investment），唯一约束从「名称」改为
  「名称 + 适用范围」——两边都有「其他」，不能全局唯一
- 投入表 investment_type 从字符串换成外键，先加临时列回填再删旧列，
  保证已有数据不丢
- 存量投入类型的值若不在初始清单里，自动补录进字典（scope=investment）
"""
from django.db import migrations, models
import django.db.models.deletion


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


def seed_investment_types(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    for name, order in INVESTMENT_TYPES:
        FeeType.objects.get_or_create(
            name=name, scope='investment',
            defaults={'sort_order': order},
        )


def unseed_investment_types(apps, schema_editor):
    FeeType = apps.get_model('core', 'SettlementFeeType')
    FeeType.objects.filter(
        scope='investment', name__in=[name for name, _ in INVESTMENT_TYPES],
    ).delete()


def backfill_investment_type(apps, schema_editor):
    """把旧的字符串投入类型映射成字典 id

    旧值为空的归到「其他」，保证随后改成非空时不会失败。
    """
    FeeType = apps.get_model('core', 'SettlementFeeType')
    fallback = FeeType.objects.filter(name='其他', scope='investment').first()

    for model_name in INVESTMENT_MODELS:
        Model = apps.get_model('core', model_name)
        for row in Model.objects.values('id', 'investment_type_old'):
            name = (row['investment_type_old'] or '').strip()
            fee = None
            if name:
                fee = FeeType.objects.filter(name=name, scope='investment').first()
                if fee is None:
                    # 历史遗留的自定义类型，补录进字典而不是丢弃
                    fee = FeeType.objects.create(
                        name=name, scope='investment', sort_order=900,
                    )
            if fee is None:
                fee = fallback
            if fee is None:
                continue
            Model.objects.filter(pk=row['id']).update(investment_type=fee.pk)


def noop(apps, schema_editor):
    pass


def restore_investment_type(apps, schema_editor):
    """反向：把字典名称写回字符串列（供降级用）"""
    for model_name in INVESTMENT_MODELS:
        Model = apps.get_model('core', model_name)
        for row in Model.objects.select_related('investment_type').all():
            name = row.investment_type.name if row.investment_type_id else ''
            Model.objects.filter(pk=row.pk).update(investment_type_old=name)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_investment_drop_date_and_dup_indexes'),
    ]

    operations = [
        # ---- 字典：加适用范围，唯一约束改为（名称 + 适用范围）----
        migrations.AddField(
            model_name='settlementfeetype',
            name='scope',
            field=models.CharField(
                choices=[('settlement', '结算'), ('investment', '投入')],
                default='settlement', max_length=20, verbose_name='适用范围',
            ),
        ),
        migrations.AlterField(
            model_name='settlementfeetype',
            name='name',
            field=models.CharField(max_length=30, verbose_name='名称'),
        ),
        migrations.AlterModelOptions(
            name='settlementfeetype',
            options={
                'ordering': ['scope', 'sort_order', 'id'],
                'verbose_name': '费用类型',
                'verbose_name_plural': '费用类型',
            },
        ),
        migrations.AddConstraint(
            model_name='settlementfeetype',
            constraint=models.UniqueConstraint(
                fields=('name', 'scope'), name='uniq_fee_type_name_scope',
            ),
        ),
        migrations.RunPython(seed_investment_types, unseed_investment_types),

        # ---- 投入表：字符串类型 → 外键 ----
        # 旧索引建在 investment_type 上，改名/删列时会因索引失效报错，先删
        migrations.RemoveIndex(
            model_name='carprojectinvestment',
            name='car_project_investm_cb969e_idx',
        ),
        migrations.RemoveIndex(
            model_name='bikeprojectinvestment',
            name='bike_projec_investm_a83ddb_idx',
        ),
        migrations.RenameField(
            model_name='carprojectinvestment',
            old_name='investment_type',
            new_name='investment_type_old',
        ),
        migrations.RenameField(
            model_name='bikeprojectinvestment',
            old_name='investment_type',
            new_name='investment_type_old',
        ),
        migrations.AddField(
            model_name='carprojectinvestment',
            name='investment_type',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_investments',
                to='core.settlementfeetype',
                verbose_name='投入类型',
            ),
        ),
        migrations.AddField(
            model_name='bikeprojectinvestment',
            name='investment_type',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_investments',
                to='core.settlementfeetype',
                verbose_name='投入类型',
            ),
        ),
        migrations.RunPython(backfill_investment_type, noop),
        migrations.RemoveField(
            model_name='carprojectinvestment',
            name='investment_type_old',
        ),
        migrations.RemoveField(
            model_name='bikeprojectinvestment',
            name='investment_type_old',
        ),
        migrations.AlterField(
            model_name='carprojectinvestment',
            name='investment_type',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_investments',
                to='core.settlementfeetype',
                verbose_name='投入类型',
            ),
        ),
        migrations.AlterField(
            model_name='bikeprojectinvestment',
            name='investment_type',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='%(class)s_investments',
                to='core.settlementfeetype',
                verbose_name='投入类型',
            ),
        ),
    ]
