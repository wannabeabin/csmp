"""core 应用配置"""
from django.apps import AppConfig
from django.db.backends.signals import connection_created


def _setup_sqlite(signal, sender, connection, **kwargs):
    """SQLite 连接建立后设置 WAL 与同步级别

    必须是模块级函数：定义在 ready() 内部的局部函数只会被 signal 的
    弱引用持有，随时可能被回收，PRAGMA 就悄悄失效了
    （synchronous 是每连接设置，失效后回落到 FULL，写入明显变慢）。
    """
    if connection.vendor != 'sqlite':
        return
    with connection.cursor() as cursor:
        # WAL 模式：写入不阻塞读取，断电损坏概率更低
        cursor.execute('PRAGMA journal_mode=WAL;')
        # NORMAL 级别：平衡性能和安全性，WAL 模式下足够安全
        cursor.execute('PRAGMA synchronous=NORMAL;')


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        connection_created.connect(
            _setup_sqlite, dispatch_uid='core.sqlite_wal',
        )
