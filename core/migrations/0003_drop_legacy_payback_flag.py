"""删除旧库残留的 user_profiles.can_view_payback 列

回本页已下线，字段从模型和 initial 迁移中移除；但**在此前建过库的环境**
里（含开发机与已部署服务器），这一列仍在表中且 NOT NULL、无默认值。
新建用户时 INSERT 不再带该列，会直接违反约束，接口报 500：

    IntegrityError: NOT NULL constraint failed: user_profiles.can_view_payback

这里在列仍存在时删除它；新库（由当前 0001 建成，本就没有该列）跳过，
不产生任何改动。
"""
from django.db import migrations, models


COLUMN = 'can_view_payback'


def drop_legacy_column(apps, schema_editor):
    UserProfile = apps.get_model('core', 'UserProfile')
    connection = schema_editor.connection
    table = UserProfile._meta.db_table

    with connection.cursor() as cursor:
        columns = {
            col.name
            for col in connection.introspection.get_table_description(cursor, table)
        }
    if COLUMN not in columns:
        return

    # 构造一个不在模型里的字段描述，复用 schema_editor 的跨库删除实现：
    # SQLite 3.35+ 走 ALTER TABLE DROP COLUMN，旧版本自动回退到重建表
    field = models.BooleanField(default=False)
    field.set_attributes_from_name(COLUMN)
    field.model = UserProfile
    schema_editor.remove_field(UserProfile, field)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_password_reset_temp_password_encrypted'),
    ]

    operations = [
        # 回滚不恢复该列：模型已不再使用，恢复反而会让约束问题重现
        migrations.RunPython(drop_legacy_column, migrations.RunPython.noop),
    ]
