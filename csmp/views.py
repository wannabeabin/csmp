"""账号与认证端点（M13）。业务资源端点留到阶段四。"""
from __future__ import annotations

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.audit import diff_changes, write_log
from csmp.auth import INITIAL_PASSWORD, issue_token
from csmp.models import PasswordResetRequest, User, UserProfile
from csmp.pagination import StandardPagination
from csmp.permissions import IsSuperUser
from csmp.serializers import (
    is_online,
    login_user_payload,
    real_name_of,
    reset_request_payload,
    user_payload,
)
from csmp.throttles import LoginThrottle, PasswordResetThrottle

TRUE_VALUES = {"true", "1", "yes", "是"}
FALSE_VALUES = {"false", "0", "no", "否"}

# 8.4 / AP-18：用户列表只认这些参数；ordering 只开放 username。
USER_LIST_PARAMS = frozenset({"is_active", "search", "ordering", "page", "page_size"})
USER_ORDERING_FIELDS = frozenset({"username"})
# 8.4 / AP-18：密码重置申请列表只认这些参数；ordering 只开放 created_at。
RESET_LIST_PARAMS = frozenset({"status", "search", "ordering", "page", "page_size"})
RESET_ORDERING_FIELDS = frozenset({"created_at"})


def _list_ordering(raw: str | None, allowed: frozenset[str]) -> tuple[str, ...] | None:
    """8.4：只接受登记过的单字段与 `-` 前缀；未传返回 None，非法也返回 None。"""
    if raw is None:
        return None
    descending = raw.startswith("-")
    field = raw[1:] if descending else raw
    if not field or field not in allowed or "-" in field:
        return None
    return (f"-{field}" if descending else field,)


def _error(message: str, status: int = 400) -> Response:
    return Response({"error": message}, status=status)


def _success(message: str) -> Response:
    return Response({"message": message})


def _data_dict(request) -> dict:
    data = request.data
    return data if isinstance(data, dict) else {}


def _unknown_fields(data: dict, allowed: set[str]) -> dict:
    return {key: ["未知字段"] for key in data if key not in allowed}


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in TRUE_VALUES:
            return True
        if lowered in FALSE_VALUES:
            return False
    return None


def _valid_email(value: str) -> bool:
    try:
        validate_email(value)
        return True
    except DjangoValidationError:
        return False


def _str_len_ok(value, max_length: int) -> bool:
    return isinstance(value, str) and len(value) <= max_length


def _snapshot_user(user: User) -> dict:
    profile = getattr(user, "profile", None)
    return {
        "username": user.username,
        "email": user.email,
        "is_active": user.is_active,
        "real_name": profile.real_name if profile else None,
        "phone": profile.phone if profile else None,
        "department": profile.department if profile else None,
    }


def _cancel_pending(user: User, actor: User, request, exclude_id: int | None = None) -> None:
    queryset = PasswordResetRequest.objects.filter(requester=user, status=PasswordResetRequest.STATUS_PENDING)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    for item in queryset:
        item.status = PasswordResetRequest.STATUS_CANCELLED
        item.save(update_fields=["status", "updated_at"])
        write_log(
            action="update",
            table_name="password_reset_requests",
            record_id=item.pk,
            record_desc=f"密码重置申请 {item.pk}",
            changes={"status": {"old": PasswordResetRequest.STATUS_PENDING, "new": item.status}},
            user=actor,
            request=request,
        )


def _change_password(user: User, data: dict, request) -> Response | None:
    old = data.get("old_password")
    new = data.get("new_password")
    confirm = data.get("confirm_password")
    if not all(isinstance(value, str) for value in (old, new, confirm)):
        return _error("密码字段格式不正确")
    if not old or not new or not confirm:
        return _error("请填写完整密码")
    if new != confirm:
        return _error("两次输入的新密码不一致")
    if not user.check_password(old):
        return _error("原密码错误")
    if new == old:
        return _error("新密码不能与原密码相同")
    user.set_password(new)
    user.save(update_fields=["password"])
    _cancel_pending(user, user, request)
    write_log(
        action="update",
        table_name="auth_user",
        record_id=user.pk,
        record_desc=user.username,
        changes={"password": {"old": "***", "new": "***"}},
        user=user,
        request=request,
    )
    return None


class HealthView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes: list = []

    def get(self, request):
        return Response({"status": "ok"})


class LoginView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        data = _data_dict(request)
        username = data.get("username")
        password = data.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            return _error("用户名或密码格式不正确")
        if not username or not password:
            return _error("请输入用户名和密码")

        user = User.objects.filter(username=username).first()
        if user is None or not user.check_password(password):
            return _error("用户名或密码错误", 401)
        if not user.is_active:
            return _error("账号已停用", 403)

        now = timezone.now()
        User.objects.filter(pk=user.pk).update(last_active_at=now)
        user.last_active_at = now
        return Response(
            {
                "token": issue_token(user),
                "must_change_password": user.check_password(INITIAL_PASSWORD),
                "user": login_user_payload(user),
            }
        )


class LogoutView(APIView):
    allow_pending_password_change = True

    def post(self, request):
        return _success("已退出登录")


class UserInfoView(APIView):
    allow_pending_password_change = True

    def get(self, request):
        payload = request.auth or {}
        return Response(
            {
                "user": login_user_payload(request.user),
                "must_change_password": bool(payload.get("mcp")),
            }
        )

    def put(self, request):
        data = _data_dict(request)
        allowed = {"real_name", "email", "old_password", "new_password", "confirm_password"}
        unknown = _unknown_fields(data, allowed)
        if unknown:
            return Response(unknown, status=400)

        pending = bool((request.auth or {}).get("mcp"))
        trio_present = any(key in data for key in ("old_password", "new_password", "confirm_password"))

        if pending:
            if "real_name" in data or "email" in data or not trio_present:
                return _error("请先修改初始密码", 403)
            failure = _change_password(request.user, data, request)
            if failure is not None:
                return failure
            return _success("密码修改成功，请重新登录")

        if trio_present:
            failure = _change_password(request.user, data, request)
            if failure is not None:
                return failure

        wants_profile = "real_name" in data or "email" in data
        if wants_profile:
            missing = [field for field in ("real_name", "email") if field not in data]
            if missing:
                return Response({field: ["该字段必填"] for field in missing}, status=400)
            email = data.get("email")
            if not isinstance(email, str):
                return Response({"email": ["邮箱格式不正确"]}, status=400)
            if email and not _valid_email(email):
                return Response({"email": ["邮箱格式不正确"]}, status=400)

            profile, _ = UserProfile.objects.get_or_create(user=request.user)
            old = _snapshot_user(request.user)
            request.user.email = email
            request.user.save(update_fields=["email"])
            profile.real_name = data.get("real_name") or None
            profile.save(update_fields=["real_name"])
            # F-62：档案保存后刷新缓存关系，返回与审计都取保存后的值（AP-07a）。
            request.user.refresh_from_db()
            new = _snapshot_user(request.user)
            changes = diff_changes(old, new)
            if changes:
                write_log(
                    action="update",
                    table_name="auth_user",
                    record_id=request.user.pk,
                    record_desc=request.user.username,
                    changes=changes,
                    user=request.user,
                    request=request,
                )

        if not trio_present and not wants_profile:
            return _error("没有需要更新的字段")

        return Response(
            {
                "user": login_user_payload(request.user),
                "must_change_password": False,
            }
        )


class UsersView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in USER_LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = User.objects.select_related("profile").all()
        is_active = request.query_params.get("is_active")
        if is_active is not None:
            parsed = _parse_bool(is_active)
            if parsed is None:
                return Response({"is_active": ["只能是 true/false"]}, status=400)
            queryset = queryset.filter(is_active=parsed)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search)
                | Q(profile__real_name__icontains=search)
                | Q(profile__phone__icontains=search)
            )

        raw_ordering = request.query_params.get("ordering")
        orderings = _list_ordering(raw_ordering, USER_ORDERING_FIELDS)
        if raw_ordering is not None and orderings is None:
            return Response({"ordering": ["非法排序字段"]}, status=400)
        queryset = queryset.order_by(*(orderings or ("username",)), "id")
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        # 5.10：列表与详情合并返回，phone / department 一并给出。
        return paginator.get_paginated_response([user_payload(item, detailed=True) for item in page])

    def post(self, request):
        data = _data_dict(request)
        allowed = {"username", "password", "real_name", "email", "phone", "department", "is_active"}
        unknown = _unknown_fields(data, allowed)
        if unknown:
            return Response(unknown, status=400)

        username = data.get("username")
        password = data.get("password")
        errors: dict[str, list[str]] = {}
        if not isinstance(username, str) or not username.strip():
            errors["username"] = ["该字段必填"]
        elif User.objects.filter(username=username.strip()).exists():
            errors["username"] = ["用户名已存在"]
        if not isinstance(password, str) or not password:
            errors["password"] = ["该字段必填"]

        email = data.get("email") or ""
        if not isinstance(email, str):
            errors["email"] = ["邮箱格式不正确"]
        elif email and not _valid_email(email):
            errors["email"] = ["邮箱格式不正确"]

        real_name = data.get("real_name")
        phone = data.get("phone")
        department = data.get("department")
        if real_name is not None and not _str_len_ok(real_name, 50):
            errors["real_name"] = ["最长 50 字"]
        if phone is not None and not _str_len_ok(phone, 20):
            errors["phone"] = ["最长 20 字"]
        if department is not None and not _str_len_ok(department, 50):
            errors["department"] = ["最长 50 字"]

        is_active = True
        if "is_active" in data:
            parsed = _parse_bool(data.get("is_active"))
            if parsed is None:
                errors["is_active"] = ["只能是 true/false"]
            else:
                is_active = parsed

        if errors:
            return Response(errors, status=400)

        with transaction.atomic():
            user = User.objects.create_user(username=username.strip(), password=password, email=email, is_active=is_active)
            UserProfile.objects.create(
                user=user,
                real_name=real_name or None,
                phone=phone or None,
                department=department or None,
            )
            write_log(
                action="create",
                table_name="auth_user",
                record_id=user.pk,
                record_desc=user.username,
                changes={
                    "username": {"old": None, "new": user.username},
                    "email": {"old": None, "new": email},
                    "is_active": {"old": None, "new": is_active},
                    "real_name": {"old": None, "new": real_name},
                    "phone": {"old": None, "new": phone},
                    "department": {"old": None, "new": department},
                    "password": {"old": None, "new": "***"},
                },
                user=request.user,
                request=request,
            )
        return Response(user_payload(user, detailed=True), status=201)


class UserDetailView(APIView):
    permission_classes = [IsSuperUser]

    def get_object(self, pk: int) -> User:
        user = User.objects.select_related("profile").filter(pk=pk).first()
        if user is None:
            raise NotFound("用户不存在")
        return user

    def get(self, request, pk: int):
        return Response(user_payload(self.get_object(pk), detailed=True))

    def put(self, request, pk: int):
        user = self.get_object(pk)
        data = _data_dict(request)
        allowed = {"real_name", "email", "phone", "department", "is_active", "password"}
        unknown = _unknown_fields(data, allowed)
        if unknown:
            return Response(unknown, status=400)

        errors: dict[str, list[str]] = {}
        for field in ("real_name", "email", "phone", "department", "is_active"):
            if field not in data:
                errors[field] = ["该字段必填"]

        email = data.get("email")
        if isinstance(email, str):
            if email and not _valid_email(email):
                errors["email"] = ["邮箱格式不正确"]
        elif "email" in data:
            errors["email"] = ["邮箱格式不正确"]

        is_active = _parse_bool(data.get("is_active")) if "is_active" in data else None
        if "is_active" in data and is_active is None:
            errors["is_active"] = ["只能是 true/false"]
        if is_active is False and user.pk == request.user.pk:
            errors["is_active"] = ["不能停用自己"]

        password = data.get("password")
        if "password" in data:
            if not isinstance(password, str) or not password:
                errors["password"] = ["该字段必填"]
            elif user.check_password(password):
                errors["password"] = ["新密码不能与原密码相同"]

        if errors:
            return Response(errors, status=400)

        old = _snapshot_user(user)
        with transaction.atomic():
            user.email = email
            user.is_active = bool(is_active)
            if "password" in data:
                user.set_password(password)
                user.save(update_fields=["email", "is_active", "password"])
                _cancel_pending(user, request.user, request)
            else:
                user.save(update_fields=["email", "is_active"])

            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.real_name = data.get("real_name") or None
            profile.phone = data.get("phone") or None
            profile.department = data.get("department") or None
            profile.save(update_fields=["real_name", "phone", "department"])
            # F-33：user 若由 select_related("profile") 取回，缓存的是旧档案；
            # 刷新后再取快照，保证「只改 real_name」也能写出一条 update 日志（LG-04）。
            user.refresh_from_db()
            new = _snapshot_user(user)
            changes = diff_changes(old, new)
            if "password" in data:
                changes["password"] = {"old": "***", "new": "***"}
            if changes:
                write_log(
                    action="update",
                    table_name="auth_user",
                    record_id=user.pk,
                    record_desc=user.username,
                    changes=changes,
                    user=request.user,
                    request=request,
                )
        return Response(user_payload(user, detailed=True))


class UsersOptionsView(APIView):
    def get(self, request):
        search = request.query_params.get("search") or ""
        queryset = User.objects.select_related("profile").filter(is_active=True)
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search) | Q(profile__real_name__icontains=search)
            )
        limit = 500 if search else 200
        rows = list(queryset.order_by("username", "id")[: limit + 1])
        truncated = len(rows) > limit
        rows = rows[:limit]
        return Response(
            {
                "items": [
                    {"id": user.pk, "username": user.username, "name": real_name_of(user)}
                    for user in rows
                ],
                "truncated": truncated,
            }
        )


class PasswordResetRequestView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetThrottle]

    def post(self, request):
        data = _data_dict(request)
        unknown = _unknown_fields(data, {"username", "reason"})
        if unknown:
            return Response(unknown, status=400)

        username = data.get("username")
        if not isinstance(username, str) or not username.strip():
            return Response({"username": ["请输入用户名"]}, status=400)

        reason = data.get("reason")
        if reason is not None and (not isinstance(reason, str) or len(reason) > 500):
            return Response({"reason": ["最长 500 字"]}, status=400)

        user = User.objects.filter(username=username.strip()).first()
        if user is None:
            return _success("申请已提交")
        if user.is_superuser:
            return _error("超级管理员请使用部署脚本重置密码")
        if not user.is_active:
            return _error("账号已停用，无法提交密码重置申请")
        if PasswordResetRequest.objects.filter(
            requester=user, status=PasswordResetRequest.STATUS_PENDING
        ).count() >= 3:
            return _success("申请已提交")

        PasswordResetRequest.objects.create(requester=user, reason=reason or None)
        return _success("申请已提交")


class PasswordResetListView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request):
        unknown = {key: ["未声明的查询参数"] for key in request.query_params if key not in RESET_LIST_PARAMS}
        if unknown:
            return Response(unknown, status=400)

        queryset = PasswordResetRequest.objects.select_related("requester", "requester__profile", "handled_by").all()
        status_value = request.query_params.get("status")
        if status_value is not None:
            valid = {choice[0] for choice in PasswordResetRequest.STATUS_CHOICES}
            if status_value not in valid:
                return Response({"status": ["非法状态"]}, status=400)
            queryset = queryset.filter(status=status_value)

        search = request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(requester__username__icontains=search) | Q(reason__icontains=search)
            )

        raw_ordering = request.query_params.get("ordering")
        orderings = _list_ordering(raw_ordering, RESET_ORDERING_FIELDS)
        if raw_ordering is not None and orderings is None:
            return Response({"ordering": ["非法排序字段"]}, status=400)
        if orderings == ("created_at",):
            queryset = queryset.order_by("created_at", "id")
        else:
            queryset = queryset.order_by("-created_at", "-id")
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, self)
        return paginator.get_paginated_response([reset_request_payload(item) for item in page])


class PasswordResetDetailView(APIView):
    permission_classes = [IsSuperUser]

    def get(self, request, pk: int):
        item = (
            PasswordResetRequest.objects.select_related("requester", "requester__profile", "handled_by")
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("申请不存在")
        return Response(reset_request_payload(item, detailed=True))


class PasswordResetHandleView(APIView):
    permission_classes = [IsSuperUser]

    def post(self, request, pk: int):
        item = (
            PasswordResetRequest.objects.select_related("requester")
            .filter(pk=pk)
            .first()
        )
        if item is None:
            raise NotFound("申请不存在")

        data = _data_dict(request)
        unknown = _unknown_fields(data, {"action", "handle_remark"})
        if unknown:
            return Response(unknown, status=400)

        action = data.get("action")
        if action not in ("approve", "reject"):
            return Response({"action": ["只能是 approve 或 reject"]}, status=400)

        remark = data.get("handle_remark")
        if remark is not None and (not isinstance(remark, str) or len(remark) > 200):
            return Response({"handle_remark": ["最长 200 字"]}, status=400)

        if item.status != PasswordResetRequest.STATUS_PENDING:
            return _error("该申请已处理")

        requester = item.requester
        if action == "approve":
            if not requester.is_active:
                return _error("该账号已停用，请先在用户管理中启用")
            if requester.check_password(INITIAL_PASSWORD):
                return _error("该账号当前密码已是初始密码，无需重置；请改为拒绝该申请")

        with transaction.atomic():
            if action == "approve":
                requester.set_password(INITIAL_PASSWORD)
                requester.save(update_fields=["password"])
                _cancel_pending(requester, request.user, request, exclude_id=item.pk)
                write_log(
                    action="update",
                    table_name="auth_user",
                    record_id=requester.pk,
                    record_desc=requester.username,
                    changes={"password": {"old": "***", "new": "***"}},
                    user=request.user,
                    request=request,
                )
                item.status = PasswordResetRequest.STATUS_APPROVED
            else:
                item.status = PasswordResetRequest.STATUS_REJECTED

            item.handled_by = request.user
            item.handled_at = timezone.now()
            item.handle_remark = remark or None
            item.save(update_fields=["status", "handled_by", "handled_at", "handle_remark", "updated_at"])
            write_log(
                action="update",
                table_name="password_reset_requests",
                record_id=item.pk,
                record_desc=f"密码重置申请 {item.pk}",
                changes={"status": {"old": PasswordResetRequest.STATUS_PENDING, "new": item.status}},
                user=request.user,
                request=request,
            )
        return _success("处理成功")
