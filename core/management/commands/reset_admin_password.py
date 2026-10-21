"""
重置超级管理员密码
用法：
  python3 manage.py reset_admin_password                    # 重置 admin 密码（随机生成并打印）
  python3 manage.py reset_admin_password username           # 重置指定用户密码（随机生成并打印）
  python3 manage.py reset_admin_password username new_pass  # 指定新密码
"""
import secrets
import string

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from rest_framework.authtoken.models import Token


def _generate_password(length=16):
    alphabet = string.ascii_letters + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(length))


class Command(BaseCommand):
    help = '重置管理员密码（超管忘记密码时使用）'

    def add_arguments(self, parser):
        parser.add_argument('username', nargs='?', default='admin', help='用户名（默认 admin）')
        parser.add_argument(
            'password', nargs='?', default=None,
            help='新密码；不填则随机生成，避免留下 admin123 这类固定口令',
        )

    def handle(self, *args, **options):
        username = options['username']
        password = options['password'] or _generate_password()
        generated = options['password'] is None

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            # 如果 admin 不存在，创建一个
            if username != 'admin':
                self.stdout.write(self.style.ERROR(f'用户 {username} 不存在'))
                return
            User.objects.create_superuser(
                username='admin',
                email='admin@example.com',
                password=password,
            )
            self.stdout.write(self.style.SUCCESS(
                f'超级管理员 admin 已创建，密码：{password}'
            ))
            return

        user.set_password(password)
        user.save()

        # 与改密/重置接口保持一致：旧令牌必须立刻失效，
        # 否则拿到过令牌的人仍能继续使用，重置密码等于没做。
        Token.objects.filter(user=user).delete()

        self.stdout.write(self.style.SUCCESS(
            f'用户 {username} 的密码已重置为：{password}'
        ))
        if generated:
            self.stdout.write(self.style.WARNING('该密码为随机生成，仅显示这一次，请立即修改'))

        if user.is_superuser:
            self.stdout.write(self.style.WARNING('该用户是超级管理员'))
        else:
            self.stdout.write(self.style.WARNING('注意：该用户不是超级管理员'))
