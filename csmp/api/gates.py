"""撤场闸门：一条规则，四模块共用（CS-01 ~ CS-04）。

合同、结算、投入、项目文件一律调用本模块，不得内联第二套判定（F-01、GL-22）。
判定口径与文案见 spec 10.1：新增看所属项目，迁入/迁出看两端，项目不变则放行。

闸门本身只管新增与迁入/迁出（CS-03）；撤场后禁止写附件（CT-19a、PF-02）
与禁止把合同恢复为进行中（CT-21）是两条专属规则，调用方用 `project_withdrawn`
判断状态，不在这里扩张闸门的语义。
"""
from __future__ import annotations

from rest_framework.exceptions import ValidationError

WITHDRAWN_STATUS = "已撤场"


def project_withdrawn(project) -> bool:
    """项目是否已撤场；项目缺失按「未撤场」处理，由各模块的必填校验负责。"""
    return project is not None and project.status == WITHDRAWN_STATUS


def project_gate_violation(*, creating: bool, old_project, new_project, business: str):
    """返回违反撤场闸门的 (字段名, 消息)，未违反返回 None。

    creating=True 时 old_project 应为 None。
    business 是业务名词，如「结算」「投入」「合同」「文件」，与 CS-02 文案对应。
    """
    if creating:
        if project_withdrawn(new_project):
            return "project_id", f"项目「{new_project.project_name}」已撤场，不能新增{business}"
        return None

    # 编辑：project_id 未提交（new_project=None）或未变化都不属于迁移，撤场也放行（CS-03）。
    if new_project is None:
        return None
    if old_project is not None and new_project.pk == old_project.pk:
        return None

    # 源与目标均已撤场时先报源（迁出），符合 CS-02 的优先级。
    if project_withdrawn(old_project):
        return "project_id", f"项目「{old_project.project_name}」已撤场，不能迁出{business}"
    if project_withdrawn(new_project):
        return "project_id", f"项目「{new_project.project_name}」已撤场，不能迁入{business}"
    return None


def validate_project_gate(*, creating: bool, old_project, new_project, business: str) -> None:
    """直接抛 ValidationError 的版本，供需要立即失败的调用方使用。"""
    violation = project_gate_violation(
        creating=creating, old_project=old_project, new_project=new_project, business=business
    )
    if violation is not None:
        field, message = violation
        raise ValidationError({field: [message]})
