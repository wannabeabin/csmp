"""运维相关接口测试：健康检查与 API 文档"""
from rest_framework.test import APITestCase


class HealthTests(APITestCase):
    def test_health_requires_no_auth(self):
        r = self.client.get('/api/health/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'ok')
        self.assertEqual(r.data['database'], 'ok')
        self.assertIn('version', r.data)

    def test_health_ignores_invalid_token(self):
        """探活不应因为客户端带了过期令牌而失败"""
        self.client.credentials(HTTP_AUTHORIZATION='Token invalid-token')
        r = self.client.get('/api/health/')
        self.assertEqual(r.status_code, 200)


class ApiDocsTests(APITestCase):
    def test_schema_is_served(self):
        r = self.client.get('/api/schema/')
        self.assertEqual(r.status_code, 200)
        body = r.content.decode('utf-8')
        self.assertIn('openapi', body)

    def test_swagger_and_redoc_pages(self):
        self.assertEqual(self.client.get('/api/docs/').status_code, 200)
        self.assertEqual(self.client.get('/api/redoc/').status_code, 200)

    def test_schema_contains_core_paths(self):
        r = self.client.get('/api/schema/?format=json')
        body = r.content.decode('utf-8')
        for path in ('/api/car-projects/', '/api/car-contracts/', '/api/auth/login/'):
            self.assertIn(path, body)
