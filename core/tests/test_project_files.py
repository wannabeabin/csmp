"""项目文件与杂项备查

两张表都从「类型字典」选类型（scope 分别为 project_file / misc），附件走
统一的上传下载逻辑。项目文件必须挂小区，杂项备查不挂任何小区。
"""
import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from core.models import (
    BikeProjectFile,
    BusinessType,
    CarProject,
    CarProjectFile,
    MiscRecord,
)

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix='csmp-files-test-')


def tearDownModule():
    shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class FileBaseTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            'file_admin', 'a@a.com', 'Passw0rd!x',
        )
        self.client.force_authenticate(self.admin)
        self.project = CarProject.objects.create(
            project_id='F001', project_name='文件小区',
        )
        self.file_type = BusinessType.objects.get(
            name='结算表单', scope='project_file',
        )
        self.misc_type = BusinessType.objects.get(
            name='框架合同', scope='misc',
        )

    def _file_payload(self, **extra):
        payload = {
            'project_id': 'F001',
            'file_type': self.file_type.id,
            'title': '产权证',
        }
        payload.update(extra)
        return payload

    def _misc_payload(self, **extra):
        payload = {
            'record_type': self.misc_type.id,
            'title': '营业执照',
        }
        payload.update(extra)
        return payload


class ProjectFileCrudTests(FileBaseTests):
    def test_create_with_signing_parties(self):
        """签署双方可留空，也可两侧都填"""
        response = self.client.post(
            '/api/car-project-files/',
            self._file_payload(
                party_a='昆明市不动产登记中心',
                file_no='KM-2025-0001',
                file_date='2025-01-01',
                valid_until='2035-01-01',
            ),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['party_a'], '昆明市不动产登记中心')
        self.assertIsNone(response.data['party_b'])
        self.assertEqual(response.data['file_type_name'], '结算表单')
        self.assertEqual(response.data['project_name'], '文件小区')

        row = CarProjectFile.objects.get()
        self.assertEqual(row.file_type_id, self.file_type.id)

    def test_signing_parties_both_sides(self):
        response = self.client.post(
            '/api/car-project-files/',
            self._file_payload(party_a='甲方公司', party_b='乙方公司', party_c='丙方'),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['party_b'], '乙方公司')
        self.assertEqual(response.data['party_c'], '丙方')

    def test_attachment_can_be_empty(self):
        """纸质档案先登记元信息，附件可后补"""
        response = self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data['file_name'])

    def test_project_required(self):
        payload = self._file_payload()
        payload.pop('project_id')
        response = self.client.post('/api/car-project-files/', payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('project_id', response.data)

    def test_unknown_project_rejected(self):
        response = self.client.post(
            '/api/car-project-files/',
            self._file_payload(project_id='NOT-EXIST'),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('项目不存在', str(response.data))

    def test_type_scope_enforced(self):
        """结算的费用类型不能拿来当文件性质"""
        electricity = BusinessType.objects.get(name='电费', scope='settlement')
        response = self.client.post(
            '/api/car-project-files/',
            self._file_payload(file_type=electricity.id),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('不适用于项目文件', str(response.data))

    def test_inactive_type_rejected_on_create_but_kept_on_edit(self):
        created = self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        )
        self.assertEqual(created.status_code, 201, created.data)

        self.file_type.is_active = False
        self.file_type.save(update_fields=['is_active'])

        # 新建：停用类型不再可选
        response = self.client.post(
            '/api/car-project-files/', self._file_payload(title='新文件'), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已停用', str(response.data))

        # 编辑历史记录：保留原类型，改备注不能拦
        response = self.client.patch(
            f"/api/car-project-files/{created.data['id']}/",
            {'remark': '补充说明'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['file_type'], self.file_type.id)

    def test_valid_until_before_file_date_rejected(self):
        response = self.client.post(
            '/api/car-project-files/',
            self._file_payload(file_date='2025-06-01', valid_until='2025-01-01'),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('有效期', str(response.data))

    def test_archived_project_rejects_new_file(self):
        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        response = self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('已撤场', str(response.data))

    def test_archived_project_still_allows_editing_history(self):
        created = self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        )
        self.assertEqual(created.status_code, 201, created.data)

        self.project.status = '已撤场'
        self.project.save(update_fields=['status'])

        response = self.client.patch(
            f"/api/car-project-files/{created.data['id']}/",
            {'remark': '撤场后补备注'}, format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)

    def test_bike_table_is_separate(self):
        """两条业务线各自一张表，project_id 号段互不影响"""
        from core.models import BikeProject

        BikeProject.objects.create(project_id='F001', project_name='单车小区')
        response = self.client.post(
            '/api/bike-project-files/', self._file_payload(), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(BikeProjectFile.objects.count(), 1)
        self.assertEqual(CarProjectFile.objects.count(), 0)

    def test_export_columns(self):
        from core.views.files import CarProjectFileViewSet

        headers = [label for _, label in CarProjectFileViewSet.EXPORT_COLUMNS]
        for label in ('文件名称', '文件性质', '甲方', '乙方', '有效期至'):
            self.assertIn(label, headers)

    def test_used_type_cannot_be_deleted(self):
        self.client.post('/api/car-project-files/', self._file_payload(), format='json')
        response = self.client.delete(f'/api/business-types/{self.file_type.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertIn('请改为停用', str(response.data))


class ProjectFileUploadTests(FileBaseTests):
    def _create(self):
        return self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        ).data

    def test_upload_then_download(self):
        row = self._create()
        upload = SimpleUploadedFile('产权证.pdf', b'%PDF-1.4 test', content_type='application/pdf')
        response = self.client.post(
            f"/api/car-project-files/{row['id']}/upload-file/",
            {'file': upload}, format='multipart',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['file_name'], '产权证.pdf')
        self.assertEqual(response.data['file_size'], len(b'%PDF-1.4 test'))

        download = self.client.get(f"/api/car-project-files/{row['id']}/download-file/")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b''.join(download.streaming_content), b'%PDF-1.4 test')

    def test_reject_executable(self):
        row = self._create()
        bad = SimpleUploadedFile('evil.html', b'<script>', content_type='text/html')
        response = self.client.post(
            f"/api/car-project-files/{row['id']}/upload-file/",
            {'file': bad}, format='multipart',
        )
        self.assertEqual(response.status_code, 400)

    def test_delete_record_removes_file(self):
        row = self._create()
        upload = SimpleUploadedFile('a.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.client.post(
            f"/api/car-project-files/{row['id']}/upload-file/",
            {'file': upload}, format='multipart',
        )
        stored = CarProjectFile.objects.get(id=row['id']).file_path
        abs_path = os.path.join(TEST_MEDIA_ROOT, stored)
        self.assertTrue(os.path.exists(abs_path))

        response = self.client.delete(f"/api/car-project-files/{row['id']}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(os.path.exists(abs_path))

    def test_remove_file_clears_fields(self):
        row = self._create()
        upload = SimpleUploadedFile('a.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.client.post(
            f"/api/car-project-files/{row['id']}/upload-file/",
            {'file': upload}, format='multipart',
        )
        response = self.client.post(f"/api/car-project-files/{row['id']}/remove-file/")
        self.assertEqual(response.status_code, 200, response.data)

        obj = CarProjectFile.objects.get(id=row['id'])
        self.assertFalse(obj.file_path)
        self.assertFalse(obj.file_name)


class MiscRecordTests(FileBaseTests):
    def test_create_company_level(self):
        response = self.client.post(
            '/api/misc-records/',
            self._misc_payload(
                party_a='我方公司', party_b='保险公司', party_c='经纪公司',
                sign_date='2025-01-01', valid_until='2026-01-01',
            ),
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['record_type_name'], '框架合同')
        self.assertEqual(response.data['party_b'], '保险公司')
        self.assertEqual(response.data['party_c'], '经纪公司')

        row = MiscRecord.objects.get()
        self.assertEqual(row.title, '营业执照')
        self.assertFalse(hasattr(row, 'project_id'))

    def test_type_scope_enforced(self):
        electricity = BusinessType.objects.get(name='电费', scope='settlement')
        response = self.client.post(
            '/api/misc-records/',
            self._misc_payload(record_type=electricity.id),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('不适用于杂项备查', str(response.data))

    def test_valid_until_before_sign_date_rejected(self):
        response = self.client.post(
            '/api/misc-records/',
            self._misc_payload(sign_date='2025-06-01', valid_until='2025-01-01'),
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_title_required(self):
        payload = self._misc_payload()
        payload.pop('title')
        response = self.client.post('/api/misc-records/', payload, format='json')
        self.assertEqual(response.status_code, 400)

    def test_attachment_upload_and_delete(self):
        created = self.client.post(
            '/api/misc-records/', self._misc_payload(), format='json',
        )
        rid = created.data['id']
        upload = SimpleUploadedFile('license.pdf', b'%PDF-1.4', content_type='application/pdf')
        response = self.client.post(
            f'/api/misc-records/{rid}/upload-file/', {'file': upload}, format='multipart',
        )
        self.assertEqual(response.status_code, 200, response.data)

        stored = MiscRecord.objects.get(id=rid).file_path
        abs_path = os.path.join(TEST_MEDIA_ROOT, stored)
        self.assertTrue(os.path.exists(abs_path))

        self.client.delete(f'/api/misc-records/{rid}/')
        self.assertFalse(os.path.exists(abs_path))

    def test_no_project_scope_needed(self):
        """杂项备查没有项目归属，管理员不看任何项目也能建"""
        response = self.client.post(
            '/api/misc-records/', self._misc_payload(title='资质证书'), format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn('project_id', response.data)

    def test_attachment_fields_are_read_only(self):
        """附件四件套只能由上传接口写，PATCH 改不了"""
        created = self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        )
        rid = created.data['id']
        upload = SimpleUploadedFile('真文件.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.client.post(
            f'/api/car-project-files/{rid}/upload-file/', {'file': upload},
            format='multipart',
        )

        response = self.client.patch(
            f'/api/car-project-files/{rid}/',
            {'file_name': 'hack.exe', 'file_size': 999999},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['file_name'], '真文件.pdf')
        self.assertEqual(response.data['file_size'], 8)

    def test_project_with_only_files_cannot_be_deleted(self):
        """删项目时要连文件表一起检查，否则只会甩出一句没头没脑的 400"""
        self.client.post('/api/car-project-files/', self._file_payload(), format='json')
        response = self.client.delete(f'/api/car-projects/{self.project.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertIn('文件', str(response.data))


class AttachmentSafetyTests(FileBaseTests):
    """附件的路径与落盘安全"""

    def _create(self):
        return self.client.post(
            '/api/car-project-files/', self._file_payload(), format='json',
        ).data

    def _upload(self, rid, name, content):
        f = SimpleUploadedFile(name, content, content_type='application/pdf')
        return self.client.post(
            f'/api/car-project-files/{rid}/upload-file/', {'file': f},
            format='multipart',
        )

    def test_download_rejects_path_traversal(self):
        """库里的 file_path 被改成 ../.. 也不能读到 MEDIA_ROOT 之外"""
        row = self._create()
        CarProjectFile.objects.filter(id=row['id']).update(
            file_path='../../../../etc/passwd',
        )
        response = self.client.get(f"/api/car-project-files/{row['id']}/download-file/")
        self.assertEqual(response.status_code, 404)

    def test_replace_removes_old_file(self):
        row = self._create()
        self._upload(row['id'], 'old.pdf', b'old')
        old_path = CarProjectFile.objects.get(id=row['id']).file_path
        old_abs = os.path.join(TEST_MEDIA_ROOT, old_path)
        self.assertTrue(os.path.exists(old_abs))

        self._upload(row['id'], 'new.pdf', b'new')
        new_path = CarProjectFile.objects.get(id=row['id']).file_path
        self.assertNotEqual(old_path, new_path)
        self.assertFalse(os.path.exists(old_abs))
        self.assertTrue(os.path.exists(os.path.join(TEST_MEDIA_ROOT, new_path)))

    def test_long_filename_truncated_instead_of_failing(self):
        row = self._create()
        response = self._upload(row['id'], 'x' * 300 + '.pdf', b'%PDF-1.4')
        self.assertEqual(response.status_code, 200, response.data)
        stored = CarProjectFile.objects.get(id=row['id']).file_name
        self.assertEqual(len(stored), 255)
        self.assertTrue(stored.endswith('.pdf'))


class ProjectFileScopeTests(APITestCase):
    """项目文件的数据范围：配 own 的用户只看得到自己负责的小区

    这条链路最容易漏 —— scoping 的模块映射表里少登记一条，
    列表就会变成空集、新建直接被判「不在数据范围内」。
    """

    def setUp(self):
        from core.models import Role, UserProfile

        self.owner = User.objects.create_user('scope_owner', password='Passw0rd!x')
        self.other = User.objects.create_user('scope_other', password='Passw0rd!x')
        for user in (self.owner, self.other):
            UserProfile.objects.get_or_create(user=user)

        self.mine = CarProject.objects.create(
            project_id='S1', project_name='我的小区', owner=self.owner,
        )
        self.theirs = CarProject.objects.create(
            project_id='S2', project_name='别人的小区', owner=self.other,
        )
        self.file_type = BusinessType.objects.get(scope='project_file')

        role = Role.objects.create(name='本人范围', code='scope_own', permissions={
            'car_project_files.view': 'own',
            'car_project_files.create': 'own',
        })
        profile, _ = UserProfile.objects.get_or_create(user=self.owner)
        profile.roles.add(role)

        CarProjectFile.objects.create(
            project=self.mine, file_type=self.file_type, title='我的产权证',
        )
        CarProjectFile.objects.create(
            project=self.theirs, file_type=self.file_type, title='别人的产权证',
        )

        self.client.force_authenticate(self.owner)

    def test_list_only_shows_own_projects(self):
        response = self.client.get('/api/car-project-files/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['title'], '我的产权证')

    def test_can_create_on_own_project(self):
        response = self.client.post('/api/car-project-files/', {
            'project_id': 'S1', 'file_type': self.file_type.id, 'title': '新文件',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)

    def test_cannot_create_on_others_project(self):
        response = self.client.post('/api/car-project-files/', {
            'project_id': 'S2', 'file_type': self.file_type.id, 'title': '越权文件',
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('数据范围', str(response.data))

    def test_cannot_read_others_record_by_id(self):
        others_file = CarProjectFile.objects.get(title='别人的产权证')
        response = self.client.get(f'/api/car-project-files/{others_file.id}/')
        self.assertEqual(response.status_code, 404)
