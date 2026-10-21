"""统一分页配置

DRF 的 PageNumberPagination 默认不识别 ``page_size`` 查询参数，
前端各列表页却一直在传它 —— 结果「每页 50 条」永远是 20 条。
"""
from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """列表分页：支持 page / page_size

    上限 200 与用户管理接口保持一致，避免一次拉全表把 worker 拖住。
    """

    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 200
