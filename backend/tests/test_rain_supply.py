"""雨天防护物资可兑现领用的端到端场景测试。

用独立 sqlite 文件跑两条决策路径：
1) 优先舞台：舞台队先领走唯一合格固定件，入口队先部分领用防雨布，仓库晚补两枚后兑现；
2) 优先入口：入口队登记一枚待补的部分领用，舞台队当场无法修好。
另覆盖：损坏补报释放占用且保留借出回查、验收无效不可再发、同件物资独占、尺寸耐雨过滤。

运行：cd backend && WORKBENCH_DB=runtime/scenario.sqlite3 .venv/bin/python -I tests/test_rain_supply.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import service_for  # noqa: E402
from app.store import store  # noqa: E402

rain = service_for("rain_material")
requisition = service_for("material_requisition")

failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {label}" + (f" -> {detail}" if detail else ""))
    if not condition:
        failures.append(label)


def find_material(code: str) -> dict:
    return next(row for row in store.rows("rain_material") if row["物资编号"] == code)


def find_req(no: str) -> dict:
    return next(row for row in store.rows("material_requisition") if row["登记编号"] == no)


def reset_db(tag: str) -> None:
    db_path = Path(os.environ["WORKBENCH_DB"])
    if db_path.exists():
        db_path.unlink()
    # 重新初始化 store 内的连接与种子数据。
    store.__init__()
    print(f"\n========== 场景 {tag} ==========")


def assert_search_rules() -> None:
    print("\n-- 可兑现领用检索：尺寸 / 耐雨 / 可立即领用 --")
    tarp = rain.search_available(material_name="防雨布", rainfall="暴雨", spec="4m×6m")
    ready_codes = {item["物资编号"] for item in tarp["items"]}
    check("暴雨4m×6m防雨布仅TARP-01现成可交", ready_codes == {"WP-TARP-01"}, str(ready_codes))

    heavy = rain.search_available(material_name="防雨布", rainfall="大暴雨", spec="4m×6m")
    check("大暴雨要求下无现成防雨布（耐雨不达标全过滤）", heavy["total"] == 0)

    small = rain.search_available(material_name="防雨布", rainfall="暴雨", spec="3m×4m")
    check("尺寸精确匹配：3m×4m查询只返回TARP-03且不混入4m×6m",
          {i["物资编号"] for i in small["items"]} == {"WP-TARP-03"})

    all_tarps = rain.search_available(material_name="防雨布", immediate_only=False)
    reasons = {item["物资编号"]: item.get("不可领用原因", "") for item in all_tarps["items"]}
    check("残损TARP-04不算现成可交", "残损" in reasons["WP-TARP-04"], reasons["WP-TARP-04"])
    check("接待队占用的TARP-05不可再发", "接待队" in reasons["WP-TARP-05"], reasons["WP-TARP-05"])

    fixes = rain.search_available(material_name="固定件", spec="G-12")
    fix_codes = {item["物资编号"] for item in fixes["items"]}
    check("G-12合格可立即领用仅FIX-03一枚", fix_codes == {"WP-FIX-03"}, str(fix_codes))

    all_fixes = rain.search_available(material_name="固定件", immediate_only=False)
    fix_reasons = {item["物资编号"]: item.get("不可领用原因", "") for item in all_fixes["items"]}
    check("验收无效FIX-06不能再发", "验收无效" in fix_reasons["WP-FIX-06"], fix_reasons["WP-FIX-06"])
    check("在途FIX-04不可立即领用", "在途" in fix_reasons["WP-FIX-04"], fix_reasons["WP-FIX-04"])
    check("已借出FIX-01仍被入口队占用", "入口队" in fix_reasons["WP-FIX-01"], fix_reasons["WP-FIX-01"])
    check("种子已补报损坏的FIX-02按残损处理而非被队伍占用",
          "残损" in fix_reasons["WP-FIX-02"], fix_reasons["WP-FIX-02"])
    g10 = rain.search_available(material_name="固定件", spec="G-10")
    check("规格G-10不与G-12需求混同", {i["物资编号"] for i in g10["items"]} == {"WP-FIX-07"})

    fulfillable = requisition.search_fulfillable()
    by_no = {item["登记编号"]: item for item in fulfillable["items"]}
    check("舞台队REQU-0003可当场全额兑现", by_no["REQU-0003"]["可兑现"] is True)
    check("入口队REQU-0002不可全额但可部分领用",
          by_no["REQU-0002"]["可兑现"] is False and by_no["REQU-0002"]["可部分领用"] is True)
    gap = by_no["REQU-0002"]["缺口"]
    check("入口队缺口含固定件×1", any("固定件" in g for g in gap), str(gap))


def scenario_stage_first() -> None:
    """路径一：先核对舞台能当场修好；入口队后补。"""
    reset_db("A：舞台队优先，十分钟内先修小棚")
    assert_search_rules()

    print("\n-- 备件损坏补报（REQU-0001 / WP-FIX-02）--")
    entry, msg = requisition.report_damage(1, ["WP-FIX-02"])
    check("补报后领用单回到待办理可重新办理", entry is not None and entry["status"] == "待办理", msg)
    damaged = find_material("WP-FIX-02")
    check("损坏件标记残损并释放占用", damaged["物资状态"] == "残损" and damaged["占用队伍"] == "")
    borrowed = find_material("WP-FIX-01")
    check("已借出的FIX-01保留入口队占用可回查",
          borrowed["库存状态"] == "已借出" and borrowed["占用队伍"] == "入口队")
    history = [o for o in find_req("REQU-0001")["出库明细"] if o["物资编号"] == "WP-FIX-02"][0]
    check("出库历史保留原始结果并追加损坏补报标记", history["结果"] == "待领取-损坏补报", history["结果"])

    print("\n-- 舞台队全额领用唯一合格固定件 --")
    stage, msg = requisition.issue_full(3)
    check("舞台队REQU-0003全额领用成功", stage is not None and stage["status"] == "已领用", msg)
    fix03 = find_material("WP-FIX-03")
    check("FIX-03登记为舞台队已借出",
          fix03["库存状态"] == "已借出" and fix03["占用队伍"] == "舞台队"
          and fix03["关联领用单"] == "REQU-0003")

    print("\n-- 同一件物资只允许一个有效领用安排 --")
    again, msg = requisition.issue_full(3)
    check("已办结领用单不能重复占用", again is None and "已办结" in msg, msg)

    print("\n-- 入口队全额失败后办理部分领用（防雨布先出库，固定件待补）--")
    blocked_full, msg = requisition.issue_full(2)
    check("入口队全额领用被拒（配件数量不足）", blocked_full is None and "不足" in msg, msg)
    partial, msg = requisition.issue_partial(2)
    check("入口队部分领用登记待补成功", partial is not None and partial["status"] == "部分领用待补", msg)
    issued_codes = {o["物资编号"] for o in partial["出库明细"]}
    check("部分领用仅出库TARP-01（FIX-03已被舞台队占用）",
          issued_codes == {"WP-TARP-01"}, str(issued_codes))
    backorder_names = {(b["物资名称"], b["规格尺寸"], b["需求数量"]) for b in partial["待补明细"]}
    check("待补明细含G-12固定件2枚", ("固定件", "G-12", 2) in backorder_names, str(backorder_names))
    check("应急负责人同一记录可见缺少配件",
          any("固定件" in g for g in partial["缺少配件"]), str(partial["缺少配件"]))
    tarp01 = find_material("WP-TARP-01")
    check("TARP-01关联入口队领用单", tarp01["占用队伍"] == "入口队" and tarp01["关联领用单"] == "REQU-0002")

    print("\n-- 部分领用待补仍在可兑现检索内且已交付部件保持占用 --")
    waiting = {item["登记编号"]: item for item in requisition.search_fulfillable()["items"]}
    check("REQU-0002部分领用待补仍可检索续办", "REQU-0002" in waiting)
    check("待补单据显示固定件缺口", any("固定件" in g for g in waiting["REQU-0002"]["缺口"]))
    tarp_busy = rain.search_available(material_name="防雨布", spec="4m×6m", rainfall="暴雨")
    check("已交付的TARP-01不再被任何新检索视为现成可交",
          all(item["物资编号"] != "WP-TARP-01" for item in tarp_busy["items"]))

    print("\n-- 十分钟后仓库晚补两枚同规格固定件 --")
    received, msg = requisition.receive_backorder(2, ["WP-FIX-04", "WP-FIX-05"])
    check("仓库送达后入口队领用单全额兑现", received is not None and received["status"] == "已领用", msg)
    check("入口队最终实际领取固定件2枚",
          sum(o["数量"] for o in received["出库明细"] if o["物资名称"] == "固定件") == 2)
    check("兑现后无缺少配件", received["缺少配件"] == [])
    check("补到的FIX-04转为入口队已借出",
          find_material("WP-FIX-04")["库存状态"] == "已借出"
          and find_material("WP-FIX-04")["占用队伍"] == "入口队")

    print("\n-- 终态领用单拒绝重复办理 --")
    done_no, done_msg = requisition.issue_partial(2)
    check("已全额领用单据不能再部分领用", done_no is None and "已办结" in done_msg, done_msg)
    damage_no, damage_msg = requisition.report_damage(2, ["WP-FIX-04"])
    check("已领用单据不能再补报损坏", damage_no is None and "已领用" in damage_msg, damage_msg)


def scenario_entry_first() -> None:
    """路径二：入口队先登记一枚待补；舞台队当场修不好。"""
    reset_db("B：入口队先登记一枚待补，舞台队等待")
    assert_search_rules()

    print("\n-- 入口队通过统一「办理」动作自动转部分领用 --")
    entry, msg = requisition.run_action(2, "办理领用")
    check("办理动作自动落地部分领用待补", entry is not None and entry["status"] == "部分领用待补", msg)
    issued = {o["物资编号"]: o for o in entry["出库明细"]}
    check("入口队当场拿到防雨布TARP-01与固定件FIX-03各一",
          set(issued) == {"WP-TARP-01", "WP-FIX-03"}, str(issued))
    check("入口队实际领取固定件1枚，另1枚登记待补",
          sum(b["需求数量"] for b in entry["待补明细"] if b["物资名称"] == "固定件") == 1)

    print("\n-- 舞台队核对：唯一合格固定件已被入口队占用 --")
    stage, msg = requisition.issue_full(3)
    check("舞台队无法当场修好（无现成固定件）", stage is None and "不足" in msg, msg)
    plan = next(item for item in requisition.search_fulfillable(team="舞台队")["items"]
                if item["登记编号"] == "REQU-0003")
    check("可兑现检索显示舞台队缺口为固定件G-12×1",
          plan["可兑现"] is False and "固定件×1" in "".join(plan["缺口"]), str(plan["缺口"]))

    print("\n-- 验收驳回：在途来件验收无效则不能再发 --")
    rejected, msg = requisition.reject_inspection(3, ["WP-FIX-04"])
    check("验收驳回写回舞台队同一记录", rejected is not None and "验收无效" in rejected["办理备注"], msg)
    bad = find_material("WP-FIX-04")
    check("FIX-04隔离为验收无效", bad["物资状态"] == "验收无效" and bad["占用队伍"] == "")
    no_receive, msg = requisition.receive_backorder(3, ["WP-FIX-04"])
    check("验收无效件不能按在途收货再发", no_receive is None and "在途" in msg, msg)

    print("\n-- 仅另一枚在途固定件送达，舞台队小棚仍可修复 --")
    done, msg = requisition.receive_backorder(3, ["WP-FIX-05"])
    check("FIX-05送达后舞台队全额兑现", done is not None and done["status"] == "已领用", msg)
    check("舞台队实际领取固定件1枚",
          sum(o["数量"] for o in done["出库明细"] if o["物资名称"] == "固定件") == 1)

    print("\n-- 接待与布置同时段不能同时占用同一件物资 --")
    tarp05 = find_material("WP-TARP-05")
    check("TARP-05始终只挂接待队REQU-0004一个有效安排",
          tarp05["占用队伍"] == "接待队" and tarp05["关联领用单"] == "REQU-0004")
    conflict_req, _ = requisition.create_requisition({
        "预案编号": "EMER-0004", "领用队伍": "布置队", "使用时段": "雨天防护同时段",
        "需求明细": [{"物资名称": "防雨布", "规格尺寸": "4m×6m",
                  "可承受雨量": "暴雨", "需求数量": 1}],
    })
    check("布置队新领用请求可登记但检索不到被占用的TARP-05", conflict_req is not None)
    new_id = conflict_req["id"]
    impossible, msg = requisition.issue_full(new_id)
    check("布置队无法把接待队占用的防雨布再发一次", impossible is None, msg)


def main() -> None:
    scenario_stage_first()
    scenario_entry_first()
    print("\n========== 汇总 ==========")
    if failures:
        print(f"{len(failures)} 项断言失败：")
        for label in failures:
            print(" -", label)
        raise SystemExit(1)
    print("全部断言通过")


if __name__ == "__main__":
    main()
