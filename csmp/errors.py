"""统一错误体：AP-06 的三种形状，其余一律 {"error": 消息}。"""
from __future__ import annotations

import logging

from django.http import JsonResponse
from rest_framework.exceptions import APIException, MethodNotAllowed, Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class BusinessError(APIException):
    status_code = 400
    default_detail = "请求无法处理"
    default_code = "business_error"


def _messages(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            result.extend(_messages(item))
        return result
    if isinstance(value, dict):
        return [str(value)]
    return [str(value)]


def _field_errors(detail) -> dict[str, list[str]]:
    if isinstance(detail, dict):
        result: dict[str, list[str]] = {}
        for key, value in detail.items():
            result[str(key)] = _messages(value)
        return result
    return {"non_field_errors": _messages(detail)}


def csmp_exception_handler(exc, context):
    if isinstance(exc, ValidationError):
        response = exception_handler(exc, context)
        response.data = _field_errors(exc.detail)
        return response

    if isinstance(exc, Throttled):
        response = exception_handler(exc, context)
        response.data = {"error": "请求过于频繁，请稍后再试"}
        return response

    if isinstance(exc, MethodNotAllowed):
        # F-15：405 文案只在这一处生成；BP-06 的 DELETE 文案由视图直接返回。
        response = exception_handler(exc, context)
        request = context.get("request")
        method = getattr(request, "method", "")
        message = f"该资源不支持 {method} 方法" if method else "该资源不支持该请求方法"
        response.data = {"error": message}
        return response

    response = exception_handler(exc, context)
    if response is None:
        logger.exception("未处理异常")
        return Response({"error": "服务器内部错误"}, status=500)

    data = response.data
    if isinstance(data, dict):
        message = data.get("detail") or data.get("error")
        if message is None:
            message = _field_errors(data)
    else:
        message = data
    response.data = {"error": str(message)}
    return response


def not_found(request, exception=None):
    return JsonResponse({"error": "接口不存在"}, status=404)


def server_error(request):
    return JsonResponse({"error": "服务器内部错误"}, status=500)
