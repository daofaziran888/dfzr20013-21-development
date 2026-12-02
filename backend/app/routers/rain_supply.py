"""雨天防护物资与预案物资领用的专项接口。

- 应急预案侧：按可承受雨量、可立即领用状态检索，并查看可兑现领用组合。
- 布置工程侧：受理领用请求，把预案需求与实际出库材料关联到同一条领用记录。
路由层只做参数转发，全部业务判定位于 services 领域服务内。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import (
    ActionResult,
    MaterialCodePayload,
    RequisitionCreatePayload,
    RequisitionProcessPayload,
)
from app.services import service_for
from app.services.material_requisition import MaterialRequisitionService
from app.services.rain_material import RainMaterialService

router = APIRouter(prefix="/api", tags=["雨天物资领用"])


def rain_service() -> RainMaterialService:
    return service_for("rain_material")  # type: ignore[return-value]


def requisition_service() -> MaterialRequisitionService:
    return service_for("material_requisition")  # type: ignore[return-value]


def _result(entry: dict[str, Any] | None, message: str) -> ActionResult:
    return ActionResult(ok=entry is not None, message=message, entry=entry)


# ---- 应急预案：雨天防护物资检索入口 --------------------------------------

@router.get("/emergency/rain-materials/search")
def search_rain_materials(
    material_name: str | None = Query(default=None),
    rainfall: str | None = Query(default=None, description="预案要求的可承受雨量，如暴雨"),
    spec: str | None = Query(default=None, description="尺寸或规格，如 4m×6m / G-12"),
    immediate_only: bool = Query(default=True, description="仅看可立即领用的现成部件"),
) -> dict[str, Any]:
    """可兑现领用检索：尺寸、耐雨、合格且未被占用的防雨布与固定件。"""
    return rain_service().search_available(
        material_name=material_name,
        rainfall=rainfall,
        spec=spec,
        immediate_only=immediate_only,
    )


@router.get("/emergency/rain-materials/summary")
def rain_material_summary() -> dict[str, Any]:
    """应急预案入口卡片：每种规格现成可交数量与缺口构成。"""
    return rain_service().availability_summary()


@router.get("/emergency/requisitions/fulfillable")
def fulfillable_requisitions(team: str | None = Query(default=None)) -> dict[str, Any]:
    """可兑现领用单检索：标注每条预案领用此刻能实际出库的材料与缺少配件。"""
    return requisition_service().search_fulfillable(team=team)


# ---- 布置工程：预案物资领用确认与实际出库 --------------------------------

@router.post("/decoration/requisitions", response_model=ActionResult)
def create_requisition(payload: RequisitionCreatePayload) -> ActionResult:
    """仓库从布置工程受理领用请求，登记到预案物资领用确认记录。"""
    entry, missing = requisition_service().create_requisition(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message="预案物资领用请求已登记", entry=entry)


@router.post("/decoration/requisitions/{entry_id}/issue", response_model=ActionResult)
def issue_requisition(entry_id: int, payload: RequisitionProcessPayload) -> ActionResult:
    """全额领用确认；库存不足时自动转为部分领用并把缺口登记为待补。"""
    entry, message = requisition_service().issue_full(entry_id)
    if entry is None:
        partial, partial_message = requisition_service().issue_partial(entry_id, payload.backorders)
        if partial is not None:
            return _result(partial, partial_message)
    return _result(entry, message)


@router.post("/decoration/requisitions/{entry_id}/partial", response_model=ActionResult)
def partial_requisition(entry_id: int, payload: RequisitionProcessPayload) -> ActionResult:
    """部分领用：如入口队先登记一枚固定件，其余作为待补。"""
    entry, message = requisition_service().issue_partial(entry_id, payload.backorders)
    return _result(entry, message)


@router.post("/decoration/requisitions/{entry_id}/damage", response_model=ActionResult)
def report_damage(entry_id: int, payload: MaterialCodePayload) -> ActionResult:
    """备件损坏补报：已借出可回查，尚未拿到的组合释放后可重新办理。"""
    entry, message = requisition_service().report_damage(entry_id, payload.material_codes)
    return _result(entry, message)


@router.post("/decoration/requisitions/{entry_id}/reject", response_model=ActionResult)
def reject_inspection(entry_id: int, payload: MaterialCodePayload) -> ActionResult:
    """验收无效的固定件不能再发，缺少配件回写到同一条领用记录。"""
    entry, message = requisition_service().reject_inspection(entry_id, payload.material_codes)
    return _result(entry, message)


@router.post("/decoration/requisitions/{entry_id}/receive", response_model=ActionResult)
def receive_backorder(entry_id: int, payload: MaterialCodePayload) -> ActionResult:
    """仓库晚些送达同规格部件，验收入库后继续兑现待补领用单。"""
    entry, message = requisition_service().receive_backorder(entry_id, payload.material_codes)
    return _result(entry, message)
