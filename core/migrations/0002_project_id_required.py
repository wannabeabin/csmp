"""小区ID 改为必填

项目表是业务主数据：合同、结算、投入、文件都通过 project_id 关联项目，
允许为空会造出挂不上任何业务数据的孤立项目，也让「立项 → 补合同」在
第一步就断掉。

库中不存在空值记录（无数据），可以直接加非空约束；若有历史空值，本
迁移会在 SQLite 重建表时失败，需要先补齐或删除这些项目。
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='carproject',
            name='project_id',
            field=models.CharField(
                help_text='平台建站生成的小区ID，纯数字；合同/结算/投入都靠它关联，所以必填',
                max_length=50, unique=True, verbose_name='小区ID',
            ),
        ),
        migrations.AlterField(
            model_name='bikeproject',
            name='project_id',
            field=models.CharField(
                help_text='平台建站生成的小区ID，纯数字；合同/结算/投入都靠它关联，所以必填',
                max_length=50, unique=True, verbose_name='小区ID',
            ),
        ),
    ]
