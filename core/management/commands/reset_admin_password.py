"""
重置超级管理员密码
用法：
  python3 manage.py reset_admin_password          # 重置 admin 用户密码为 admin123
  python3 manage.py reset_admin_password username # 重置指定用户密码为 admin123
  python3 manage.py reset_admin_password username new_password
"""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User


class Command(BaseCommand):
    help = '重置管理员密码（超管忘记密码时使用）'

    def add_arguments(self, parser):
        parser.add_argument('username', nargs='?', default='admin', help='用户名（默认 admin）')
        parser.add_argument('password', nargs='?', default='admin123', help='新密码（默认 admin123）')

    def handle(self, *args, **options):
        username = options['username']
        password = options['password']

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            # 如果 admin 不存在，创建一个
            if username == 'admin':
                user = User.objects.create_superuser(
                    username='admin',
                    email='admin@example.com',
                    password=password,
                )
                self.stdout.write(self.style.SUCCESS(
                    f'超级管理员 admin 已创建，密码：{password}'
                ))
                return
            else:
                self.stdout.write(self.style.ERROR(f'用户 {username} 不存在'))
                return

        user.set_password(password)
        user.save()

        self.stdout.write(self.style.SUCCESS(
            f'用户 {username} 的密码已重置为：{password}'
        ))

        if user.is_superuser:
            self.stdout.write(self.style.WARNING('该用户是超级管理员'))
        else:
            self.stdout.write(self.style.WARNING('注意：该用户不是超级管理员'))
