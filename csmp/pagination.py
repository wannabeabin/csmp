"""分页：默认 20、上限 200；非法页码 400；next/previous 返回相对路径（Q-06）。"""
from __future__ import annotations

from django.core.paginator import InvalidPage
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200

    def paginate_queryset(self, queryset, request, view=None):
        page_raw = request.query_params.get(self.page_query_param)
        if page_raw is not None:
            try:
                page_number = int(page_raw)
            except (TypeError, ValueError):
                raise ValidationError({"page": ["必须是正整数"]})
            if page_number <= 0:
                raise ValidationError({"page": ["必须是正整数"]})

        size_raw = request.query_params.get(self.page_size_query_param)
        if size_raw is not None:
            try:
                page_size = int(size_raw)
            except (TypeError, ValueError):
                raise ValidationError({"page_size": ["必须是正整数"]})
            if page_size <= 0 or page_size > self.max_page_size:
                raise ValidationError({"page_size": ["必须在 1 到 200 之间"]})

        page_size = self.get_page_size(request)
        if not page_size:
            return None

        paginator = self.django_paginator_class(queryset, page_size)
        number = self.get_page_number(request, paginator)
        try:
            self.page = paginator.page(number)
        except InvalidPage:
            raise ValidationError({"page": ["页码超出范围"]})
        self.request = request
        return list(self.page)

    def _relative_link(self, number: int) -> str:
        params = self.request.query_params.copy()
        params[self.page_query_param] = number
        return "?" + params.urlencode()

    def get_next_link(self):
        if not self.page.has_next():
            return None
        return self._relative_link(self.page.next_page_number())

    def get_previous_link(self):
        if not self.page.has_previous():
            return None
        return self._relative_link(self.page.previous_page_number())
