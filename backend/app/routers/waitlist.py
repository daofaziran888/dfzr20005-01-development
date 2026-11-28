"""转场候补专用路由：候补视图聚合与带候补排定转场。

通用资源接口（登记/动作/列表）仍走 resource 路由；这里只放候补场景的聚合接口。
本路由必须在 resource 之前注册，避免固定路径被 /api/{module} 动态匹配抢先。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.migration_waitlist import MigrationWaitlistService
from app.services.waitlist_support import parse_day

router = APIRouter(prefix="/api/migration_waitlist", tags=["转场候补"])

waitlist_service = MigrationWaitlistService()


class SchedulePayload(BaseModel):
    receipt_id: int | None = None
    window_id: int
    colony_id: int
    plan_date: str
    shift: str = Field(default="")
    transport: str = Field(default="")
    operator: str = Field(default="")
    remark: str | None = None


@router.get("/board")
def waitlist_board(
    date_str: str | None = Query(default=None, alias="date"),
) -> dict[str, Any]:
    """候补视图：列出指定日期可预约花窗，按蜂场展示余下的车次。"""
    day = parse_day(date_str) or date.today()
    return waitlist_service.board(day)


@router.post("/schedule", response_model=ActionResult)
def schedule_with_waitlist(payload: SchedulePayload) -> ActionResult:
    """带着候补回执与花窗选择办理排定转场，后端识别同班次并发办理。"""
    entry, message = waitlist_service.schedule_with_receipt(
        receipt_id=payload.receipt_id,
        window_id=payload.window_id,
        colony_id=payload.colony_id,
        plan_date=payload.plan_date,
        shift=payload.shift,
        transport=payload.transport,
        operator=payload.operator,
        remark=payload.remark or "",
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)
