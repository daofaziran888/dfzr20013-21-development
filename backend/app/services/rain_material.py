"""雨天防护物资领域服务。

应急预案按「可承受雨量 + 可立即领用状态」检索防雨布与固定件；
物资的占用、残损、在途等状态随预案物资领用单的办理而联动。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

RAIN_MODULE = "rain_material"
REQUISITION_MODULE = "material_requisition"

# 可立即领用：合格、在库、没有被任何队伍实际占用、没有待处理领用单预占。
AVAILABLE_MATERIAL_STATUS = "在库"
AVAILABLE_QUALITY = "合格"
# 未办结的领用单状态：待办理、部分领用与部分领用待补都仍持有有效领用安排。
ACTIVE_REQUISITION_STATUS = ("待办理", "部分领用", "部分领用待补")
# 终态：已全额兑现或已关闭，不再占用检索入口。
TERMINAL_REQUISITION_STATUS = ("已领用", "已关闭")
# 只有实际交付到队伍手里的出库行才构成占用；待领取、损坏补报行不算。
HANDOVER_RESULTS = ("已借出", "已出库", "已占用", "待补到货已出库")

# 雨量等级，等级越高可承受的雨越大；「通用」用于固定件等不按雨量区分的物资。
RAIN_LEVELS = {"多云": 0, "小雨": 1, "中雨": 2, "大雨": 3, "暴雨": 4, "大暴雨": 5, "通用": 99}


class RainMaterialService(BaseModuleService):
    MODULE = RAIN_MODULE
    ENTITY = "雨天防护物资"
    OPERATION_TERM = "登记物资"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "物资编号", "物资名称", "规格尺寸", "可承受雨量", "物资状态", "库存状态",
        "占用队伍", "关联领用单", "库位", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["物资编号", "物资名称", "规格尺寸", "可承受雨量"]
    STATUS_ORDER = ["在库", "占用中", "待补货", "残损隔离", "已关闭"]
    ACTION_RULES = {
        "登记入库": "在库",
        "标记残损": "残损隔离",
        "撤回记录": "已关闭",
    }
    NEGATIVE_ACTIONS = ["标记残损"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 通用动作只维护 status/pending/abnormal，这里补齐物资台账自己的质量与库存字段。
        entry, message = super()._run_action(entry_id, action)
        if entry is None:
            return entry, message
        if action == "标记残损":
            entry["物资状态"] = "残损"
            entry["库存状态"] = "待补报"
            entry["占用队伍"] = ""
            entry["关联领用单"] = ""
        elif action == "登记入库":
            entry["物资状态"] = "合格"
            entry["库存状态"] = "在库"
            entry["占用队伍"] = ""
            entry["关联领用单"] = ""
        return entry, message

    # ---- 检索 -------------------------------------------------------------

    def search_available(
        self,
        *,
        material_name: str | None = None,
        rainfall: str | None = None,
        spec: str | None = None,
        immediate_only: bool = True,
    ) -> dict[str, Any]:
        """可兑现领用检索：同时满足尺寸（规格）、耐雨与配件数量的现成物资。"""
        rows = store.rows(self.MODULE)
        blocked = self._blocked_codes()
        items: list[dict[str, Any]] = []
        for row in rows:
            if material_name and material_name not in str(row.get("物资名称", "")):
                continue
            if spec and str(row.get("规格尺寸", "")).casefold() != spec.casefold():
                continue
            if rainfall and not self._withstands(row.get("可承受雨量"), rainfall):
                continue
            available = self._is_ready(row, blocked)
            if immediate_only and not available:
                continue
            item = dict(row)
            item["可立即领用"] = available
            if not available:
                item["不可领用原因"] = self._block_reason(row, blocked)
            items.append(item)
        return {
            "items": items,
            "total": len(items),
            "filters": {
                "物资名称": material_name or "",
                "可承受雨量": rainfall or "",
                "规格尺寸": spec or "",
                "仅看可立即领用": immediate_only,
            },
        }

    def availability_summary(self) -> dict[str, Any]:
        """应急预案页入口卡片：按物资名称+规格汇总现成可交数量。"""
        blocked = self._blocked_codes()
        summary: dict[tuple[str, str], dict[str, Any]] = {}
        for row in store.rows(self.MODULE):
            key = (str(row.get("物资名称", "")), str(row.get("规格尺寸", "")))
            bucket = summary.setdefault(key, {
                "物资名称": key[0],
                "规格尺寸": key[1],
                "可承受雨量": row.get("可承受雨量", ""),
                "库存总数": 0,
                "可立即领用": 0,
                "残损或无效": 0,
                "在途待补": 0,
                "被占用": 0,
            })
            bucket["库存总数"] += 1
            if self._is_ready(row, blocked):
                bucket["可立即领用"] += 1
            elif row.get("物资状态") in ("残损", "验收无效"):
                bucket["残损或无效"] += 1
            elif row.get("库存状态") == "在途":
                bucket["在途待补"] += 1
            else:
                bucket["被占用"] += 1
        return {"items": sorted(summary.values(), key=lambda item: (item["物资名称"], item["规格尺寸"]))}

    # ---- 供领用单服务调用的领域规则 ---------------------------------------

    @staticmethod
    def _withstands(material_level: Any, required: str) -> bool:
        """耐雨匹配：物资可承受雨量等级不低于预案要求。"""
        return RAIN_LEVELS.get(str(material_level), -1) >= RAIN_LEVELS.get(str(required), -1)

    def _blocked_codes(self) -> dict[str, str]:
        """仍被其他组实际占用、或挂在有效领用单上已实际交付的物资（同一件只允许一个有效安排）。"""
        blocked: dict[str, str] = {}
        for req in store.rows(REQUISITION_MODULE):
            if req.get("status") not in ACTIVE_REQUISITION_STATUS:
                continue
            team = str(req.get("领用队伍", ""))
            for out in req.get("出库明细", []):
                code = str(out.get("物资编号", ""))
                if code and out.get("结果") in HANDOVER_RESULTS:
                    blocked.setdefault(code, team)
        return blocked

    def _is_ready(self, row: dict[str, Any], blocked: dict[str, str]) -> bool:
        return (
            row.get("物资状态") == AVAILABLE_QUALITY
            and row.get("库存状态") == AVAILABLE_MATERIAL_STATUS
            and str(row.get("物资编号", "")) not in blocked
        )

    def _block_reason(self, row: dict[str, Any], blocked: dict[str, str]) -> str:
        code = str(row.get("物资编号", ""))
        if code in blocked:
            return f"已被{blocked[code] or '其他组'}实际占用或预占"
        if row.get("物资状态") in ("残损", "验收无效"):
            return f"物资{row.get('物资状态')}，不能现成可交"
        if row.get("库存状态") == "在途":
            return "仓库在途，未到货不可立即领用"
        if row.get("库存状态") in ("已借出", "已占用", "待补报"):
            return f"库存状态为{row.get('库存状态')}，暂不可交"
        return "不满足可立即领用条件"

    # ---- 状态联动（由领用单服务在同一事务内调用） --------------------------

    def mark_issued(self, material_code: str, team: str, requisition_no: str) -> None:
        row = self._find_by_code(material_code)
        if row is None:
            raise ValueError(f"物资编号 {material_code} 不存在")
        row["库存状态"] = "已借出"
        row["status"] = "占用中"
        row["占用队伍"] = team
        row["关联领用单"] = requisition_no
        row["pending"] = False
        row["abnormal"] = False

    def mark_backorder(self, material_code: str, team: str, requisition_no: str) -> None:
        row = self._find_by_code(material_code)
        if row is None:
            raise ValueError(f"物资编号 {material_code} 不存在")
        row["库存状态"] = "待补报"
        row["status"] = "待补货"
        row["占用队伍"] = team
        row["关联领用单"] = requisition_no
        row["pending"] = True

    def report_damaged(self, material_code: str) -> dict[str, Any]:
        row = self._find_by_code(material_code)
        if row is None:
            raise ValueError(f"物资编号 {material_code} 不存在")
        row["物资状态"] = "残损"
        row["库存状态"] = "待补报"
        row["status"] = "残损隔离"
        row["abnormal"] = True
        # 残损件不再算任何队伍的现成占用，尚未拿到的组合允许重新办理；已借出记录留在领用单上可回查。
        row["占用队伍"] = ""
        row["关联领用单"] = ""
        return row

    def reject_for_inspection(self, material_code: str) -> dict[str, Any]:
        row = self._find_by_code(material_code)
        if row is None:
            raise ValueError(f"物资编号 {material_code} 不存在")
        row["物资状态"] = "验收无效"
        row["库存状态"] = "在库"
        row["status"] = "残损隔离"
        row["abnormal"] = True
        row["占用队伍"] = ""
        row["关联领用单"] = ""
        return row

    def receive_from_warehouse(self, material_code: str) -> dict[str, Any]:
        row = self._find_by_code(material_code)
        if row is None:
            raise ValueError(f"物资编号 {material_code} 不存在")
        if row.get("库存状态") != "在途":
            raise ValueError(f"物资 {material_code} 不在在途状态，无需仓库送达")
        row["物资状态"] = "合格"
        row["库存状态"] = "在库"
        row["status"] = "在库"
        row["pending"] = False
        row["abnormal"] = False
        row["占用队伍"] = ""
        row["关联领用单"] = ""
        return row

    def _find_by_code(self, material_code: str) -> dict[str, Any] | None:
        return next(
            (row for row in store.rows(self.MODULE) if row.get("物资编号") == material_code),
            None,
        )
