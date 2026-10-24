"""收付双方由外键改为 6 个纯文本列

单据里的收款方、付款方不再引用往来单位表，而是各自存一份名称 / 开户行 /
账号。前端仍可从「往来单位」下拉一次性带出，但确认录入后就是死数据：
对方改名、换账户都不会回写历史单据，报表也不必回查字典表。

老数据通过 RunPython 把外键指向的单位名称补进新增的两列（开户行与账号
在 0004 已固化过），因此升级不丢信息。删除外键后，往来单位表退化为
一张纯粹的「常用收付单位」备选清单。
"""

from django.conf import settings
from django.db import migrations, models

# 受影响的三张业务表（汽车/单车各一张结算、各一张投入）
MODELS = (
    'CarSettlement',
    'BikeSettlement',
    'CarProjectInvestment',
    'BikeProjectInvestment',
)

# 名称列与原外键列的对应关系
PAIRS = (
    ('payee_partner', 'payee_name'),
    ('payer_partner', 'payer_name'),
)


def backfill_names(apps, schema_editor):
    """把外键指向的往来单位名称写进新增的名称列"""
    for model_name in MODELS:
        Model = apps.get_model('core', model_name)
        for fk_field, name_field in PAIRS:
            rows = Model.objects.filter(
                **{f'{fk_field}__isnull': False}
            ).values_list('id', f'{fk_field}__name')
            pending = [
                Model(pk=pk, **{name_field: partner_name})
                for pk, partner_name in rows.iterator()
                if partner_name
            ]
            if pending:
                Model.objects.bulk_update(pending, [name_field], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_partner_account_snapshot'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1. 先加列，才能把老单据的单位名称搬过来
        migrations.AddField(
            model_name='carsettlement',
            name='payee_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款方名称'),
        ),
        migrations.AddField(
            model_name='carsettlement',
            name='payer_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款方名称'),
        ),
        migrations.AddField(
            model_name='bikesettlement',
            name='payee_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款方名称'),
        ),
        migrations.AddField(
            model_name='bikesettlement',
            name='payer_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款方名称'),
        ),
        migrations.AddField(
            model_name='carprojectinvestment',
            name='payee_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款方名称'),
        ),
        migrations.AddField(
            model_name='carprojectinvestment',
            name='payer_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款方名称'),
        ),
        migrations.AddField(
            model_name='bikeprojectinvestment',
            name='payee_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款方名称'),
        ),
        migrations.AddField(
            model_name='bikeprojectinvestment',
            name='payer_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款方名称'),
        ),
        # 2. 回填名称，之后才敢删外键
        migrations.RunPython(backfill_names, migrations.RunPython.noop),
        # 3. 删掉两个外键与重复的「付款账号末四位」
        migrations.RemoveField(model_name='carsettlement', name='payee_partner'),
        migrations.RemoveField(model_name='carsettlement', name='payer_partner'),
        migrations.RemoveField(model_name='carsettlement', name='payer_account_tail'),
        migrations.RemoveField(model_name='bikesettlement', name='payee_partner'),
        migrations.RemoveField(model_name='bikesettlement', name='payer_partner'),
        migrations.RemoveField(model_name='bikesettlement', name='payer_account_tail'),
        migrations.RemoveField(model_name='carprojectinvestment', name='payee_partner'),
        migrations.RemoveField(model_name='carprojectinvestment', name='payer_partner'),
        migrations.RemoveField(model_name='carprojectinvestment', name='payer_account_tail'),
        migrations.RemoveField(model_name='bikeprojectinvestment', name='payee_partner'),
        migrations.RemoveField(model_name='bikeprojectinvestment', name='payer_partner'),
        migrations.RemoveField(model_name='bikeprojectinvestment', name='payer_account_tail'),
        # 4. 开户行不再由系统固化，去掉旧的 help_text
        migrations.AlterField(
            model_name='carsettlement',
            name='payee_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款开户行'),
        ),
        migrations.AlterField(
            model_name='carsettlement',
            name='payer_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款开户行'),
        ),
        migrations.AlterField(
            model_name='bikesettlement',
            name='payee_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款开户行'),
        ),
        migrations.AlterField(
            model_name='bikesettlement',
            name='payer_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款开户行'),
        ),
        migrations.AlterField(
            model_name='carprojectinvestment',
            name='payee_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款开户行'),
        ),
        migrations.AlterField(
            model_name='carprojectinvestment',
            name='payer_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款开户行'),
        ),
        migrations.AlterField(
            model_name='bikeprojectinvestment',
            name='payee_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='收款开户行'),
        ),
        migrations.AlterField(
            model_name='bikeprojectinvestment',
            name='payer_bank_name',
            field=models.CharField(blank=True, max_length=200, null=True, verbose_name='付款开户行'),
        ),
        # 5. 按单位名称对账、汇总出报表，名称列各补一条索引
        migrations.AddIndex(
            model_name='carsettlement',
            index=models.Index(fields=['payee_name'], name='car_settlem_payee_n_9704c2_idx'),
        ),
        migrations.AddIndex(
            model_name='carsettlement',
            index=models.Index(fields=['payer_name'], name='car_settlem_payer_n_1d61da_idx'),
        ),
        migrations.AddIndex(
            model_name='bikesettlement',
            index=models.Index(fields=['payee_name'], name='bike_settle_payee_n_917f21_idx'),
        ),
        migrations.AddIndex(
            model_name='bikesettlement',
            index=models.Index(fields=['payer_name'], name='bike_settle_payer_n_c90964_idx'),
        ),
        migrations.AddIndex(
            model_name='carprojectinvestment',
            index=models.Index(fields=['payee_name'], name='car_project_payee_n_8c5c0a_idx'),
        ),
        migrations.AddIndex(
            model_name='carprojectinvestment',
            index=models.Index(fields=['payer_name'], name='car_project_payer_n_1abfda_idx'),
        ),
        migrations.AddIndex(
            model_name='bikeprojectinvestment',
            index=models.Index(fields=['payee_name'], name='bike_projec_payee_n_95e1ec_idx'),
        ),
        migrations.AddIndex(
            model_name='bikeprojectinvestment',
            index=models.Index(fields=['payer_name'], name='bike_projec_payer_n_647579_idx'),
        ),
    ]
