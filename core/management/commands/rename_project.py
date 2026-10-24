"""受控改号：项目编号与全部业务引用一次改到位

项目编号是合同、结算、投入、项目文件关联项目的唯一依据，界面上已禁止
编辑——改号会让这些记录整体悬空。但现实中仍有三类合法场景：录错编号、
平台重新发号、项目合并拆分。这时用本命令，在同一事务里把项目表和所有
引用表一起改，避免手工逐条改漏掉某张表。

用法：
  python3 manage.py rename_project P0010 P010 --line car --dry-run
  python3 manage.py rename_project P0010 P010 --line car

只改一条业务线：汽车与单车的 project_id 是两套独立号段，同一个编号在
两边可能都存在，因此 --line 必须显式指定，不做猜测。
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import (
    BikeContract,
    BikeProject,
    BikeProjectFile,
    BikeProjectInvestment,
    BikeSettlement,
    CarContract,
    CarProject,
    CarProjectFile,
    CarProjectInvestment,
    CarSettlement,
    OperationLog,
)

# 每条业务线的项目表与全部引用表，(显示名, 模型, 外键字段名)
LINES = {
    'car': {
        'label': '汽车',
        'project': CarProject,
        'related': [
            ('合同', CarContract, 'project_id'),
            ('结算', CarSettlement, 'project_id'),
            ('投入', CarProjectInvestment, 'project_id'),
            ('项目文件', CarProjectFile, 'project_id'),
        ],
    },
    'bike': {
        'label': '单车',
        'project': BikeProject,
        'related': [
            ('合同', BikeContract, 'project_id'),
            ('结算', BikeSettlement, 'project_id'),
            ('投入', BikeProjectInvestment, 'project_id'),
            ('项目文件', BikeProjectFile, 'project_id'),
        ],
    },
}


class Command(BaseCommand):
    help = '受控改号：一次性修改项目编号及其全部业务引用'

    def add_arguments(self, parser):
        parser.add_argument('old_id', help='原小区ID')
        parser.add_argument('new_id', help='新小区ID')
        parser.add_argument(
            '--line', required=True, choices=sorted(LINES),
            help='业务线：car（汽车）或 bike（单车）',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='只统计影响面，不写数据库',
        )

    def handle(self, *args, **options):
        old_id = (options['old_id'] or '').strip()
        new_id = (options['new_id'] or '').strip()
        line = options['line']
        dry_run = options['dry_run']

        config = LINES[line]
        project_model = config['project']

        if not old_id or not new_id:
            raise CommandError('新旧小区ID都不能为空')
        if old_id == new_id:
            raise CommandError('新旧小区ID相同，无需修改')

        try:
            project = project_model.objects.get(project_id=old_id)
        except project_model.DoesNotExist:
            raise CommandError(f'{config["label"]}线没有编号为 {old_id} 的项目')

        if project_model.objects.filter(project_id=new_id).exists():
            raise CommandError(
                f'{config["label"]}线已存在编号 {new_id} 的项目，请先确认是否重复'
            )

        # 先算影响面：dry-run 与正式执行走同一套统计，输出才对得上
        counts = []
        total = 0
        for label, model, field in config['related']:
            n = model.objects.filter(**{field: old_id}).count()
            counts.append((label, model, field, n))
            total += n

        self.stdout.write(f'{config["label"]}线：{old_id} → {new_id}')
        for label, _, _, n in counts:
            self.stdout.write(f'  {label:<8}{n:>6} 条')
        self.stdout.write(f'  {"合计":<8}{total:>6} 条引用')

        if dry_run:
            self.stdout.write(self.style.WARNING('[dry-run] 未写入数据库'))
            return

        now = timezone.now()
        with transaction.atomic():
            for _, model, field, _count in counts:
                # 走 update() 不会触发 auto_now，updated_at 要显式带上，
                # 否则这批被改过的记录在「最近修改」排序里仍停在旧时间
                model.objects.filter(**{field: old_id}).update(
                    project_id=new_id, updated_at=now,
                )
            project_model.objects.filter(project_id=old_id).update(
                project_id=new_id, updated_at=now,
            )

            OperationLog.objects.create(
                user=None,
                username='命令行',
                action='update',
                table_name=project_model._meta.db_table,
                record_id=project.id,
                record_desc=f'{project.project_name}：{old_id} → {new_id}',
                changes=(
                    '{"project_id": {"old": "%s", "new": "%s"}, '
                    '"related_count": %d}'
                ) % (old_id, new_id, total),
                ip_address='',
            )

        self.stdout.write(self.style.SUCCESS(
            f'✓ 已改号：{old_id} → {new_id}，同步 {total} 条业务引用'
        ))
