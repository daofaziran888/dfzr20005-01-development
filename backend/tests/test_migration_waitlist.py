"""转场候补端到端场景测试。

业务叙事：
同一种蜜源（荆条）在甲、乙两场都有花窗；甲场只剩一个车次。两位调度员各持一张
甲场候补回执，在最后一班开始装车前同时提交排定：只能有一张计划抢到甲场车次，
另一单回候补改约乙场（乙场花期恰好提前到同一天）。随后撤回甲场尚未发车的计划，
车次让回候补；已发车计划不能撤回，并继续核对原花窗。
"""
from __future__ import annotations

import threading
from datetime import date, timedelta

import pytest

from app.services import service_for
from app.services.waitlist_support import SCHEDULE_LOCK
from app.store import store

DEMO_DAY = (date.today() + timedelta(days=15)).strftime("%Y-%m-%d")
# 甲场花窗（容量 1）与乙场花窗（容量 2）
JIA_WINDOW = 1
YI_WINDOW = 2
# 甲场两张已确认候补回执（蜂群1、蜂群2）
RECEIPT_A = 1
RECEIPT_B = 2


@pytest.fixture
def clean_occupancy():
    """每个用例前清掉演示花窗上由测试产生的占用计划，并重置候补回执状态。"""
    migration_rows = store.rows("migration")
    for row in list(migration_rows):
        if row.get("关联花窗") in (JIA_WINDOW, YI_WINDOW):
            migration_rows.remove(row)
    for receipt_id in (RECEIPT_A, RECEIPT_B):
        receipt = store.find("migration_waitlist", receipt_id)
        if receipt is not None:
            receipt["status"] = "已确认"
            receipt["pending"] = True
            receipt.pop("关联转场计划", None)
    yield


class TestWaitlistBoard:
    def test_board_only_includes_confirmed_apiary_and_covering_floral(self, clean_occupancy):
        """只把指定蜂场已确认且覆盖计划转运日期的花期算进候补。"""
        svc = service_for("migration_waitlist")
        board = svc.board(date.fromisoformat(DEMO_DAY))

        by_window = {w["window_id"]: w for group in board["groups"] for w in group["windows"]}

        # 甲场、乙场荆条花窗可预约
        assert by_window[JIA_WINDOW]["bookable"] is True
        assert by_window[YI_WINDOW]["bookable"] is True

        # 关联草稿花期的花窗不可预约
        assert by_window[3]["bookable"] is False
        assert "尚未确认" in by_window[3]["reason"]
        # 花期不覆盖计划转运日期的花窗不可预约
        assert by_window[4]["bookable"] is False
        assert "不覆盖计划转运日期" in by_window[4]["reason"]
        # 草稿花窗不开放
        assert by_window[5]["bookable"] is False

    def test_board_groups_by_apiary_with_remaining_slots(self, clean_occupancy):
        """候补视图按具体蜂场展示余下的车次。"""
        svc = service_for("migration_waitlist")
        board = svc.board(date.fromisoformat(DEMO_DAY))

        apiary_ids = {group["apiary_id"] for group in board["groups"]}
        assert apiary_ids == {1, 2}

        jia_group = next(group for group in board["groups"] if group["apiary_id"] == 1)
        jia_window = next(w for w in jia_group["windows"] if w["window_id"] == JIA_WINDOW)
        assert jia_window["车次容量"] == 1
        assert jia_window["remaining"] == 1
        assert len(jia_window["waitlist"]) == 2  # 两张甲场候补回执

    def test_waitlist_receipt_does_not_occupy_slot(self, clean_occupancy):
        """拿到候补回执但未排定，不占用车次。"""
        svc = service_for("migration_waitlist")
        board = svc.board(date.fromisoformat(DEMO_DAY))
        jia = next(
            w for group in board["groups"] if group["apiary_id"] == 1
            for w in group["windows"] if w["window_id"] == JIA_WINDOW
        )
        assert jia["occupied"] == 0
        assert jia["remaining"] == 1


class TestConcurrentScheduling:
    def test_last_slot_goes_to_only_one_plan_under_concurrency(self, clean_occupancy):
        """同班次并发办理：甲场最后一个车次最多被一张待发转场计划占用。"""
        svc = service_for("migration_waitlist")
        barrier = threading.Barrier(2)
        outcomes: list[tuple[str, dict | None, str]] = []
        outcomes_lock = threading.Lock()

        def worker(label: str, receipt_id: int, colony_id: int) -> None:
            barrier.wait()  # 两个线程同时冲过屏障，最大化同班次并发
            plan, message = svc.schedule_with_receipt(
                receipt_id=receipt_id,
                window_id=JIA_WINDOW,
                colony_id=colony_id,
                plan_date=DEMO_DAY,
                shift="晚班",
                operator=f"调度员-{label}",
            )
            with outcomes_lock:
                outcomes.append((label, plan, message))

        t1 = threading.Thread(target=worker, args=("周敏", RECEIPT_A, 1))
        t2 = threading.Thread(target=worker, args=("吴迪", RECEIPT_B, 2))
        t1.start(); t2.start()
        t1.join(); t2.join()

        winners = [item for item in outcomes if item[1] is not None]
        losers = [item for item in outcomes if item[1] is None]
        assert len(winners) == 1, f"必须恰好一张计划抢到车次，实际：{outcomes}"
        assert len(losers) == 1
        assert "车次已约满" in losers[0][2]

        # 甲场花窗只剩 0 个车次，且占用者就是胜出计划
        board = svc.board(date.fromisoformat(DEMO_DAY))
        jia = next(
            w for group in board["groups"] if group["apiary_id"] == 1
            for w in group["windows"] if w["window_id"] == JIA_WINDOW
        )
        assert jia["remaining"] == 0
        assert jia["occupied"] == 1
        assert len(jia["pending_plans"]) == 1
        assert jia["pending_plans"][0]["id"] == winners[0][1]["id"]

        # 胜出者的候补回执转为已排定，失败者的回执仍是已确认（可回候补另订）
        winner_receipt = store.find("migration_waitlist", winners[0][1]["关联候补"])
        loser_receipt_id = RECEIPT_B if winner_receipt["id"] == RECEIPT_A else RECEIPT_A
        loser_receipt = store.find("migration_waitlist", loser_receipt_id)
        assert winner_receipt["status"] == "已排定"
        assert loser_receipt["status"] == "已确认"

    def test_losing_dispatcher_can_book_yi_window_same_day(self, clean_occupancy):
        """没抢到甲场车次的调度员可以回候补另订乙场（花期提前到同一天）。"""
        svc = service_for("migration_waitlist")

        # 第一张单排进甲场
        plan_a, msg_a = svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班", operator="调度员-周敏",
        )
        assert plan_a is not None, msg_a

        # 第二张单再抢甲场必然失败
        plan_b, msg_b = svc.schedule_with_receipt(
            receipt_id=RECEIPT_B, window_id=JIA_WINDOW, colony_id=2,
            plan_date=DEMO_DAY, shift="晚班", operator="调度员-吴迪",
        )
        assert plan_b is None
        assert "车次已约满" in msg_b

        # 改约乙场花窗（蜂群2属于甲场蜂场1，跨场转场正是转场场景，故直接按花窗建计划）
        plan_yi, msg_yi = svc.schedule_with_receipt(
            receipt_id=None, window_id=YI_WINDOW, colony_id=2,
            plan_date=DEMO_DAY, shift="晚班", operator="调度员-吴迪",
            remark="甲场未排进，改约提前开花的乙场",
        )
        assert plan_yi is not None, msg_yi
        assert plan_yi["关联花窗"] == YI_WINDOW
        assert plan_yi["status"] == "已确认"

        board = svc.board(date.fromisoformat(DEMO_DAY))
        yi = next(
            w for group in board["groups"] if group["apiary_id"] == 2
            for w in group["windows"] if w["window_id"] == YI_WINDOW
        )
        assert yi["remaining"] == 1  # 容量 2，占用 1

    def test_schedule_rejects_duplicate_receipt(self, clean_occupancy):
        """同一张候补回执不能重复占用车次。"""
        svc = service_for("migration_waitlist")
        plan, msg = svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班",
        )
        assert plan is not None
        again, again_msg = svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班",
        )
        assert again is None
        assert "已排定" in again_msg


class TestReleaseAndDeparture:
    def test_cancel_pending_plan_releases_slot_back_to_waitlist(self, clean_occupancy):
        """撤掉甲场尚未发车的计划，候补重新打开、空出车次数。"""
        waitlist_svc = service_for("migration_waitlist")
        migration_svc = service_for("migration")

        plan, _ = waitlist_svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班",
        )
        assert plan is not None
        board = waitlist_svc.board(date.fromisoformat(DEMO_DAY))
        jia = next(
            w for group in board["groups"] if group["apiary_id"] == 1
            for w in group["windows"] if w["window_id"] == JIA_WINDOW
        )
        assert jia["remaining"] == 0

        # 撤回待发计划
        withdrawn, message = migration_svc.run_action(plan["id"], "撤回记录")
        assert withdrawn is not None
        assert withdrawn["status"] == "已撤回"

        board = waitlist_svc.board(date.fromisoformat(DEMO_DAY))
        jia = next(
            w for group in board["groups"] if group["apiary_id"] == 1
            for w in group["windows"] if w["window_id"] == JIA_WINDOW
        )
        assert jia["remaining"] == 1
        assert jia["occupied"] == 0

        # 车次让回后，第二张候补回执可以排进甲场
        plan_b, msg_b = waitlist_svc.schedule_with_receipt(
            receipt_id=RECEIPT_B, window_id=JIA_WINDOW, colony_id=2,
            plan_date=DEMO_DAY, shift="晚班",
        )
        assert plan_b is not None, msg_b

    def test_departed_plan_keeps_window_and_cannot_be_withdrawn(self, clean_occupancy):
        """已发车的计划继续核对原花窗，且不能撤回让倒车次。"""
        waitlist_svc = service_for("migration_waitlist")
        migration_svc = service_for("migration")

        plan, _ = waitlist_svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班",
        )
        departed, msg = migration_svc.run_action(plan["id"], "确认发车")
        assert departed is not None, msg
        assert departed["status"] == "已发车"

        # 已发车计划仍占用原花窗车次
        board = waitlist_svc.board(date.fromisoformat(DEMO_DAY))
        jia = next(
            w for group in board["groups"] if group["apiary_id"] == 1
            for w in group["windows"] if w["window_id"] == JIA_WINDOW
        )
        assert jia["remaining"] == 0
        assert len(jia["departed_plans"]) == 1
        assert jia["departed_plans"][0]["id"] == plan["id"]

        # 已发车计划不能撤回
        result, message = migration_svc.run_action(plan["id"], "撤回记录")
        assert result is None
        assert "已发车" in message

    def test_departure_blocked_when_window_no_longer_valid(self, clean_occupancy):
        """发车前继续核对原花窗：花窗被撤回则不允许发车。"""
        waitlist_svc = service_for("migration_waitlist")
        migration_svc = service_for("migration")
        window_svc = service_for("migration_window")

        plan, _ = waitlist_svc.schedule_with_receipt(
            receipt_id=RECEIPT_A, window_id=JIA_WINDOW, colony_id=1,
            plan_date=DEMO_DAY, shift="晚班",
        )
        # 撤回原花窗后再尝试发车
        window_svc.run_action(JIA_WINDOW, "撤回记录")
        try:
            departed, message = migration_svc.run_action(plan["id"], "确认发车")
            assert departed is None
            assert "已撤回" in message and "花窗" in message
        finally:
            # 还原花窗状态，避免污染其他用例
            window = store.find("migration_window", JIA_WINDOW)
            window["status"] = "已确认"
            window["pending"] = False
            window["abnormal"] = False


class TestScheduleLock:
    def test_schedule_lock_is_reentrant(self):
        """排定链路在同一把可重入锁内完成校验与占用。"""
        assert SCHEDULE_LOCK.acquire(blocking=False)
        try:
            assert SCHEDULE_LOCK.acquire(blocking=False)
            SCHEDULE_LOCK.release()
        finally:
            SCHEDULE_LOCK.release()
