"""视图层 —— 按业务域拆分的 ViewSet

对外仍然从 ``core.views`` 导入，调用方（urls.py）无需关心内部文件划分。
"""
from .projects import (
    BaseProjectViewSet,
    CarProjectViewSet,
    BikeProjectViewSet,
)
from .contracts import (
    BaseContractViewSet,
    CarContractViewSet,
    BikeContractViewSet,
)
from .settlements import (
    BaseSettlementViewSet,
    CarSettlementViewSet,
    BikeSettlementViewSet,
)
from .investments import (
    BaseProjectInvestmentViewSet,
    CarProjectInvestmentViewSet,
    BikeProjectInvestmentViewSet,
)
from .files import (
    BaseProjectFileViewSet,
    CarProjectFileViewSet,
    BikeProjectFileViewSet,
)
from .misc import MiscRecordViewSet
from .partners import BusinessPartnerViewSet
from .logs import OperationLogViewSet
from .dashboard import DashboardViewSet

__all__ = [
    'BaseProjectViewSet',
    'CarProjectViewSet',
    'BikeProjectViewSet',
    'BaseContractViewSet',
    'CarContractViewSet',
    'BikeContractViewSet',
    'BaseSettlementViewSet',
    'CarSettlementViewSet',
    'BikeSettlementViewSet',
    'BaseProjectInvestmentViewSet',
    'CarProjectInvestmentViewSet',
    'BikeProjectInvestmentViewSet',
    'BaseProjectFileViewSet',
    'CarProjectFileViewSet',
    'BikeProjectFileViewSet',
    'MiscRecordViewSet',
    'BusinessPartnerViewSet',
    'OperationLogViewSet',
    'DashboardViewSet',
]
