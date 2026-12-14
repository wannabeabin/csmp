"""到期预警接口（M11）：汽车 + 单车合并的进行中合同到期视图（WN-01 ~ WN-05）。

只读端点：不写审计日志，也不提供任何写方法（8.5、WN 段「只读」）。
分页在**数据库侧**完成：两条线各自 `values()` 出与 8.5 一一对应的列，用
`UNION ALL` 合并后直接 `ORDER BY` / `LIMIT`，不把全量合同读进内存再切片。
计数与 `list` 同一口径——合同-站点副本行，一份合同覆盖三个站点就是三行、
计三次（WN-01）；两条线物理隔离（GL-01），这里只是把两份结果纵向拼起来。
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import CharField, F, IntegerField, Value
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from csmp.models import BikeContract, CarContract
from csmp.pagination import StandardPagination

STATUS_ACTIVE = "进行中"
DEFAULT_WARNING_DAYS = 60
MAX_WARNING_DAYS = 3650

# AP-18：只认 days、page、page_size，其余查询参数一律 400。
LIST_PARAMS = {"days", "page", "page_size"}

# 车辆类型与排序权重：汽车在前、单车在后（WN-03）。
LINE_CONFIG = (
    (CarContract, "汽车", 0),
    (BikeContract, "单车", 1),
)

# 剩余天数升序 = end_date 升序（今天固定），负数自然排最前；
# 其后按车辆类型、合同编号、站点ID 升序，`id` 兜底保证翻页稳定（WN-03）。
ORDERING = ("end_date", "vehicle_rank", "contract_code", "project_code", "id")


def _parse_days(request) -> int:
    """N 默认 60，范围 0 ~ 3650；非整数、负数、超限一律 400 并指出参数名（WN-01）。"""
    raw = request.query_params.get("days")
    if raw is None:
        return DEFAULT_WARNING_DAYS
    text = raw.strip()
    if not text.isdigit():
        raise ValidationError({"days": [f"必须是 0 到 {MAX_WARNING_DAYS} 之间的整数"]})
    days = int(text)
    if days > MAX_WARNING_DAYS:
        raise ValidationError({"days": [f"必须在 0 到 {MAX_WARNING_DAYS} 之间"]})
    return days


def _line_rows(model, vehicle_type: str, rank: int, cutoff):
    """单条线的预警行：一行 = 一条合同-站点副本（WN-01、WN-02）。"""
    return model.objects.filter(
        status=STATUS_ACTIVE,
        end_date__isnull=False,
        end_date__lte=cutoff,
    ).values(
        "id",
        "end_date",
        "contract_code",
        "contract_name",
        "status",
        "party_b",
        vehicle_type=Value(vehicle_type, output_field=CharField()),
        vehicle_rank=Value(rank, output_field=IntegerField()),
        project_code=F("project__project_id"),
        project_name=F("project__project_name"),
        contract_type_name=F("contract_type__name"),
    )


def _item(row, today) -> dict:
    """8.5 声明的 list 元素；剩余天数可以为负（WN-05）。"""
    end_date = row["end_date"]
    return {
        "vehicle_type": row["vehicle_type"],
        "project_id": row["project_code"],
        "project_name": row["project_name"],
        "contract_code": row["contract_code"],
        "contract_name": row["contract_name"],
        "contract_type_name": row["contract_type_name"],
        "end_date": end_date.isoformat() if end_date else None,
        "remaining_days": (end_date - today).days,
        "status": row["status"],
        "party_b": row["party_b"],
    }


class ContractExpiryWarningView(APIView):
    def get(self, request):
        unknown = {
            key: ["未声明的查询参数"]
            for key in request.query_params
            if key not in LIST_PARAMS
        }
        if unknown:
            return Response(unknown, status=400)

        warning_days = _parse_days(request)
        # GL-07 / WN-05：今天一律取本地日期，截点也用同一个「今天」。
        today = timezone.localdate()
        cutoff = today + timedelta(days=warning_days)

        borders = [
            _line_rows(model, vehicle_type, rank, cutoff)
            for model, vehicle_type, rank in LINE_CONFIG
        ]
        car_count = borders[0].count()
        bike_count = borders[1].count()

        # UNION ALL：两线车辆类型与排序权重不同，不存在重复行，无需去重排序。
        combined = borders[0].union(borders[1], all=True).order_by(*ORDERING)

        paginator = StandardPagination()
        # F-22：总数已由两条线各自数出，合并后不再让分页器对 UNION 发第三次 COUNT。
        rows = list(
            paginator.paginate_queryset(combined, request, self, total=car_count + bike_count)
        )
        page = paginator.page

        return Response(
            {
                "warning_days": warning_days,
                "total_count": car_count + bike_count,
                "car_count": car_count,
                "bike_count": bike_count,
                "page": page.number,
                "page_size": page.paginator.per_page,
                "list": [_item(row, today) for row in rows],
            }
        )
