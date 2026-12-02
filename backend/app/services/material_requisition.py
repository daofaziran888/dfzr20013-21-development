"""预案物资领用单领域服务。

布置工程从应急预案受理领用请求：把预案物资需求与实际出库材料关联到同一条记录，
按「尺寸 + 耐雨 + 配件数量」判定能否当场兑现，并保证同一件物资只有一个有效领用安排。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.rain_material import (
    ACTIVE_REQUISITION_STATUS,
    TERMINAL_REQUISITION_STATUS,
    RainMaterialService,
)
from app.store import store

MODULE = "material_requisition"
RAIN_MODULE = "rain_material"


class MaterialRequisitionService(BaseModuleService):
    MODULE = MODULE
    ENTITY = "预案物资领用单"
    OPERATION_TERM = "办理领用"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "登记编号", "预案编号", "领用队伍", "使用时段", "用途说明", "需求明细",
        "出库明细", "待补明细", "缺少配件", "办理备注", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["预案编号", "领用队伍", "使用时段", "需求明细"]
    STATUS_ORDER = ["待办理", "部分领用", "部分领用待补", "已领用", "已关闭"]
    # 动作入口：两队在备件损坏补报时都点「办理」，具体兑现方式由仓库按库存判定。
    ACTION_RULES = {
        "办理领用": "待办理",
        "全额领用": "已领用",
        "部分领用登记待补": "部分领用待补",
        "补报损坏": "待办理",
        "验收驳回": "待办理",
        "关闭领用单": "已关闭",
    }
    NEGATIVE_ACTIONS = ["补报损坏", "验收驳回"]

    def __init__(self) -> None:
        self.materials = RainMaterialService()

    # ---- 可兑现领用检索 ---------------------------------------------------

    def search_fulfillable(self, *, team: str | None = None) -> dict[str, Any]:
        """检索所有待办理领用单，并标注每条需求此刻能实际出库的材料与缺口。"""
        blocked = self.materials._blocked_codes()
        items: list[dict[str, Any]] = []
        for req in store.rows(self.MODULE):
            if req.get("status") not in ACTIVE_REQUISITION_STATUS:
                continue
            if team and team not in str(req.get("领用队伍", "")):
                continue
            plan = self._plan_fulfillment(req, blocked)
            item = dict(req)
            item["可兑现"] = plan["可兑现"]
            item["可立即出库"] = plan["可立即出库"]
            item["缺口"] = plan["缺口"]
            item["可部分领用"] = bool(plan["可立即出库"])
            item["判定说明"] = plan["说明"]
            items.append(item)
        return {
            "items": items,
            "total": len(items),
            "规则": "须同时满足尺寸、耐雨与配件数量；残损、验收无效或被其他组实际占用的部件不算现成可交",
        }

    def _plan_fulfillment(
        self, req: dict[str, Any], blocked: dict[str, str]
    ) -> dict[str, Any]:
        # 先扣除本单已有效出库的数量；损坏补报过的出库行不再抵扣需求。
        issued_count: dict[tuple[str, str], int] = {}
        for out in req.get("出库明细", []):
            if "损坏补报" in str(out.get("结果", "")):
                continue
            key = (str(out.get("物资名称", "")), str(out.get("规格尺寸", "")))
            issued_count[key] = issued_count.get(key, 0) + int(out.get("数量", 0))
        ready_out: list[dict[str, Any]] = []
        gaps: list[str] = []
        backorders: list[dict[str, Any]] = []
        for need in req.get("需求明细", []):
            name = str(need.get("物资名称", ""))
            spec = str(need.get("规格尺寸", ""))
            rainfall = str(need.get("可承受雨量", "通用"))
            remaining = int(need.get("需求数量", 0)) - issued_count.get((name, spec), 0)
            if remaining <= 0:
                continue
            candidates = [
                row for row in store.rows(RAIN_MODULE)
                if str(row.get("物资名称", "")) == name
                and str(row.get("规格尺寸", "")).casefold() == spec.casefold()
                and self.materials._withstands(row.get("可承受雨量"), rainfall)
                and self.materials._is_ready(row, blocked)
            ]
            picked = candidates[:remaining]
            for row in picked:
                ready_out.append({
                    "物资编号": row.get("物资编号"),
                    "物资名称": name,
                    "规格尺寸": spec,
                    "数量": 1,
                    "结果": "可立即出库",
                })
            shortage = remaining - len(picked)
            if shortage:
                gaps.append(f"{name}×{shortage}（{spec}/{rainfall}）")
                backorders.append({
                    "物资名称": name,
                    "规格尺寸": spec,
                    "可承受雨量": rainfall,
                    "需求数量": shortage,
                })
        fulfillable = not gaps
        if fulfillable:
            note = "尺寸、耐雨与配件数量均满足，可全额领用"
        elif ready_out:
            note = "仅能部分领用，缺口可登记为待补"
        else:
            note = "暂无现成可交部件，等待仓库补货或其他组释放"
        return {
            "可兑现": fulfillable,
            "可立即出库": ready_out,
            "缺口": gaps,
            "待补项": backorders,
            "说明": note,
        }

    # ---- 登记新领用请求 ---------------------------------------------------

    def create_requisition(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE, RAIN_MODULE):
            missing = [
                field for field in self.REQUIRED_FIELDS
                if not values.get(field)
            ]
            if missing:
                return None, missing
            rows = store.rows(self.MODULE)
            needs = self._normalize_needs(values.get("需求明细"))
            if not needs:
                return None, ["需求明细"]
            entry = {
                "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
                "status": "待办理",
                "pending": True,
                "abnormal": False,
                "登记编号": values.get("登记编号") or self._next_no(rows),
                "预案编号": values.get("预案编号", ""),
                "领用队伍": values.get("领用队伍", ""),
                "使用时段": values.get("使用时段", ""),
                "用途说明": values.get("用途说明", ""),
                "需求明细": needs,
                "出库明细": [],
                "待补明细": [],
                "缺少配件": self._gap_labels(needs, {}),
                "办理备注": values.get("办理备注", ""),
                "负责人": values.get("负责人", "布置工程"),
                "生效版本": "V1",
                "备注说明": values.get("备注说明", ""),
            }
            rows.append(entry)
            return entry, []

    # ---- 办理动作 ---------------------------------------------------------

    def issue_full(self, requisition_id: int) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE, RAIN_MODULE):
            req = self._find(requisition_id)
            if req is None:
                return None, f"{self.ENTITY} {requisition_id} 不存在或已归档"
            if req.get("status") not in ACTIVE_REQUISITION_STATUS:
                return None, f"领用单 {req.get('登记编号')} 已办结，不能重复占用物资"
            blocked = self.materials._blocked_codes()
            plan = self._plan_fulfillment(req, blocked)
            if not plan["可兑现"]:
                return None, "现成可交部件不足，无法全额领用：" + "、".join(plan["缺口"])
            for picked in plan["可立即出库"]:
                self.materials.mark_issued(
                    picked["物资编号"], str(req.get("领用队伍", "")), str(req.get("登记编号", "")))
            req["出库明细"] = [
                {**picked, "结果": "已出库"} for picked in plan["可立即出库"]
            ]
            req["待补明细"] = []
            req["缺少配件"] = []
            req["status"] = "已领用"
            req["pending"] = False
            req["abnormal"] = False
            req["办理备注"] = self._append(req.get("办理备注"), "布置工程已按预案确认全额出库")
            return req, f"领用单 {req.get('登记编号')} 已全额领用，实际出库材料已关联记录"

    def issue_partial(
        self, requisition_id: int, backorders: list[dict[str, Any]] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """部分领用：现成部件立即出库，其余登记为待补（如入口队先领一枚固定件）。"""
        with store.edit(self.MODULE, RAIN_MODULE):
            req = self._find(requisition_id)
            if req is None:
                return None, f"{self.ENTITY} {requisition_id} 不存在或已归档"
            if req.get("status") not in ACTIVE_REQUISITION_STATUS:
                return None, f"领用单 {req.get('登记编号')} 已办结，不能重复占用物资"
            blocked = self.materials._blocked_codes()
            plan = self._plan_fulfillment(req, blocked)
            if not plan["可立即出库"]:
                return None, "没有任何现成可交部件，无法办理部分领用"
            issued: list[dict[str, Any]] = []
            for picked in plan["可立即出库"]:
                self.materials.mark_issued(
                    picked["物资编号"], str(req.get("领用队伍", "")), str(req.get("登记编号", "")))
                issued.append({**picked, "结果": "已出库"})
            req["出库明细"] = [*req.get("出库明细", []), *issued]
            req["待补明细"] = self._merge_backorders(req, plan["待补项"], backorders or [])
            req["缺少配件"] = plan["缺口"]
            req["status"] = "部分领用待补"
            req["pending"] = True
            req["abnormal"] = False
            req["办理备注"] = self._append(
                req.get("办理备注"),
                f"部分领用已出库{len(issued)}件，缺口登记待补：{'、'.join(plan['缺口'])}",
            )
            return req, f"领用单 {req.get('登记编号')} 已部分领用，缺少配件已在同一记录可见"

    def report_damage(self, requisition_id: int, material_codes: list[str]) -> tuple[dict[str, Any] | None, str]:
        """备件损坏补报：残损件释放占用，已借出记录保留可回查，未到手的组合可重新办理。"""
        with store.edit(self.MODULE, RAIN_MODULE):
            req = self._find(requisition_id)
            if req is None:
                return None, f"{self.ENTITY} {requisition_id} 不存在或已归档"
            if req.get("status") in TERMINAL_REQUISITION_STATUS:
                return None, f"领用单 {req.get('登记编号')} 已{req.get('status')}，不能再补报损坏"
            damaged: list[str] = []
            for code in material_codes:
                target = self.materials._find_by_code(code)
                if target is None:
                    return None, f"物资编号 {code} 不存在，无法补报"
                self.materials.report_damaged(code)
                damaged.append(code)
            # 出库明细中追加损坏补报标记，保留原始交付结果（已借出/待领取）供回查。
            for out in req.get("出库明细", []):
                if out.get("物资编号") in damaged and "损坏补报" not in str(out.get("结果", "")):
                    out["结果"] = f"{out.get('结果')}-损坏补报"
            req["status"] = "待办理"
            req["pending"] = True
            req["abnormal"] = True
            req["缺少配件"] = self._recalc_gaps(req)
            req["办理备注"] = self._append(
                req.get("办理备注"),
                f"备件损坏补报：{'、'.join(damaged)}；已借出可回查，尚未拿到的组合可重新办理",
            )
            return req, f"领用单 {req.get('登记编号')} 已补报损坏，可重新继续办理"

    def reject_inspection(
        self, requisition_id: int, material_codes: list[str]
    ) -> tuple[dict[str, Any] | None, str]:
        """验收无效的固定件不能再发：隔离物资并在领用单同一记录提示缺口。"""
        with store.edit(self.MODULE, RAIN_MODULE):
            req = self._find(requisition_id)
            if req is None:
                return None, f"{self.ENTITY} {requisition_id} 不存在或已归档"
            if req.get("status") in TERMINAL_REQUISITION_STATUS:
                return None, f"领用单 {req.get('登记编号')} 已{req.get('status')}，不能再验收驳回"
            rejected: list[str] = []
            for code in material_codes:
                target = self.materials._find_by_code(code)
                if target is None:
                    return None, f"物资编号 {code} 不存在，无法验收驳回"
                self.materials.reject_for_inspection(code)
                rejected.append(code)
            req["status"] = "待办理"
            req["pending"] = True
            req["abnormal"] = True
            req["缺少配件"] = self._recalc_gaps(req)
            req["办理备注"] = self._append(
                req.get("办理备注"),
                f"验收无效隔离：{'、'.join(rejected)}，该固定件不能再发",
            )
            return req, f"领用单 {req.get('登记编号')} 已记录验收驳回，应急负责人可在同一记录查看缺少配件"

    def receive_backorder(self, requisition_id: int, material_codes: list[str]) -> tuple[dict[str, Any] | None, str]:
        """仓库晚些把在途同规格物资送到：验收入库后继续兑现待补领用单。"""
        with store.edit(self.MODULE, RAIN_MODULE):
            req = self._find(requisition_id)
            if req is None:
                return None, f"{self.ENTITY} {requisition_id} 不存在或已归档"
            if req.get("status") in TERMINAL_REQUISITION_STATUS:
                return None, f"领用单 {req.get('登记编号')} 已{req.get('status')}，不再受理仓库送达"
            received: list[str] = []
            for code in material_codes:
                target = self.materials._find_by_code(code)
                if target is None:
                    return None, f"物资编号 {code} 不存在，无法确认仓库送达"
                if target.get("库存状态") != "在途":
                    return None, f"物资 {code} 当前为{target.get('库存状态')}，不在在途状态，不能按仓库送达验收"
                self.materials.receive_from_warehouse(code)
                received.append(code)
            blocked = self.materials._blocked_codes()
            plan = self._plan_fulfillment(req, blocked)
            note = f"仓库送达：{'、'.join(received)}"
            if plan["可兑现"]:
                for picked in plan["可立即出库"]:
                    self.materials.mark_issued(
                        picked["物资编号"], str(req.get("领用队伍", "")), str(req.get("登记编号", "")))
                req["出库明细"] = [*req.get("出库明细", []),
                                   *[{**picked, "结果": "待补到货已出库"} for picked in plan["可立即出库"]]]
                req["待补明细"] = []
                req["缺少配件"] = []
                req["status"] = "已领用"
                req["pending"] = False
                req["abnormal"] = False
                note += "；待补配件已齐，领用单全额兑现"
            else:
                req["缺少配件"] = plan["缺口"]
                note += "；仍有缺口：" + "、".join(plan["缺口"])
            req["办理备注"] = self._append(req.get("办理备注"), note)
            return req, f"领用单 {req.get('登记编号')} 已处理仓库送达"

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """动作路由统一入口：通用「办理」按库存自动选择全额或部分，其余动作显式分派。"""
        if action == "办理领用":
            entry, message = self.issue_full(entry_id)
            if entry is not None:
                return entry, message
            # 全额不成立时若存在部分可交部件，转为部分领用登记待补。
            partial, partial_message = self.issue_partial(entry_id)
            if partial is not None:
                return partial, partial_message
            return None, message
        if action == "全额领用":
            return self.issue_full(entry_id)
        if action == "部分领用登记待补":
            return self.issue_partial(entry_id)
        if action == "关闭领用单":
            with store.edit(self.MODULE):
                req = self._find(entry_id)
                if req is None:
                    return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
                req["status"] = "已关闭"
                req["pending"] = False
                return req, f"领用单 {req.get('登记编号')} 已关闭"
        return None, f"动作「{action}」需要附带物资编号，请使用对应专项办理接口"

    # ---- 辅助 -------------------------------------------------------------

    def _find(self, entry_id: int) -> dict[str, Any] | None:
        return next((row for row in store.rows(self.MODULE) if row.get("id") == entry_id), None)

    @staticmethod
    def _normalize_needs(raw: Any) -> list[dict[str, Any]]:
        if not isinstance(raw, list):
            return []
        needs: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict) or not item.get("物资名称") or not item.get("规格尺寸"):
                continue
            try:
                quantity = int(item.get("需求数量", 1))
            except (TypeError, ValueError):
                quantity = 1
            if quantity <= 0:
                continue
            needs.append({
                "物资名称": str(item["物资名称"]),
                "规格尺寸": str(item["规格尺寸"]),
                "可承受雨量": str(item.get("可承受雨量", "通用")),
                "需求数量": quantity,
            })
        return needs

    def _gap_labels(self, needs: list[dict[str, Any]], issued_count: dict[tuple[str, str], int]) -> list[str]:
        labels: list[str] = []
        for need in needs:
            key = (need["物资名称"], need["规格尺寸"])
            shortage = need["需求数量"] - issued_count.get(key, 0)
            if shortage > 0:
                labels.append(
                    f"{need['物资名称']}×{shortage}（{need['规格尺寸']}/{need['可承受雨量']}）")
        return labels

    def _merge_backorders(
        self,
        req: dict[str, Any],
        pending: list[dict[str, Any]],
        extra: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """合并既有待补、本次缺口与显式登记的待补项，按物资+规格汇总数量。"""
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for item in [*req.get("待补明细", []), *pending, *extra]:
            if not item.get("物资名称"):
                continue
            key = (str(item.get("物资名称")), str(item.get("规格尺寸", "")))
            try:
                quantity = int(item.get("需求数量", 1))
            except (TypeError, ValueError):
                quantity = 1
            if key in merged:
                merged[key]["需求数量"] += quantity
            else:
                merged[key] = {
                    "物资名称": key[0],
                    "规格尺寸": key[1],
                    "可承受雨量": item.get("可承受雨量", "通用"),
                    "需求数量": quantity,
                }
        return list(merged.values())

    def _recalc_gaps(self, req: dict[str, Any]) -> list[str]:
        """按需求明细减去仍在有效出库明细中的数量，重新计算缺少配件。"""
        issued_count: dict[tuple[str, str], int] = {}
        for out in req.get("出库明细", []):
            if "损坏补报" in str(out.get("结果", "")):
                continue
            key = (str(out.get("物资名称", "")), str(out.get("规格尺寸", "")))
            issued_count[key] = issued_count.get(key, 0) + int(out.get("数量", 0))
        return self._gap_labels(req.get("需求明细", []), issued_count)

    @staticmethod
    def _next_no(rows: list[dict[str, Any]]) -> str:
        return f"REQU-{max((int(row.get('id', 0)) for row in rows), default=0) + 1:04d}"

    @staticmethod
    def _append(existing: Any, note: str) -> str:
        return f"{existing}；{note}" if existing else note
