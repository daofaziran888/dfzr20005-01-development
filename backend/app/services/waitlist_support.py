"""转场候补共享领域逻辑：花窗可预约判定、车次占用与排定并发锁。

转场花窗（migration_window）把"指定蜂场 + 蜜源植物 + 花期 + 车次容量"绑定在一起，
候补回执（migration_waitlist）和转场计划（migration）都围绕花窗办理。
车次占用只按状态为「已确认/已发车」的转场计划实时计算，撤回的计划自动让倒车次。
"""
from __future__ import annotations

import threading
from datetime import date, datetime
from typing import Any

from app.store import store

# 排定转场与候补排定都在同一把锁内办理，后端据此识别同班次的并发请求：
# 同一时刻只允许一个请求完成车次占用判断，最后一个车次不会被两张计划同时拿到。
SCHEDULE_LOCK = threading.RLock()

# 仍在占用花窗车次的转场计划状态：已确认=待发，已发车=在途/已发，都继续核对原花窗。
OCCUPYING_STATUSES = ("已确认", "已发车")
# 待发（尚未装车发车）状态，只有待发计划可以撤回并让回车次。
PENDING_DEPART_STATUSES = ("已确认",)


def parse_day(value: Any) -> date | None:
    """把 'YYYY-MM-DD' 字符串或 date 解析成 date，无法解析返回 None。"""
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def floral_covers(floral: dict[str, Any], day: date) -> bool:
    """花期记录是否覆盖指定日期：开花始日 ≤ 当日 ≤ 盛花日期。"""
    start = parse_day(floral.get("开花始日"))
    peak = parse_day(floral.get("盛花日期"))
    if start is None or peak is None:
        return False
    return start <= day <= peak


def window_bookability(window: dict[str, Any], day: date) -> tuple[bool, str]:
    """判断花窗在指定日期是否可预约。

    只把「指定蜂场已确认、且花期覆盖计划转运日期」的花窗算进候补：
    - 花窗本身须已确认；
    - 关联蜂场须已确认；
    - 关联花期须已确认、属于同一蜂场与同一蜜源植物，并覆盖当日。
    """
    if window.get("status") != "已确认":
        return False, f"花窗当前状态为「{window.get('status')}」，未开放预约"

    try:
        apiary_id = int(window.get("关联蜂场"))
    except (ValueError, TypeError):
        return False, "花窗未指定有效蜂场"

    apiary = store.find("apiary_site", apiary_id)
    if apiary is None or apiary.get("status") != "已确认":
        return False, f"蜂场 {apiary_id} 未确认，花窗暂不可预约"

    floral_id = window.get("关联花期")
    floral = None
    if floral_id is not None:
        try:
            floral = store.find("floral_period", int(floral_id))
        except (ValueError, TypeError):
            floral = None
    if floral is None:
        return False, "花窗缺少关联花期记录"
    if floral.get("status") != "已确认":
        return False, f"花期记录 {floral_id} 尚未确认，不计入候补"
    if int(floral.get("关联蜂场", 0)) != apiary_id:
        return False, "花期记录不属于花窗指定蜂场"
    if str(floral.get("蜜源植物", "")) != str(window.get("蜜源植物", "")):
        return False, "花期蜜源植物与花窗不一致"
    if not floral_covers(floral, day):
        return False, (
            f"花期 {floral.get('开花始日')}~{floral.get('盛花日期')} "
            f"不覆盖计划转运日期 {day.isoformat()}"
        )
    return True, ""


def window_capacity(window: dict[str, Any]) -> int:
    try:
        return max(int(window.get("车次容量", 0)), 0)
    except (ValueError, TypeError):
        return 0


def occupying_plans(window_id: int) -> list[dict[str, Any]]:
    """占用该花窗车次的转场计划（待发 + 已发车）。"""
    return [
        row for row in store.rows("migration")
        if row.get("关联花窗") == window_id and row.get("status") in OCCUPYING_STATUSES
    ]


def window_occupancy(window_id: int) -> dict[str, Any]:
    """汇总花窗车次占用：待发计划、已发车计划与剩余车次。"""
    plans = occupying_plans(window_id)
    pending = [row for row in plans if row.get("status") == "已确认"]
    departed = [row for row in plans if row.get("status") == "已发车"]
    return {
        "occupied": len(plans),
        "pending": pending,
        "departed": departed,
    }


def remaining_slots(window: dict[str, Any]) -> int:
    return max(window_capacity(window) - window_occupancy(int(window["id"]))["occupied"], 0)


def window_summary(window: dict[str, Any], day: date) -> dict[str, Any]:
    """组装候补视图里单个花窗的展示数据。"""
    occupancy = window_occupancy(int(window["id"]))
    bookable, reason = window_bookability(window, day)
    floral = None
    floral_id = window.get("关联花期")
    if floral_id is not None:
        floral = store.find("floral_period", int(floral_id))
    apiary = store.find("apiary_site", int(window.get("关联蜂场", 0)))
    receipts = [
        row for row in store.rows("migration_waitlist")
        if row.get("关联花窗") == window["id"] and row.get("status") != "已撤回"
    ]
    return {
        "window_id": window["id"],
        "status": window.get("status"),
        "apiary_id": window.get("关联蜂场"),
        "apiary_name": apiary.get("地理位置") if apiary else "",
        "蜜源植物": window.get("蜜源植物"),
        "计划日期": window.get("计划日期"),
        "班次": window.get("班次"),
        "floral_id": floral_id,
        "开花始日": floral.get("开花始日") if floral else "",
        "盛花日期": floral.get("盛花日期") if floral else "",
        "车次容量": window_capacity(window),
        "occupied": occupancy["occupied"],
        "remaining": remaining_slots(window),
        "bookable": bookable,
        "reason": reason,
        "pending_plans": occupancy["pending"],
        "departed_plans": occupancy["departed"],
        "waitlist": receipts,
    }
