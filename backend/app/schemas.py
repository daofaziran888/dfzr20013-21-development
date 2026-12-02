"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class RequisitionCreatePayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class RequisitionProcessPayload(BaseModel):
    # 部分领用登记待补时可显式声明待补项；缺省按实际缺口自动登记。
    backorders: list[dict[str, Any]] = Field(default_factory=list)
    remark: str | None = None


class MaterialCodePayload(BaseModel):
    # 补报损坏、验收驳回、仓库送达均按物资编号定位具体部件。
    material_codes: list[str] = Field(default_factory=list)
    remark: str | None = None
