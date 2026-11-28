"""转场调度领域服务：转场计划必须引用已确认的蜂场和蜂群，并检查目标花期记录确保蜜源可用。

排定转场（待发）与确认发车均在 SCHEDULE_LOCK 内办理：同班次并发请求被串行处理，
最后一个车次最多被一张待发转场计划占用。撤回待发计划会自动让回车次给候补。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.waitlist_support import (
    OCCUPYING_STATUSES,
    SCHEDULE_LOCK,
    window_bookability,
    window_capacity,
    window_occupancy,
)
from app.store import store
import datetime as _dt


class MigrationService(BaseModuleService):
    MODULE = "migration"
    ENTITY = "转场计划"
    OPERATION_TERM = "排定转场"
    LIST_FIELDS = ["出发蜂场", "目标蜜源", "转运日期", "运输车辆", "关联蜂场", "关联蜂群", "关联花窗", "关联候补", "班次", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["出发蜂场", "目标蜜源", "转运日期", "关联蜂场", "关联蜂群"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已发车", "已撤回"]
    ACTION_RULES = {"排定转场": "已确认", "提交确认": "待确认", "确认发车": "已发车", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        apiary_id = values.get("关联蜂场")
        colony_id = values.get("关联蜂群")

        if apiary_id is not None:
            try:
                aid = int(apiary_id)
            except (ValueError, TypeError):
                return False, f"关联蜂场 ID 无效：{apiary_id}"
            if not store.exists("apiary_site", aid):
                return False, f"关联蜂场 {aid} 不存在或已被撤回"

        if colony_id is not None:
            try:
                cid = int(colony_id)
            except (ValueError, TypeError):
                return False, f"关联蜂群 ID 无效：{colony_id}"
            if not store.exists("colony", cid):
                return False, f"关联蜂群 {cid} 不存在或已被撤回"

            # 蜂群的关联蜂场必须与转场计划的关联蜂场一致；
            # 但带花窗的计划表示跨场转场（关联蜂场=花窗所在目标蜂场），
            # 蜂群可来自其他已确认蜂场，故仅对无花窗的传统计划保留一致性校验。
            colony_entry = store.find("colony", cid)
            if colony_entry and apiary_id is not None and not values.get("关联花窗"):
                colony_apiary = str(colony_entry.get("关联蜂场", ""))
                if colony_apiary != str(apiary_id):
                    return False, f"蜂群 {cid} 不属于蜂场 {apiary_id}（蜂群关联蜂场为 {colony_apiary}）"

        ok, msg = self._validate_window_reference(values)
        if not ok:
            return False, msg
        return True, ""

    def _validate_window_reference(self, values: dict[str, Any]) -> tuple[bool, str]:
        """花窗若被引用，必须与计划的蜂场、蜜源、转运日期一致。"""
        window_id = values.get("关联花窗")
        if window_id in (None, ""):
            return True, ""
        try:
            wid = int(window_id)
        except (ValueError, TypeError):
            return False, f"关联花窗 ID 无效：{window_id}"
        window = store.find("migration_window", wid)
        if window is None:
            return False, f"关联花窗 {wid} 不存在"
        if int(window.get("关联蜂场", 0)) != int(values.get("关联蜂场", 0)):
            return False, f"花窗 {wid} 不属于目标蜂场 {values.get('关联蜂场')}"
        if str(window.get("蜜源植物", "")) != str(values.get("目标蜜源", "")):
            return False, "花窗蜜源植物与转场目标蜜源不一致"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action in ("排定转场", "确认发车"):
            apiary_id = entry.get("关联蜂场")
            colony_id = entry.get("关联蜂群")

            if apiary_id is not None:
                try:
                    aid = int(apiary_id)
                except (ValueError, TypeError):
                    return False, f"关联蜂场 ID 无效：{apiary_id}"
                if not store.exists_confirmed("apiary_site", aid):
                    return False, f"关联蜂场 {aid} 未确认，请先确认蜂场"

            if colony_id is not None:
                try:
                    cid = int(colony_id)
                except (ValueError, TypeError):
                    return False, f"关联蜂群 ID 无效：{colony_id}"
                if not store.exists_confirmed("colony", cid):
                    return False, f"关联蜂群 {cid} 未确认，请先确认蜂群"

            ok, msg = self._check_floral_or_window(entry)
            if not ok:
                return False, msg

            if action == "排定转场":
                ok, msg = self._check_slot_available(entry)
                if not ok:
                    return False, msg
            else:
                # 已确认（待发）的计划才能确认发车，且继续核对原花窗。
                if entry.get("status") != "已确认":
                    return False, f"当前状态「{entry.get('status')}」不能确认发车，请先排定转场"
                ok, msg = self._check_window_still_valid(entry)
                if not ok:
                    return False, msg
        return True, ""

    def _check_floral_or_window(self, entry: dict[str, Any]) -> tuple[bool, str]:
        """带花窗的计划按花窗规则核对；无花窗的老数据沿用目标蜜源花期检查。"""
        window_id = entry.get("关联花窗")
        if window_id in (None, ""):
            target = entry.get("目标蜜源", "")
            if target:
                floral_records = store.find_by_field("floral_period", "蜜源植物", target)
                active_floral = [r for r in floral_records if r.get("status") == "已确认"]
                if not active_floral:
                    return False, f"目标蜜源「{target}」暂无已确认的花期记录，建议先建立花期监测数据"
            return True, ""

        window = store.find("migration_window", int(window_id))
        if window is None:
            return False, f"关联花窗 {window_id} 不存在，无法排定"
        day = _dt.datetime.strptime(str(entry["转运日期"]), "%Y-%m-%d").date()
        bookable, reason = window_bookability(window, day)
        if not bookable:
            return False, f"花窗不可预约：{reason}"
        return True, ""

    def _check_window_still_valid(self, entry: dict[str, Any]) -> tuple[bool, str]:
        """发车前继续核对原花窗：花窗被撤回或花期失效时拦截。"""
        window_id = entry.get("关联花窗")
        if window_id in (None, ""):
            return True, ""
        window = store.find("migration_window", int(window_id))
        if window is None:
            return False, f"原花窗 {window_id} 已不存在，无法核对"
        day = _dt.datetime.strptime(str(entry["转运日期"]), "%Y-%m-%d").date()
        bookable, reason = window_bookability(window, day)
        if not bookable:
            return False, f"原花窗核对未通过：{reason}"
        return True, ""

    def _check_slot_available(self, entry: dict[str, Any]) -> tuple[bool, str]:
        """最后一个车次最多被一张待发/已发车计划占用。"""
        window_id = entry.get("关联花窗")
        if window_id in (None, ""):
            return True, ""
        window = store.find("migration_window", int(window_id))
        if window is None:
            return False, f"关联花窗 {window_id} 不存在"
        occupancy = window_occupancy(int(window_id))
        # 重放同一计划（幂等场景）不计入自身占用。
        current = sum(1 for row in occupancy["pending"] + occupancy["departed"]
                      if int(row.get("id", 0)) == int(entry.get("id", 0)))
        used = occupancy["occupied"] - current
        if used >= window_capacity(window):
            return False, (
                f"蜂场「{window.get('蜜源植物')}」花窗 {window_id} 车次已约满"
                f"（容量 {window_capacity(window)} 车次），可回候补另订其他蜂场花窗"
            )
        return True, ""

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 排定与发车动作持同一把锁，后端能识别同班次并发办理，串行决定车次归属。
        if action in ("排定转场", "确认发车"):
            with SCHEDULE_LOCK:
                result = super().run_action(entry_id, action)
        elif action == "撤回记录":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            # 已发车的计划不能撤回；只有待发计划撤回，车次才让回候补。
            if entry.get("status") == "已发车":
                return None, "已发车计划不能撤回，需继续核对原花窗执行转运"
            result = super().run_action(entry_id, action)
        else:
            result = super().run_action(entry_id, action)

        # 已发车计划已在途，不再算作待处理项，但仍占用原花窗车次。
        entry, message = result
        if entry is not None and entry.get("status") == "已发车":
            entry["pending"] = False
        return entry, message
