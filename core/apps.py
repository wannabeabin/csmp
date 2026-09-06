from django.apps import AppConfig
from django.db.backends.signals import connection_created
from django.dispatch import receiver


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        # SQLite 连接建立后设置 WAL 模式
        @receiver(connection_created)
        def setup_sqlite_wal(sender, connection, **kwargs):
            if connection.vendor == 'sqlite':
                with connection.cursor() as cursor:
                    # WAL 模式：写入不阻塞读取，断电损坏概率更低
                    cursor.execute('PRAGMA journal_mode=WAL;')
                    # NORMAL 级别：平衡性能和安全性，WAL 模式下足够安全
                    cursor.execute('PRAGMA synchronous=NORMAL;')
