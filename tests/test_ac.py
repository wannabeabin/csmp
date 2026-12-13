"""账号与认证验收测试：每个函数对应一条 AC 需求编号。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_timezone

import jwt
from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from csmp.auth import INITIAL_PASSWORD, issue_token, password_fingerprint
from csmp.models import OperationLog, PasswordResetRequest, User, UserProfile


class AccountTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.admin = self.make_user("admin", "Admin#2026", superuser=True)

    def make_user(self, username: str, password: str = "Pass#2026", *, superuser: bool = False, active: bool = True):
        if superuser:
            user = User.objects.create_superuser(username, password)
        else:
            user = User.objects.create_user(username, password)
        if not active:
            user.is_active = False
            user.save(update_fields=["is_active"])
        UserProfile.objects.create(user=user, real_name=f"{username}-name")
        return user

    def login(self, username: str, password: str):
        return self.client.post(
            "/api/auth/login/", {"username": username, "password": password}, format="json"
        )

    def auth(self, user: User):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {issue_token(user)}")

    def token(self, user: User) -> str:
        return issue_token(user)

    def use_token(self, token: str):
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")


class AccountTests(AccountTestBase):
    def test_AC_01(self):
        """登录只接受字符串用户名与密码；空值给出明确提示。"""
        response = self.client.post(
            "/api/auth/login/", {"username": 123, "password": "x"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "用户名或密码格式不正确")

        response = self.client.post(
            "/api/auth/login/", {"username": "", "password": ""}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "请输入用户名和密码")

    def test_AC_02(self):
        """先校验密码：密码错 401；密码对但停用 403。"""
        user = self.make_user("blocked", "Pass#2026", active=False)
        self.assertEqual(self.login("blocked", "wrong").status_code, 401)
        response = self.login(user.username, "Pass#2026")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"], "账号已停用")

    def test_AC_03(self):
        """登录响应结构：must_change_password 与 user 同级，不出现 is_staff。"""
        self.make_user("normal", "Pass#2026")
        response = self.login("normal", "Pass#2026")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("token", body)
        self.assertFalse(body["must_change_password"])
        self.assertEqual(
            set(body["user"]), {"id", "username", "real_name", "email", "is_superuser"}
        )
        self.assertNotIn("is_staff", body["user"])

        # 8.5 / AP-07a / F-62：PUT 本人资料返回保存后的同一 user 结构，并写 update 审计。
        self.use_token(body["token"])
        updated = self.client.put(
            "/api/auth/userinfo/",
            {"real_name": "改名后", "email": "normal@example.com"},
            format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.content.decode())
        self.assertEqual(updated.json()["user"]["real_name"], "改名后")
        self.assertEqual(updated.json()["user"]["email"], "normal@example.com")
        self.assertEqual(
            set(updated.json()["user"]), {"id", "username", "real_name", "email", "is_superuser"}
        )
        user = User.objects.get(username="normal")
        log = OperationLog.objects.filter(
            table_name="auth_user", record_id=user.pk, action="update"
        ).last()
        self.assertIsNotNone(log)
        self.assertIn("real_name", log.changes)

    def test_AC_04(self):
        """令牌 6 小时过期，过期后 401。"""
        user = self.make_user("expired", "Pass#2026")
        now = datetime.now(dt_timezone.utc)
        raw = jwt.encode(
            {
                "sub": str(user.pk),
                "pwd": password_fingerprint(user),
                "mcp": False,
                "iat": int((now - timedelta(hours=7)).timestamp()),
                "exp": int((now - timedelta(hours=1)).timestamp()),
            },
            settings.SECRET_KEY,
            algorithm="HS256",
        )
        self.use_token(raw)
        response = self.client.get("/api/auth/userinfo/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"], "登录已过期，请重新登录")

    def test_AC_04a(self):
        """改密后密码指纹变化，旧令牌立即 401。"""
        user = self.make_user("finger", "Pass#2026")
        token = issue_token(user)
        self.use_token(token)
        response = self.client.put(
            "/api/auth/userinfo/",
            {
                "old_password": "Pass#2026",
                "new_password": "NewPass#2026",
                "confirm_password": "NewPass#2026",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.use_token(token)
        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 401)
        self.assertEqual(self.login("finger", "NewPass#2026").status_code, 200)

    def test_AC_05(self):
        """登出只由客户端丢弃令牌，服务端返回成功且令牌仍有效。"""
        user = self.make_user("logout", "Pass#2026")
        token = issue_token(user)
        self.use_token(token)
        response = self.client.post("/api/auth/logout/", {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.use_token(token)
        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 200)

    def test_AC_06(self):
        """自助改密校验与副作用：原密码错、两次不一致、新旧相同均 400。"""
        user = self.make_user("self", "Pass#2026")
        self.use_token(issue_token(user))
        cases = [
            {"old_password": "wrong", "new_password": "New#2026", "confirm_password": "New#2026"},
            {"old_password": "Pass#2026", "new_password": "New#2026", "confirm_password": "Other#2026"},
            {"old_password": "Pass#2026", "new_password": "Pass#2026", "confirm_password": "Pass#2026"},
        ]
        for payload in cases:
            response = self.client.put("/api/auth/userinfo/", payload, format="json")
            self.assertEqual(response.status_code, 400)

        PasswordResetRequest.objects.create(requester=user)
        response = self.client.put(
            "/api/auth/userinfo/",
            {"old_password": "Pass#2026", "new_password": "New#2026", "confirm_password": "New#2026"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            PasswordResetRequest.objects.filter(
                requester=user, status=PasswordResetRequest.STATUS_PENDING
            ).exists()
        )

    def test_AC_07(self):
        """超管建用户：用户名唯一、不得设置 is_superuser、档案同事务创建。"""
        self.use_token(issue_token(self.admin))
        payload = {
            "username": "created",
            "password": "Pass#2026",
            "real_name": "创建用户",
            "email": "created@example.com",
        }
        response = self.client.post("/api/users/", payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(UserProfile.objects.filter(user__username="created").exists())

        duplicate = self.client.post("/api/users/", payload, format="json")
        self.assertEqual(duplicate.status_code, 400)

        forbidden = self.client.post(
            "/api/users/",
            {"username": "super2", "password": "Pass#2026", "is_superuser": True},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 400)

        reset_user = self.client.post(
            "/api/users/", {"username": "firstlogin", "password": INITIAL_PASSWORD}, format="json"
        )
        self.assertEqual(reset_user.status_code, 201)
        self.assertTrue(self.login("firstlogin", INITIAL_PASSWORD).json()["must_change_password"])

    def test_AC_08(self):
        """超管改用户：username/is_superuser 不可写，不能停用自己，同值改密 400。"""
        self.use_token(issue_token(self.admin))
        target = self.make_user("target", "Pass#2026")
        base = {
            "real_name": "目标",
            "email": "target@example.com",
            "phone": "13800000000",
            "department": "运营",
            "is_active": True,
        }
        response = self.client.put(f"/api/users/{target.pk}/", {**base, "username": "hack"}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.put(f"/api/users/{target.pk}/", {**base, "is_superuser": True}, format="json")
        self.assertEqual(response.status_code, 400)
        response = self.client.put(
            f"/api/users/{self.admin.pk}/", {**base, "is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.put(
            f"/api/users/{target.pk}/", {**base, "password": "Pass#2026"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

        token = issue_token(target)
        response = self.client.put(
            f"/api/users/{target.pk}/", {**base, "password": INITIAL_PASSWORD}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        # 5.10 / F-60：列表与详情合并返回，phone / department 两处都要有。
        detail = self.client.get(f"/api/users/{target.pk}/").json()
        self.assertEqual(detail["phone"], "13800000000")
        self.assertEqual(detail["department"], "运营")
        listed = self.client.get("/api/users/?search=target").json()["results"][0]
        self.assertEqual(listed["phone"], "13800000000")
        self.assertEqual(listed["department"], "运营")
        self.use_token(token)
        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 401)
        login_response = self.login("target", INITIAL_PASSWORD)
        self.assertTrue(login_response.json()["must_change_password"])

        # 停用立即生效：下一次请求 403
        token2 = issue_token(User.objects.get(username="target"))
        self.use_token(issue_token(self.admin))
        disabled = self.client.put(
            f"/api/users/{target.pk}/", {**base, "is_active": False}, format="json"
        )
        self.assertEqual(disabled.status_code, 200)
        self.use_token(token2)
        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 403)

    def test_AC_09(self):
        """不提供删除用户；停用与启用都写 update 日志。"""
        self.use_token(issue_token(self.admin))
        target = self.make_user("nodel", "Pass#2026")
        self.assertEqual(self.client.delete(f"/api/users/{target.pk}/").status_code, 405)

        base = {
            "real_name": "nodel",
            "email": "nodel@example.com",
            "phone": "13800000001",
            "department": "运营",
        }
        self.client.put(f"/api/users/{target.pk}/", {**base, "is_active": False}, format="json")
        self.client.put(f"/api/users/{target.pk}/", {**base, "is_active": True}, format="json")
        logs = OperationLog.objects.filter(table_name="auth_user", record_id=target.pk, action="update")
        self.assertEqual(logs.count(), 2)
        self.assertIn("is_active", logs.last().changes)

    def test_AC_10(self):
        """普通用户不能进用户管理；用户下拉例外；待改密账号仍被拦截。"""
        normal = self.make_user("normal10", "Pass#2026")
        self.use_token(issue_token(normal))
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        self.assertEqual(self.client.get("/api/users/options/").status_code, 200)

        pending = self.make_user("pending10", INITIAL_PASSWORD)
        self.use_token(issue_token(pending))
        response = self.client.get("/api/users/options/")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"], "请先修改初始密码")

        # 8.4 / AP-18 / F-61：列表只认声明过的参数，排序只开放登记字段。
        self.use_token(issue_token(self.admin))
        for query, field in (
            ("?foo=1", "foo"),
            ("?ordering=email", "ordering"),
            ("?ordering=", "ordering"),
        ):
            response = self.client.get(f"/api/users/{query}")
            self.assertEqual(response.status_code, 400, query)
            self.assertIn(field, response.json(), query)
        for query in ("?ordering=username", "?ordering=-username", "?is_active=true"):
            self.assertEqual(self.client.get(f"/api/users/{query}").status_code, 200, query)

        PasswordResetRequest.objects.create(requester=normal)
        for query, field in (
            ("?foo=1", "foo"),
            ("?ordering=username", "ordering"),
        ):
            response = self.client.get(f"/api/password-reset/list/{query}")
            self.assertEqual(response.status_code, 400, query)
            self.assertIn(field, response.json(), query)
        self.assertEqual(
            self.client.get("/api/password-reset/list/?ordering=created_at").status_code, 200
        )

    def test_AC_11(self):
        """重置申请：不存在静默成功、超管 400、停用 400、正常创建。"""
        self.client.credentials()
        self.assertEqual(
            self.client.post("/api/password-reset/request/", {"username": "ghost"}, format="json").status_code,
            200,
        )
        self.assertEqual(PasswordResetRequest.objects.count(), 0)

        self.assertEqual(
            self.client.post(
                "/api/password-reset/request/", {"username": self.admin.username}, format="json"
            ).status_code,
            400,
        )
        blocked = self.make_user("blocked11", "Pass#2026", active=False)
        response = self.client.post(
            "/api/password-reset/request/", {"username": blocked.username}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "账号已停用，无法提交密码重置申请")

        normal = self.make_user("normal11", "Pass#2026")
        response = self.client.post(
            "/api/password-reset/request/", {"username": normal.username, "reason": "忘记"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "申请已提交"})
        self.assertEqual(PasswordResetRequest.objects.filter(requester=normal).count(), 1)

    def test_AC_12(self):
        """三轮及以上待处理申请时静默丢弃，响应与成功一致。"""
        self.client.credentials()
        user = self.make_user("limit12", "Pass#2026")
        for _ in range(3):
            PasswordResetRequest.objects.create(requester=user)
        response = self.client.post(
            "/api/password-reset/request/", {"username": user.username}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "申请已提交"})
        self.assertEqual(PasswordResetRequest.objects.filter(requester=user).count(), 3)

    def test_AC_13(self):
        """审批通过：重置为 123456、取消其余申请、旧令牌失效。"""
        requester = self.make_user("approve13", "Pass#2026")
        token = issue_token(requester)
        item = PasswordResetRequest.objects.create(requester=requester)
        other = PasswordResetRequest.objects.create(requester=requester)
        self.use_token(issue_token(self.admin))
        response = self.client.post(
            f"/api/password-reset/{item.pk}/handle/", {"action": "approve"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        requester.refresh_from_db()
        self.assertTrue(requester.check_password(INITIAL_PASSWORD))
        item.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(item.status, PasswordResetRequest.STATUS_APPROVED)
        self.assertEqual(other.status, PasswordResetRequest.STATUS_CANCELLED)
        self.use_token(token)
        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 401)

        self.use_token(issue_token(self.admin))
        again = self.client.post(
            f"/api/password-reset/{item.pk}/handle/", {"action": "approve"}, format="json"
        )
        self.assertEqual(again.status_code, 400)

        disabled = self.make_user("disabled13", "Pass#2026", active=False)
        item2 = PasswordResetRequest.objects.create(requester=disabled)
        response = self.client.post(
            f"/api/password-reset/{item2.pk}/handle/", {"action": "approve"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

        already = self.make_user("already13", INITIAL_PASSWORD)
        item3 = PasswordResetRequest.objects.create(requester=already)
        response = self.client.post(
            f"/api/password-reset/{item3.pk}/handle/", {"action": "approve"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_AC_14(self):
        """审批拒绝：状态 rejected，密码不变。"""
        requester = self.make_user("reject14", "Pass#2026")
        item = PasswordResetRequest.objects.create(requester=requester)
        self.use_token(issue_token(self.admin))
        response = self.client.post(
            f"/api/password-reset/{item.pk}/handle/",
            {"action": "reject", "handle_remark": "资料不足"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        requester.refresh_from_db()
        self.assertEqual(item.status, PasswordResetRequest.STATUS_REJECTED)
        self.assertEqual(item.handle_remark, "资料不足")
        self.assertTrue(requester.check_password("Pass#2026"))

    def test_AC_15(self):
        """待改密只由「当前密码是否等于 123456」判定，不落库。"""
        user = self.make_user("initial15", INITIAL_PASSWORD)
        self.assertTrue(self.login("initial15", INITIAL_PASSWORD).json()["must_change_password"])
        user.set_password("Changed#2026")
        user.save(update_fields=["password"])
        self.assertFalse(self.login("initial15", "Changed#2026").json()["must_change_password"])

    def test_AC_15a(self):
        """待改密账号可登录、只能改密，其余端点 403。"""
        user = self.make_user("pending15a", INITIAL_PASSWORD)
        response = self.login("pending15a", INITIAL_PASSWORD)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["must_change_password"])
        token = response.json()["token"]
        self.use_token(token)

        self.assertEqual(self.client.get("/api/auth/userinfo/").status_code, 200)
        self.assertEqual(self.client.get("/api/health/").status_code, 200)
        blocked = self.client.get("/api/users/options/")
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()["error"], "请先修改初始密码")

        profile_blocked = self.client.put(
            "/api/auth/userinfo/", {"real_name": "x", "email": "x@example.com"}, format="json"
        )
        self.assertEqual(profile_blocked.status_code, 403)

        changed = self.client.put(
            "/api/auth/userinfo/",
            {"old_password": INITIAL_PASSWORD, "new_password": "Fresh#2026", "confirm_password": "Fresh#2026"},
            format="json",
        )
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self.login("pending15a", "Fresh#2026").status_code, 200)

    def test_AC_15b(self):
        """超管没有自助重置 HTTP 入口。"""
        for path in ("/api/auth/reset-admin/", "/api/users/reset-admin/"):
            self.assertEqual(self.client.post(path, {}, format="json").status_code, 404)

    def test_AC_16(self):
        """三个限流桶独立：登录 10/分钟、重置 5/分钟。"""
        for _ in range(10):
            self.assertEqual(self.login("nobody", "wrong").status_code, 401)
        blocked = self.login("nobody", "wrong")
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()["error"], "请求过于频繁，请稍后再试")

        cache.clear()
        for _ in range(5):
            self.assertEqual(
                self.client.post(
                    "/api/password-reset/request/", {"username": "ghost"}, format="json"
                ).status_code,
                200,
            )
        self.assertEqual(
            self.client.post(
                "/api/password-reset/request/", {"username": "ghost"}, format="json"
            ).status_code,
            429,
        )

    def test_AC_17(self):
        """在线状态：15 分钟窗口、停用恒 false、心跳一分钟最多写一次。"""
        user = self.make_user("online17", "Pass#2026")
        self.assertEqual(self.login("online17", "Pass#2026").status_code, 200)
        user.refresh_from_db()
        first = user.last_active_at
        self.assertIsNotNone(first)

        self.use_token(issue_token(user))
        self.client.get("/api/auth/userinfo/")
        user.refresh_from_db()
        self.assertEqual(user.last_active_at, first)

        old = timezone.now() - timedelta(minutes=16)
        User.objects.filter(pk=user.pk).update(last_active_at=old)
        self.use_token(issue_token(self.admin))
        rows = self.client.get("/api/users/?search=online17").json()["results"]
        self.assertFalse(rows[0]["is_online"])

        user.is_active = False
        user.save(update_fields=["is_active"])
        rows = self.client.get("/api/users/?search=online17").json()["results"]
        self.assertFalse(rows[0]["is_online"])


class FoundationTests(AccountTestBase):
    def test_GL_20(self):
        """匿名访问已注册端点 401，未注册路径 404。"""
        self.client.credentials()
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())

        response = self.client.get("/api/not-exists/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"error": "接口不存在"})

    def test_pagination_invalid_page(self):
        """分页参数非法返回 400，不是 404。"""
        self.use_token(issue_token(self.admin))
        for query in ("?page=0", "?page=abc", "?page_size=201"):
            response = self.client.get(f"/api/users/{query}")
            self.assertEqual(response.status_code, 400)
