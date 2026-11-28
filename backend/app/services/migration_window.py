"""转场花窗领域服务：花窗把蜂场、蜜源、已确认花期和车次容量绑定为可预约单元。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class MigrationWindowService(BaseModuleService):
    MODULE = "migration_window"
    ENTITY = "转场花窗"
    OPERATION_TERM = "开放花窗"
    LIST_FIELDS = [
        "蜜源植物", "计划日期", "班次", "车次容量", "关联蜂场", "关联花期",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["蜜源植物", "计划日期", "班次", "车次容量", "关联蜂场", "关联花期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"开放花窗": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        try:
            capacity = int(values.get("车次容量"))
            if capacity <= 0:
                return False, "车次容量必须为正整数"
        except (ValueError, TypeError):
            return False, f"车次容量无效：{values.get('车次容量')}"

        try:
            apiary_id = int(values.get("关联蜂场"))
        except (ValueError, TypeError):
            return False, f"关联蜂场 ID 无效：{values.get('关联蜂场')}"
        if not store.exists("apiary_site", apiary_id):
            return False, f"关联蜂场 {apiary_id} 不存在或已被撤回"

        try:
            floral_id = int(values.get("关联花期"))
        except (ValueError, TypeError):
            return False, f"关联花期 ID 无效：{values.get('关联花期')}"
        floral = store.find("floral_period", floral_id)
        if floral is None or floral.get("status") == "已撤回":
            return False, f"关联花期 {floral_id} 不存在或已被撤回"
        if int(floral.get("关联蜂场", 0)) != apiary_id:
            return False, f"花期 {floral_id} 不属于蜂场 {apiary_id}"
        if str(floral.get("蜜源植物", "")) != str(values.get("蜜源植物", "")):
            return False, "花窗蜜源植物与花期记录不一致"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "开放花窗":
            if not store.exists_confirmed("apiary_site", int(entry["关联蜂场"])):
                return False, f"关联蜂场 {entry['关联蜂场']} 未确认，请先确认蜂场"
            floral = store.find("floral_period", int(entry["关联花期"]))
            if floral is None or floral.get("status") != "已确认":
                return False, f"关联花期 {entry['关联花期']} 未确认，请先确认花期"
        return True, ""
