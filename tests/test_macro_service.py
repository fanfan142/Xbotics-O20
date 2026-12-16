from __future__ import annotations

import threading

import pytest

from xbotics_o20.macro_service import MacroService, MacroStep


def test_macro_execute_runs_steps_in_order_with_repeat() -> None:
    service = MacroService()
    service.add_step(MacroStep("wave_left", "preset", "挥左手", repeat=2))
    service.add_step(MacroStep("reset", "preset", "回到初始"))
    calls: list[str] = []

    def runner(step: MacroStep) -> tuple[bool, str]:
        calls.append(step.action_name)
        return True, "ok"

    assert service.execute(runner) == (True, "宏执行完成")
    assert calls == ["wave_left", "wave_left", "reset"]


def test_macro_execute_handles_empty_queue_failure_and_stop_event() -> None:
    service = MacroService()
    assert service.execute(lambda _step: (True, "ok")) == (False, "宏队列为空")

    service.add_step(MacroStep("first", "preset", "一"))
    service.add_step(MacroStep("second", "preset", "二"))
    calls: list[str] = []

    def failing_runner(step: MacroStep) -> tuple[bool, str]:
        calls.append(step.action_name)
        return (False, "失败") if step.action_name == "first" else (True, "ok")

    assert service.execute(failing_runner) == (False, "失败")
    assert calls == ["first"]

    stop_event = threading.Event()
    stop_event.set()
    assert service.execute(lambda _step: (True, "ok"), stop_event) == (False, "宏执行已停止")


def test_macro_execute_iterates_snapshot_when_steps_change_during_run() -> None:
    service = MacroService()
    service.add_step(MacroStep("first", "preset", "一"))
    calls: list[str] = []

    def runner(step: MacroStep) -> tuple[bool, str]:
        calls.append(step.action_name)
        if step.action_name == "first":
            service.add_step(MacroStep("late", "preset", "后加"))
        return True, "ok"

    assert service.execute(runner) == (True, "宏执行完成")
    assert calls == ["first"]
    assert [step.action_name for step in service.steps] == ["first", "late"]


def test_macro_rejects_non_positive_repeat() -> None:
    service = MacroService()

    with pytest.raises(ValueError):
        service.add_step(MacroStep("bad", "preset", "坏", repeat=0))
    assert service.steps == []
