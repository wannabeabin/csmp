"""认证、权限与文件上传的安全行为测试"""
import json
import os
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from core.models import CarProject, CarContract, ProjectDocumentMain, UserProfile

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix='csmp-test-media-')


def tearDownModule():
    shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)


class TokenLifecycleTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('token_user', password='Passw0rd!x')
        self.token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')

    def test_valid_token_allowed(self):
        r = self.client.get('/api/car-projects/')
        self.assertEqual(r.status_code, 200)

    def test_expired_token_rejected(self):
        Token.objects.filter(pk=self.token.pk).update(
            created=timezone.now() - timedelta(days=31),
        )
        r = self.client.get('/api/car-projects/')
        self.assertEqual(r.status_code, 401)

    def test_password_change_invalidates_token(self):
        r = self.client.put(
            '/api/auth/userinfo/',
            {'old_password': 'Passw0rd!x', 'new_password': 'N3wPassw0rd!y'},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.user).exists())

        r = self.client.get('/api/car-projects/')
        self.assertEqual(r.status_code, 401)

    def test_admin_disable_user_invalidates_token(self):
        admin = User.objects.create_superuser('admin_user', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(admin)

        r = self.client.put(
            f'/api/users/{self.user.id}/', {'is_active': False}, format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.user).exists())


class PermissionTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user('limited_user', password='Passw0rd!x')
        profile = UserProfile.objects.create(user=self.user)
        for field in UserProfile._meta.concrete_fields:
            if field.name.startswith('can_'):
                setattr(profile, field.name, False)
        profile.can_view_car_contracts = True
        profile.save()
        self.client.force_authenticate(self.user)

    def test_view_only_user_can_read(self):
        r = self.client.get('/api/car-contracts/')
        self.assertEqual(r.status_code, 200)

    def test_view_only_user_cannot_write(self):
        r = self.client.post(
            '/api/car-contracts/', {'project_id': 'X', 'contract_code': 'Y'}, format='json',
        )
        self.assertEqual(r.status_code, 403)

    def test_no_permission_on_other_module(self):
        r = self.client.get('/api/car-settlements/')
        self.assertEqual(r.status_code, 403)

    def test_anonymous_rejected(self):
        self.client.force_authenticate(None)
        r = self.client.get('/api/car-contracts/')
        self.assertEqual(r.status_code, 401)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class UploadTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('upload_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        CarProject.objects.create(project_id='P300', project_name='上传小区')
        self.contract = CarContract.objects.create(
            project_id='P300', contract_code='HT-UP',
        )

    def test_reject_executable_extension(self):
        bad = SimpleUploadedFile('evil.html', b'<script>alert(1)</script>', content_type='text/html')
        r = self.client.post(
            f'/api/car-contracts/{self.contract.id}/upload-file/',
            {'file': bad}, format='multipart',
        )
        self.assertEqual(r.status_code, 400)

    def test_accept_pdf(self):
        good = SimpleUploadedFile('contract.pdf', b'%PDF-1.4', content_type='application/pdf')
        r = self.client.post(
            f'/api/car-contracts/{self.contract.id}/upload-file/',
            {'file': good}, format='multipart',
        )
        self.assertEqual(r.status_code, 200)

    def test_delete_contract_removes_file(self):
        good = SimpleUploadedFile('a.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.client.post(
            f'/api/car-contracts/{self.contract.id}/upload-file/',
            {'file': good}, format='multipart',
        )
        self.contract.refresh_from_db()
        abs_path = os.path.join(TEST_MEDIA_ROOT, self.contract.contract_file_path)
        self.assertTrue(os.path.exists(abs_path))

        r = self.client.delete(f'/api/car-contracts/{self.contract.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(os.path.exists(abs_path))

    def test_shared_file_survives_until_last_contract_deleted(self):
        """批量新增的多条合同共用一份文件，删单条不能把文件删掉"""
        CarProject.objects.create(project_id='P302', project_name='第二个小区')
        upload = SimpleUploadedFile('batch.pdf', b'%PDF-1.4', content_type='application/pdf')
        r = self.client.post(
            '/api/car-contracts/batch-create/',
            {
                'contract_code': 'HT-SHARE',
                'project_ids': json.dumps(['P300', 'P302']),
                'file': upload,
            },
            format='multipart',
        )
        self.assertEqual(r.status_code, 201)

        contracts = list(CarContract.objects.filter(contract_code='HT-SHARE'))
        self.assertEqual(len(contracts), 2)
        self.assertEqual(contracts[0].contract_file_path, contracts[1].contract_file_path)
        abs_path = os.path.join(TEST_MEDIA_ROOT, contracts[0].contract_file_path)
        self.assertTrue(os.path.exists(abs_path))

        self.client.delete(f'/api/car-contracts/{contracts[0].id}/')
        self.assertTrue(os.path.exists(abs_path))

        self.client.delete(f'/api/car-contracts/{contracts[1].id}/')
        self.assertFalse(os.path.exists(abs_path))

    def test_delete_document_removes_file(self):
        doc = ProjectDocumentMain.objects.create(document_name='资料')
        good = SimpleUploadedFile('b.pdf', b'%PDF-1.4', content_type='application/pdf')
        self.client.post(
            f'/api/project-documents/{doc.id}/upload-file/',
            {'file': good}, format='multipart',
        )
        doc.refresh_from_db()
        abs_path = os.path.join(TEST_MEDIA_ROOT, doc.file_path)
        self.assertTrue(os.path.exists(abs_path))

        r = self.client.delete(f'/api/project-documents/{doc.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(os.path.exists(abs_path))


class DocumentLinkTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('doc_admin', 'a@a.com', 'Passw0rd!x')
        self.client.force_authenticate(self.user)
        CarProject.objects.create(project_id='P400', project_name='汽车小区')
        CarProject.objects.create(project_id='P401', project_name='另一个汽车小区')

    def test_link_requires_existing_project(self):
        r = self.client.post(
            '/api/project-documents/',
            {
                'document_name': '合同扫描件',
                'project_links_input': [
                    {'business_line': 'car', 'project_id': 'P400'},
                    {'business_line': 'car', 'project_id': 'P404'},
                ],
            },
            format='json',
        )
        self.assertEqual(r.status_code, 400)

    def test_link_dedupes_and_backfills_name(self):
        r = self.client.post(
            '/api/project-documents/',
            {
                'document_name': '合同扫描件',
                'project_links_input': [
                    {'business_line': 'car', 'project_id': 'P400'},
                    {'business_line': 'car', 'project_id': 'P400'},
                ],
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(r.data['project_links']), 1)
        self.assertEqual(r.data['project_links'][0]['project_name'], '汽车小区')
        self.assertEqual(r.data['project_links'][0]['business_line'], 'car')

    def test_query_documents_by_project(self):
        created = self.client.post(
            '/api/project-documents/',
            {
                'document_name': '按项目查',
                'project_links_input': [{'business_line': 'car', 'project_id': 'P400'}],
            },
            format='json',
        )
        doc_id = created.data['id']

        r = self.client.get('/api/project-documents/by-project/?business_line=car&project_id=P400')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([d['id'] for d in r.data], [doc_id])

        r = self.client.get('/api/project-documents/by-project/')
        self.assertEqual(r.status_code, 400)

    def test_invalid_business_line_rejected(self):
        r = self.client.post(
            '/api/project-documents/',
            {
                'document_name': '合同扫描件',
                'project_links_input': [{'business_line': 'train', 'project_id': 'P400'}],
            },
            format='json',
        )
        self.assertEqual(r.status_code, 400)
