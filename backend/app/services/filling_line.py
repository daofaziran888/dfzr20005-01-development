"""灌装产线领域服务：承接调配后的蜂蜜进行灌装，上游调配批次必须已确认；灌装批次是标签审核和质量检测的前置输入。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class FillingLineService(BaseModuleService):
    MODULE = "filling_line"
    ENTITY = "灌装批次"
    OPERATION_TERM = "确认灌装"
    LIST_FIELDS = ["瓶型规格", "灌装量", "封口方式", "喷码信息", "关联调配批次", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["瓶型规格", "灌装量", "封口方式", "关联调配批次"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认灌装": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        blend_id = values.get("关联调配批次")
        if blend_id is not None:
            try:
                bid = int(blend_id)
            except (ValueError, TypeError):
                return False, f"关联调配批次 ID 无效：{blend_id}"
            if not store.exists("blending_honey", bid):
                return False, f"关联调配批次 {bid} 不存在或已被撤回"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "确认灌装":
            blend_id = entry.get("关联调配批次")
            if blend_id is not None:
                try:
                    bid = int(blend_id)
                except (ValueError, TypeError):
                    return False, f"关联调配批次 ID 无效：{blend_id}"
                if not store.exists_confirmed("blending_honey", bid):
                    return False, f"关联调配批次 {bid} 未确认，请先确认调配批次后再灌装"
        return True, ""