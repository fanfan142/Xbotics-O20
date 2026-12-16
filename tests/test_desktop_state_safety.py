from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication

    from xbotics_o20 import desktop_console
    from xbotics_o20.backends import O20DeviceState
    from xbotics_o20.desktop_console import ActionTask, MainWindow
    from xbotics_o20.joints import HOME_POSITIONS
except Exception as exc:  # pragma: no cover - depends on the local Qt runtime
    pytestmark = pytest.mark.skip(reason=f"PySide6 desktop runtime unavailable: {exc}")


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _drain_events_until(predicate, timeout_s: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout_s
    app = _app()
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


def _state(value: float, *, connected: bool = True, error: str = "") -> O20DeviceState:
    positions = list(HOME_POSITIONS)
    positions[5] = value
    return O20DeviceState(
        connected=connected,
        side="left",
        backend="direct",
        positions=positions,
        public20=list(range(20)),
        current_ma=[0.0] * 16,
        temperature_c=[30.0] * 16,
        fault_status=[0] * 16,
        error=error,
    )


class ReadBackend:
    def __init__(
        self,
        result: O20DeviceState | Exception,
        *,
        started: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> None:
        self.is_connected = True
        self._result = result
        self._started = started
        self._release = release
        self._io_lock = threading.RLock()

    def get_state(self) -> O20DeviceState:
        with self._io_lock:
            if self._started is not None:
                self._started.set()
            if self._release is not None:
                self._release.wait(2.0)
            if isinstance(self._result, Exception):
                raise self._result
            return self._result

    def disconnect(self) -> None:
        with self._io_lock:
            self.is_connected = False


def test_stale_state_read_cannot_overwrite_reconnected_backend(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    old_started = threading.Event()
    old_release = threading.Event()
    old_backend = ReadBackend(_state(11), started=old_started, release=old_release)
    new_backend = ReadBackend(_state(77))

    window._backend = old_backend
    window._refresh_state()
    assert old_started.wait(1.0)

    started_at = time.monotonic()
    assert window._disconnect_backend(log=False) is False
    assert time.monotonic() - started_at < 0.15
    assert window._disconnect_task is not None
    assert window._backend is None

    old_release.set()
    assert _drain_events_until(lambda: window._disconnect_task is None)
    window._backend = new_backend
    window._refresh_state()

    assert _drain_events_until(lambda: window._latest_state is not None and window._latest_state.positions[5] == 77)
    assert _drain_events_until(lambda: not window._state_tasks)
    assert window._latest_state.positions[5] == 77
    window.close()
    window.deleteLater()


@pytest.mark.parametrize(
    ("result", "expected_status"),
    [
        (_state(20, connected=False, error="link lost"), "连接已断开"),
        (RuntimeError("read failed"), "状态读取失败"),
    ],
)
def test_unavailable_state_clears_safety_cache_and_disarms_live_control(
    tmp_path, result, expected_status
) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = ReadBackend(result)
    window._backend = backend
    window._latest_state = _state(10)
    window._manual_live_check.setChecked(True)

    window._refresh_state()

    assert _drain_events_until(lambda: window._state_task is None)
    assert window._latest_state is None
    assert window._manual_live_check.isChecked() is False
    assert window._control_source == "idle"
    assert expected_status in (window._backend_status.toolTip() + window._info_panel._status.text())
    if isinstance(result, O20DeviceState):
        assert window._connect_btn.text() == "连接"
        assert window._connect_btn.isEnabled() is True
        assert "#ef4444" in window._status_dot.styleSheet()
    window.close()
    window.deleteLater()


def test_manual_live_and_teleop_switch_control_source_in_both_directions(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")

    window._teleop_check.setChecked(True)
    window._manual_live_check.setChecked(True)
    assert window._teleop_check.isChecked() is False
    assert window._manual_live_check.isChecked() is True
    assert window._control_source == "manual_live"

    window._teleop_check.setChecked(True)
    assert window._manual_live_check.isChecked() is False
    assert window._teleop_check.isChecked() is True
    assert window._control_source == "teleop"
    window.close()
    window.deleteLater()


def test_connect_task_reference_is_retained_until_qthread_finished(tmp_path, monkeypatch) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    release = threading.Event()

    class PausingConnectTask(desktop_console.ConnectTask):
        def run(self) -> None:
            self.finished_result.emit(False, "expected")
            release.wait(2.0)

    backend = ReadBackend(_state(0))
    monkeypatch.setattr(desktop_console, "ConnectTask", PausingConnectTask)
    monkeypatch.setattr(desktop_console, "build_backend", lambda _config: backend)

    window._connect_backend()
    task = window._connect_task
    assert task is not None
    assert _drain_events_until(lambda: "expected" in window._info_panel._status.text())
    assert task.isRunning()
    assert window._connect_task is task

    release.set()
    assert _drain_events_until(lambda: window._connect_task is None)
    window.close()
    window.deleteLater()


def test_action_task_reference_is_retained_until_qthread_finished(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    release = threading.Event()

    class PausingActionTask(ActionTask):
        def run(self) -> None:
            self.finished_text.emit("done")
            release.wait(2.0)

    task = PausingActionTask(lambda _progress, _frame: "unused")
    window._action_task = task
    window._set_control_source("action", "预设手势")
    task.finished_text.connect(lambda text, task=task: window._on_action_done(task, text))
    task.failed.connect(lambda text, task=task: window._on_action_failed(task, text))
    task.finished.connect(lambda task=task: window._cleanup_action_task(task))
    task.start()

    assert _drain_events_until(lambda: window._control_source == "idle")
    assert task.isRunning()
    assert window._action_task is task

    release.set()
    assert _drain_events_until(lambda: window._action_task is None)
    window.close()
    window.deleteLater()


def test_action_frame_updates_step_limit_reference_before_state_refresh(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    task = object()
    window._action_task = task
    window._last_sent_positions = _pose(0)

    window._on_action_frame(task, _pose(90))
    limited = window._step_limited_positions(_pose(0), "手动发送")

    assert window._last_sent_positions[5] == 90
    assert limited[5] == 45
    window._action_task = None
    window.close()
    window.deleteLater()


class ControllableCameraThread:
    def __init__(self) -> None:
        self.running = True
        self.stop_calls = 0
        self.error = ""

    def stop(self) -> None:
        self.stop_calls += 1

    def quit(self) -> None:
        pass

    def wait(self, _wait_ms: int) -> bool:
        return not self.running

    def isRunning(self) -> bool:
        return self.running


class CloseEvent:
    def __init__(self) -> None:
        self.accepted = False
        self.ignored = False

    def accept(self) -> None:
        self.accepted = True

    def ignore(self) -> None:
        self.ignored = True


def test_camera_stop_timeout_retains_thread_and_close_can_be_retried(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    thread = ControllableCameraThread()
    service = SimpleNamespace(is_running=True, last_error="", stop=lambda: None)
    window._camera_thread = thread
    window._camera_service = service

    first = CloseEvent()
    window.closeEvent(first)
    assert first.ignored is True
    assert first.accepted is False
    assert window._camera_thread is thread
    assert window._camera_service is service

    thread.running = False
    second = CloseEvent()
    window.closeEvent(second)
    assert second.accepted is True
    assert window._camera_thread is None
    assert window._camera_service is None
    window.deleteLater()


class BlockingCameraCleanupService:
    is_running = True
    last_error = ""

    def __init__(self) -> None:
        self.cleanup_started = threading.Event()
        self.cleanup_release = threading.Event()

    def read_frame(self, *, mirrored: bool = False):
        del mirrored
        return None

    def stop(self) -> None:
        self.is_running = False
        self.cleanup_started.set()
        self.cleanup_release.wait(2.0)


def test_camera_cleanup_never_blocks_gui_thread(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    service = BlockingCameraCleanupService()
    thread = desktop_console.CameraThread(service, mirrored=False)
    window._camera_service = service
    window._camera_thread = thread
    thread.finished.connect(
        lambda thread=thread, service=service: window._cleanup_camera_thread(thread, service)
    )
    thread.start()

    started_at = time.monotonic()
    assert window._stop_camera(wait_ms=20) is False
    assert time.monotonic() - started_at < 0.15
    # 摄像头线程可能在 wait_ms 之后才退出，必须继续泵 Qt 事件让 finished 槽启动清理任务。
    assert _drain_events_until(service.cleanup_started.is_set)
    assert window._camera_thread is None
    assert window._camera_stop_task is not None
    assert window._camera_service is service

    service.cleanup_release.set()
    assert _drain_events_until(lambda: window._camera_thread is None)
    window.close()
    window.deleteLater()


class BlockingCameraReadService:
    is_running = True
    last_error = ""

    def __init__(self) -> None:
        self.read_started = threading.Event()
        self.read_release = threading.Event()
        self.stop_called = threading.Event()

    def read_frame(self, *, mirrored: bool = False):
        del mirrored
        self.read_started.set()
        self.read_release.wait(2.0)
        return None

    def stop(self) -> None:
        self.is_running = False
        self.stop_called.set()
        self.read_release.set()


def test_camera_stop_keeps_blocked_read_managed_without_cross_thread_release(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    service = BlockingCameraReadService()
    thread = desktop_console.CameraThread(service, mirrored=False)
    window._camera_service = service
    window._camera_thread = thread
    thread.finished.connect(
        lambda thread=thread, service=service: window._cleanup_camera_thread(thread, service)
    )
    thread.start()
    assert service.read_started.wait(1.0)

    started_at = time.monotonic()
    window._stop_camera()
    assert time.monotonic() - started_at < 0.15
    assert service.stop_called.is_set() is False
    assert window._camera_thread is thread

    service.read_release.set()
    assert _drain_events_until(service.stop_called.is_set)
    assert _drain_events_until(
        lambda: window._camera_thread is None
        and window._camera_stop_task is None
        and window._camera_service is None
    )
    window.close()
    window.deleteLater()


def test_camera_start_never_blocks_gui_thread(tmp_path, monkeypatch) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    start_entered = threading.Event()
    start_release = threading.Event()

    class BlockingStartService:
        is_running = False
        last_error = ""

        def __init__(self, **_kwargs) -> None:
            pass

        def start(self) -> bool:
            start_entered.set()
            start_release.wait(2.0)
            self.last_error = "expected failure"
            return False

        def stop(self) -> None:
            self.is_running = False

    monkeypatch.setattr(window, "_refresh_mediapipe_status", lambda *_args: "MediaPipe 就绪")
    monkeypatch.setattr(desktop_console.camera_mod, "CameraService", BlockingStartService)

    started_at = time.monotonic()
    window._start_camera()
    assert time.monotonic() - started_at < 0.15
    assert start_entered.wait(1.0)
    assert window._camera_start_task is not None

    start_release.set()
    assert _drain_events_until(
        lambda: window._camera_start_task is None
        and window._camera_stop_task is None
        and window._camera_service is None
    )
    assert "启动失败" in window._camera_status.toolTip()
    window.close()
    window.deleteLater()


class BlockingSendBackend:
    is_connected = True

    def __init__(self) -> None:
        self.calls: list[tuple[list[float], int]] = []
        self.started = threading.Event()
        self.release = threading.Event()

    def send_positions(self, positions: list[float], *, speed: int = 60) -> bool:
        self.calls.append((list(positions), speed))
        if len(self.calls) == 1:
            self.started.set()
            self.release.wait(2.0)
        return True

    def disconnect(self) -> None:
        self.is_connected = False

    def get_state(self) -> O20DeviceState:
        positions = self.calls[-1][0] if self.calls else list(HOME_POSITIONS)
        return _state(positions[5])


def _pose(value: float) -> list[float]:
    positions = list(HOME_POSITIONS)
    positions[5] = value
    return positions


def test_manual_live_send_is_nonblocking_and_pending_value_is_latest(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._manual_live_check.setChecked(True)

    started_at = time.monotonic()
    window._on_joint_editor_changed(_pose(10))
    elapsed = time.monotonic() - started_at
    assert elapsed < 0.15
    assert backend.started.wait(1.0)

    for value in (20, 30):
        window._on_joint_editor_changed(_pose(value))

    backend.release.set()
    assert _drain_events_until(lambda: len(backend.calls) == 2)
    assert backend.calls[0][0][5] == 10
    assert backend.calls[1][0][5] == 30
    window.close()
    window.deleteLater()


def test_pending_live_target_is_limited_from_last_actual_send(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(90)
    window._last_sent_positions = _pose(90)

    first_ok, _ = window._queue_live_positions(
        "manual_live",
        "手动实时",
        _pose(180),
        speed=60,
    )
    assert first_ok is True
    assert backend.started.wait(1.0)
    second_ok, _ = window._queue_live_positions(
        "manual_live",
        "手动实时",
        _pose(0),
        speed=60,
    )
    assert second_ok is True

    backend.release.set()
    assert _drain_events_until(lambda: len(backend.calls) == 2)
    assert [call[0][5] for call in backend.calls] == [135, 90]
    window.close()
    window.deleteLater()


def test_restarted_live_mode_ignores_previous_session_completion(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._manual_live_check.setChecked(True)
    window._on_joint_editor_changed(_pose(12))
    assert backend.started.wait(1.0)
    old_generation = window._control_generation

    window._manual_live_check.setChecked(False)
    window._manual_live_check.setChecked(True)
    assert window._control_generation > old_generation
    assert window._last_sent_positions is None

    backend.release.set()
    assert _drain_events_until(
        lambda: window._live_send_thread is not None
        and window._live_send_thread.active_source is None
    )
    assert window._control_source == "manual_live"
    assert window._last_sent_positions is None
    window._manual_live_check.setChecked(False)
    window.close()
    window.deleteLater()


def test_stop_reports_in_progress_until_active_live_send_exits(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._manual_live_check.setChecked(True)
    window._on_joint_editor_changed(_pose(10))
    assert backend.started.wait(1.0)

    started_at = time.monotonic()
    assert window._request_stop(log=True) is False
    assert time.monotonic() - started_at < 0.15
    assert window._control_source == "idle"
    assert window._live_send_thread is not None
    assert window._claim_control_source("action", "预设手势") is False

    backend.release.set()
    assert _drain_events_until(lambda: window._live_send_thread is None)
    assert "发送已停止" in window._info_panel._status.text()
    assert window._request_stop(log=False) is True
    assert window._claim_control_source("action", "预设手势") is True
    window._release_control_source("action")
    window.close()
    window.deleteLater()


def test_disconnect_waits_for_active_send_without_blocking_ui(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._manual_live_check.setChecked(True)
    window._on_joint_editor_changed(_pose(10))
    assert backend.started.wait(1.0)

    started_at = time.monotonic()
    assert window._disconnect_backend(log=False) is False
    assert time.monotonic() - started_at < 0.15
    assert window._disconnect_requested is True
    assert window._backend is backend

    backend.release.set()
    assert _drain_events_until(
        lambda: window._backend is None
        and window._disconnect_task is None
        and not window._disconnect_requested
    )
    assert backend.is_connected is False
    window.close()
    window.deleteLater()


def test_teleop_send_does_not_block_ui_thread(tmp_path, monkeypatch) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._camera_service = SimpleNamespace(is_running=True, last_error="", stop=lambda: None)
    monkeypatch.setattr(
        desktop_console,
        "landmarks_to_o20_positions",
        lambda *_args, **_kwargs: desktop_console.TeleopPose(positions=_pose(12), flexions={}),
    )
    window._teleop_send_delta_spin.setValue(0.0)
    window._teleop_check.setChecked(True)

    started_at = time.monotonic()
    window._handle_teleop_frame(SimpleNamespace(landmarks=[object()] * 21, handedness="Left", gesture="Paper"))
    elapsed = time.monotonic() - started_at

    assert elapsed < 0.15
    assert backend.started.wait(1.0)
    backend.release.set()
    assert _drain_events_until(lambda: "已发送" in window._teleop_status.toolTip())
    window.close()
    window.deleteLater()


def test_teleop_repeats_stable_target_until_step_limited_pose_converges(
    tmp_path, monkeypatch
) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    backend.release.set()
    window._backend = backend
    window._latest_state = _state(0)
    window._last_sent_positions = _pose(0)
    window._camera_service = SimpleNamespace(is_running=True, last_error="", stop=lambda: None)
    monkeypatch.setattr(
        desktop_console,
        "landmarks_to_o20_positions",
        lambda *_args, **_kwargs: desktop_console.TeleopPose(
            positions=_pose(90),
            flexions={},
        ),
    )
    detection = SimpleNamespace(
        landmarks=[object()] * 21,
        handedness="Left",
        gesture="Paper",
    )
    window._teleop_check.setChecked(True)

    window._handle_teleop_frame(detection)
    assert _drain_events_until(
        lambda: window._teleop_last_sent_pose is not None
        and window._teleop_last_sent_pose[5] == 45
    )
    window._teleop_last_send_at = 0.0
    window._handle_teleop_frame(detection)
    assert _drain_events_until(
        lambda: window._teleop_last_sent_pose is not None
        and window._teleop_last_sent_pose[5] == 90
    )

    assert [call[0][5] for call in backend.calls[:2]] == [45, 90]
    window.close()
    window.deleteLater()


def test_manual_pose_send_is_nonblocking_and_releases_control_source(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = BlockingSendBackend()
    window._backend = backend
    window._latest_state = _state(0)
    window._joint_editor.set_positions(_pose(18), emit=False)

    started_at = time.monotonic()
    window._send_current_pose()
    elapsed = time.monotonic() - started_at

    assert elapsed < 0.15
    assert backend.started.wait(1.0)
    assert window._control_source == "manual_send"
    assert window._send_pose_btn.isEnabled() is False

    backend.release.set()
    assert _drain_events_until(lambda: window._control_source == "idle")
    assert "手动发送成功" in window._log.toPlainText()
    assert window._send_pose_btn.isEnabled() is True
    window.close()
    window.deleteLater()


class StoppableRpsTask:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True

    def quit(self) -> None:
        pass

    def wait(self, _wait_ms: int) -> bool:
        return False


def test_rps_stop_ignores_queued_result_and_does_not_play_action() -> None:
    _app()
    played: list[str] = []
    panel = desktop_console.RPSPanel(played.append)
    task = StoppableRpsTask()
    panel._thread = task
    panel._game_generation = 7

    panel._stop_game()
    panel._on_result(task, 7, "石头", "布", "你输了")

    assert task.stopped is True
    assert played == []
    assert panel._losses == 0
    assert panel._start_btn.text() == "开始"
    panel.deleteLater()


def test_rps_does_not_count_the_same_cached_frame_repeatedly() -> None:
    _app()
    calls = 0
    task = None
    detection = SimpleNamespace(gesture="Rock")
    results: list[tuple[str, str, str]] = []

    def provider():
        nonlocal calls
        calls += 1
        if calls >= 5:
            task.stop()
        return (1, time.monotonic(), object(), detection)

    task = desktop_console.RPSTask(provider)
    task.result_ready.connect(lambda *result: results.append(result))
    task.run()

    assert calls == 5
    assert results == []


def test_rps_confirms_three_distinct_fresh_frames() -> None:
    _app()
    frame_id = 0
    detection = SimpleNamespace(gesture="Rock")
    results: list[tuple[str, str, str]] = []

    def provider():
        nonlocal frame_id
        frame_id += 1
        return (frame_id, time.monotonic(), object(), detection)

    task = desktop_console.RPSTask(provider)
    task.result_ready.connect(lambda *result: results.append(result))
    task.run()

    assert results == [("Rock", "Paper", "你输了")]


class FinishedDisconnectTask:
    error = ""
    log_result = False

    def isRunning(self) -> bool:
        return False


def test_queued_reconnect_is_ignored_after_window_close(tmp_path, monkeypatch) -> None:
    app = _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    built: list[object] = []
    monkeypatch.setattr(
        desktop_console,
        "build_backend",
        lambda _config: built.append(object()) or ReadBackend(_state(0)),
    )
    task = FinishedDisconnectTask()
    window._disconnect_task = task
    window._connect_after_disconnect = True
    window._cleanup_disconnect_task(task)

    event = CloseEvent()
    window.closeEvent(event)
    app.processEvents()

    assert event.accepted is True
    assert built == []
    window.deleteLater()


def test_queued_scan_result_is_ignored_after_window_close(tmp_path) -> None:
    app = _app()
    window = MainWindow(config_path=tmp_path / "config.json")

    class EmittingScanTask(desktop_console.ScanTask):
        def run(self) -> None:
            self.finished_scan.emit(SimpleNamespace(sys_usb=[]), "SCAN_AFTER_CLOSE")

    task = EmittingScanTask(include_ros2_cli=False)
    window._scan_task = task
    task.finished_scan.connect(
        lambda report, text, task=task: window._on_scan_ready(task, report, text)
    )
    task.failed.connect(lambda text, task=task: window._on_scan_failed(task, text))
    task.finished.connect(lambda task=task: window._cleanup_scan_task(task))
    task.start()
    assert task.wait(1000)

    event = CloseEvent()
    window.closeEvent(event)
    app.processEvents()

    assert event.accepted is True
    assert "SCAN_AFTER_CLOSE" not in window._log.toPlainText()
    assert not list((tmp_path / "diagnostics").glob("*"))
    window.deleteLater()
