"""转场候补领域服务：候补回执、候补视图聚合，以及带着候补回执办理排定转场。

候补回执只表达"想约这个花窗"，本身不占车次；真正占用车次发生在「排定转场」。
带候补排定与普通排定共用 SCHEDULE_LOCK，保证同班次并发办理时车次归属唯一。
"""
from __future__ import annotations

from datetime import date as date_cls
from typing import Any

from app.services.base import BaseModuleService
from app.services.waitlist_support import (
    SCHEDULE_LOCK,
    parse_day,
    window_bookability,
    window_summary,
)
from app.store import store


class MigrationWaitlistService(BaseModuleService):
    MODULE = "migration_waitlist"
    ENTITY = "候补回执"
    OPERATION_TERM = "确认候补"
    LIST_FIELDS = [
        "关联蜂场", "关联花窗", "关联蜂群", "目标蜜源", "计划转运日期", "班次",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联花窗", "关联蜂群", "计划转运日期"]
    STATUS_ORDER = ["草稿", "已确认", "已排定", "已撤回"]
    ACTION_RULES = {"确认候补": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---------- 基础校验 ----------
    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        return self._validate_values(values)

    def _validate_values(self, values: dict[str, Any]) -> tuple[bool, str]:
        try:
            window_id = int(values.get("关联花窗"))
        except (ValueError, TypeError):
            return False, f"关联花窗 ID 无效：{values.get('关联花窗')}"
        window = store.find("migration_window", window_id)
        if window is None:
            return False, f"关联花窗 {window_id} 不存在"

        try:
            colony_id = int(values.get("关联蜂群"))
        except (ValueError, TypeError):
            return False, f"关联蜂群 ID 无效：{values.get('关联蜂群')}"
        colony = store.find("colony", colony_id)
        if colony is None or colony.get("status") == "已撤回":
            return False, f"关联蜂群 {colony_id} 不存在或已被撤回"

        day = parse_day(values.get("计划转运日期"))
        if day is None:
            return False, f"计划转运日期无效：{values.get('计划转运日期')}"

        # 只把指定蜂场已确认且覆盖计划转运日期的花期算进候补。
        bookable, reason = window_bookability(window, day)
        if not bookable:
            return False, f"花窗不可预约：{reason}"
        if str(values.get("目标蜜源") or window.get("蜜源植物")) != str(window.get("蜜源植物")):
            return False, "候补目标蜜源与花窗不一致"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "确认候补":
            day = parse_day(entry.get("计划转运日期"))
            window = store.find("migration_window", int(entry["关联花窗"]))
            if window is None:
                return False, f"关联花窗 {entry['关联花窗']} 不存在"
            if day is None:
                return False, "计划转运日期无效"
            bookable, reason = window_bookability(window, day)
            if not bookable:
                return False, f"花窗不可预约：{reason}"
        return True, ""

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "撤回记录":
            entry = store.find(self.MODULE, entry_id)
            if entry is not None and entry.get("status") == "已排定":
                return None, "已排定的候补回执随转场计划管理，不能单独撤回"
        return super().run_action(entry_id, action)

    # ---------- 候补视图 ----------
    def board(self, day: date_cls | None = None) -> dict[str, Any]:
        """转场候补视图：当天可预约花窗，按蜂场分组展示余下的车次。"""
        day = day or date_cls.today()
        windows: list[dict[str, Any]] = []
        for window in store.rows("migration_window"):
            if window.get("status") == "已撤回":
                continue
            windows.append(window_summary(window, day))

        apiary_map: dict[int, dict[str, Any]] = {}
        for item in windows:
            apiary_id = int(item["apiary_id"])
            group = apiary_map.setdefault(apiary_id, {
                "apiary_id": apiary_id,
                "apiary_name": item["apiary_name"],
                "windows": [],
            })
            group["windows"].append(item)

        groups = sorted(apiary_map.values(), key=lambda group: group["apiary_id"])
        bookable_windows = [item for item in windows if item["bookable"]]
        return {
            "date": day.isoformat(),
            "total_windows": len(windows),
            "bookable_windows": len(bookable_windows),
            "groups": groups,
            "waitlist_receipts": [
                row for row in store.rows(self.MODULE) if row.get("status") != "已撤回"
            ],
        }

    # ---------- 带候补排定转场 ----------
    def schedule_with_receipt(
        self,
        *,
        receipt_id: int | None,
        window_id: int,
        colony_id: int,
        plan_date: str,
        shift: str,
        transport: str = "",
        operator: str = "",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """带着候补选择办理排定转场：创建转场计划并在锁内尝试占用花窗车次。"""
        from app.services import service_for

        with SCHEDULE_LOCK:
            window = store.find("migration_window", window_id)
            if window is None:
                return None, f"关联花窗 {window_id} 不存在"
            colony = store.find("colony", colony_id)
            if colony is None or colony.get("status") == "已撤回":
                return None, f"关联蜂群 {colony_id} 不存在或已被撤回"
            apiary_id = int(window["关联蜂场"])

            receipt = None
            if receipt_id is not None:
                receipt = store.find(self.MODULE, int(receipt_id))
                if receipt is None or receipt.get("status") == "已撤回":
                    return None, f"候补回执 {receipt_id} 不存在或已撤回"
                if receipt.get("status") == "已排定":
                    return None, f"候补回执 {receipt_id} 已排定，不能重复占用车次"
                if int(receipt.get("关联花窗", 0)) != window_id:
                    return None, "候补回执与所选花窗不一致"
                if int(receipt.get("关联蜂群", 0)) != colony_id:
                    return None, "候补回执与所选蜂群不一致"

            day = parse_day(plan_date)
            if day is None:
                return None, f"计划转运日期无效：{plan_date}"
            bookable, reason = window_bookability(window, day)
            if not bookable:
                return None, f"花窗不可预约：{reason}"

            migration_svc = service_for("migration")
            values = {
                "出发蜂场": f"{colony.get('蜂种品系', '蜂群')} 装车点转出",
                "目标蜜源": window.get("蜜源植物"),
                "转运日期": day.isoformat(),
                "运输车辆": transport,
                "关联蜂场": apiary_id,
                "关联蜂群": colony_id,
                "关联花窗": window_id,
                "关联候补": receipt_id,
                "班次": shift,
                "负责人": operator,
                "备注说明": remark,
            }
            entry, errors = migration_svc.create_entry(values)
            if entry is None:
                return None, "；".join(errors)

            # 锁内执行排定；车次已满会在 validate_action 被拒绝，随后清理草稿。
            planned, message = migration_svc.run_action(int(entry["id"]), "排定转场")
            if planned is None:
                rows = store.rows(self.MODULE)
                store.rows("migration").remove(entry)
                return None, message

            if receipt is not None:
                receipt["status"] = "已排定"
                receipt["pending"] = False
                receipt["关联转场计划"] = planned["id"]
            return planned, f"排定转场成功，花窗 {window_id} 车次已占用"
