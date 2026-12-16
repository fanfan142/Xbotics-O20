from __future__ import annotations

import os
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QPoint, QPointF, QRect
    from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QScrollArea

    from xbotics_o20 import desktop_console
    from xbotics_o20.backends import O20DeviceState
    from xbotics_o20.device_scan import ScanReport
    from xbotics_o20.desktop_console import (
        ActionLibraryPanel,
        InfoPanel,
        JointEditor,
        MainWindow,
        O20TwinWidget,
        SettingsDialog,
        UrdfTwinPanel,
        _combo_value,
    )
    from xbotics_o20.joints import HOME_POSITIONS
except Exception as exc:  # pragma: no cover - depends on local Qt runtime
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


def test_joint_editor_state_sync_does_not_emit_changed() -> None:
    _app()
    editor = JointEditor()
    emissions: list[list[float]] = []
    editor.changed.connect(lambda values: emissions.append(values))
    positions = list(HOME_POSITIONS)
    positions[5] = 42

    editor.set_positions(positions, emit=False)

    assert emissions == []
    assert editor.positions() == positions
    editor.deleteLater()


def test_joint_editor_user_update_can_emit_changed() -> None:
    _app()
    editor = JointEditor()
    emissions: list[list[float]] = []
    editor.changed.connect(lambda values: emissions.append(values))
    positions = list(HOME_POSITIONS)
    positions[5] = 43

    editor.set_positions(positions, emit=True)

    assert emissions == [positions]
    editor.deleteLater()


def test_joint_editor_read_only_blocks_user_controls_but_keeps_sync() -> None:
    _app()
    editor = JointEditor()
    positions = list(HOME_POSITIONS)
    positions[5] = 44

    editor.set_read_only(True)
    editor.set_positions(positions, emit=False)

    assert editor.positions()[5] == 44
    assert all(not slider.isEnabled() for slider in editor._sliders)
    assert all(not spin.isEnabled() for spin in editor._spins)
    editor.set_read_only(False)
    assert all(slider.isEnabled() for slider in editor._sliders)
    assert all(spin.isEnabled() for spin in editor._spins)
    editor.deleteLater()


def test_joint_editor_marks_abduction_ranges() -> None:
    _app()
    editor = JointEditor()

    assert editor._meta_labels[4].text() == "侧摆 -30..+30 | 初始 +15"
    assert editor._meta_labels[4].objectName() == "JointMetaAccent"
    assert editor._meta_labels[5].text() == "0..+180 | 初始 0"
    assert editor._meta_labels[5].objectName() == "JointMeta"
    editor.deleteLater()


def test_info_panel_shows_all_joint_telemetry() -> None:
    _app()
    panel = InfoPanel()
    positions = list(HOME_POSITIONS)
    positions[15] = 123
    state = O20DeviceState(
        connected=True,
        side="left",
        backend="mock",
        positions=positions,
        public20=list(range(20)),
        current_ma=[float(index) for index in range(16)],
        temperature_c=[30.0 + index for index in range(16)],
        fault_status=[0] * 15 + [7],
    )

    panel.update_state(state)

    assert panel._summary["设备侧"].text() == "左手"
    panel.set_control_source("手势遥控")
    assert panel._summary["控制源"].text() == "手势遥控"
    assert panel._telemetry.item(15, 2).text() == "123°"
    assert panel._telemetry.item(15, 3).text() == "15mA"
    assert panel._telemetry.item(15, 4).text() == "45C"
    assert panel._telemetry.item(15, 5).text() == "7"
    panel.deleteLater()


def test_twin_widgets_accept_side_updates() -> None:
    _app()
    twin = O20TwinWidget()
    twin.set_side("left")

    assert twin._side == "left"
    assert twin._mirror_point(QPointF(12, 4)).x() == -12
    twin.deleteLater()


def test_urdf_twin_html_exposes_side_sync() -> None:
    _app()
    panel = UrdfTwinPanel(side="left")
    html = panel._render_html()

    assert html is not None
    assert "window.setO20Side" in html
    assert "window.setO20ViewMode" in html
    assert "side: latestSide" in html
    assert "leftYaw: 2.59" in html
    assert 'let latestSide = "left";' in html
    assert set(panel._view_buttons) == {"back", "palm", "side", "reset"}
    panel.set_view_mode("palm")
    assert panel._view_mode == "palm"
    panel.set_view_mode("reset")
    assert panel._view_mode == "back"
    panel.deleteLater()


def test_action_category_label_is_product_facing() -> None:
    assert ActionLibraryPanel._category_label("demo") == "导入动作"


def test_main_window_uses_focused_task_pages(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    tab_names = [window._workspace_tabs.tabText(index) for index in range(window._workspace_tabs.count())]

    assert hasattr(window, "_manual_panel")
    assert tab_names == ["状态", "关节", "模型", "动作", "视觉", "日志"]
    assert [window._action_tabs.tabText(index) for index in range(window._action_tabs.count())] == ["预设动作", "宏"]
    assert [window._vision_tabs.tabText(index) for index in range(window._vision_tabs.count())] == ["手势识别", "猜拳"]
    assert "导入动作" in window._import_demo_btn.text()
    assert window._control_badge.text() == "控制：空闲"
    assert window._info_panel._summary["控制源"].text() == "空闲"
    assert window._backend_combo.currentText() == "直连模式"
    assert _combo_value(window._backend_combo) == "direct"
    window._apply_side_to_visual("left", update_combo=True)
    assert window._side_combo.currentText() == "左手"
    assert _combo_value(window._side_combo) == "left"
    assert window._twin._side == "left"
    assert window._urdf_twin._side == "left"
    window._manual_live_check.setChecked(True)
    window._teleop_check.setChecked(True)
    assert window._request_stop(log=False) is True
    assert window._manual_live_check.isChecked() is False
    assert window._teleop_check.isChecked() is False
    window.close()
    window.deleteLater()


@pytest.mark.parametrize(
    ("width", "height"),
    [(640, 360), (760, 480), (800, 500), (1024, 640), (1366, 768), (1920, 1080)],
)
def test_main_window_keeps_global_controls_inside_common_viewports(tmp_path, width: int, height: int) -> None:
    app = _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    window.show()
    window.resize(width, height)
    app.processEvents()

    assert window.width() == width
    assert window.height() == height
    for widget in (window._connect_btn, window._stop_btn, window._settings_btn, window._workspace_tabs):
        top_left = widget.mapTo(window, QPoint(0, 0))
        assert window.rect().contains(QRect(top_left, widget.size()))

    connect_rect = QRect(window._connect_btn.mapTo(window, QPoint(0, 0)), window._connect_btn.size())
    stop_rect = QRect(window._stop_btn.mapTo(window, QPoint(0, 0)), window._stop_btn.size())
    assert not connect_rect.intersects(stop_rect)
    window.close()
    window.deleteLater()


def test_compact_pages_use_scrolling_instead_of_expanding_the_window(tmp_path) -> None:
    app = _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    window.show()
    window.resize(760, 480)
    app.processEvents()

    assert window.minimumSizeHint().width() <= 760
    assert window.minimumSizeHint().height() <= 600
    for tab_name in ("状态", "模型", "视觉"):
        index = next(index for index in range(window._workspace_tabs.count()) if window._workspace_tabs.tabText(index) == tab_name)
        page = window._workspace_tabs.widget(index)
        assert isinstance(page, QScrollArea)
        assert page.widgetResizable() is True

    window.close()
    window.deleteLater()


def test_settings_dialog_is_scrollable_on_small_screens(tmp_path) -> None:
    app = _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    dialog = SettingsDialog(window, window._config)
    dialog.show()
    dialog.resize(480, 400)
    app.processEvents()

    scroll = dialog.findChild(QScrollArea)
    assert scroll is not None
    assert scroll.widgetResizable() is True
    assert dialog.width() == 480
    assert dialog.height() == 400
    dialog.close()
    window.close()
    dialog.deleteLater()
    window.deleteLater()


def test_visible_interface_text_does_not_use_emoji(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    emoji = set("🔌⚙📂🎬🔄🔍⛔📊🤚📷✊✋📐📝🏠📤📋💾⏳⏹🦾🖐👈")
    visible_text = [
        widget.text()
        for widget_type in (QLabel, QPushButton, QCheckBox)
        for widget in window.findChildren(widget_type)
    ]
    visible_text.extend(window._workspace_tabs.tabText(index) for index in range(window._workspace_tabs.count()))

    assert not any(character in emoji for text in visible_text for character in text)
    window.close()
    window.deleteLater()


def test_main_window_imports_txt_actions(tmp_path) -> None:
    _app()
    source_dir = tmp_path / "txt_actions"
    source_dir.mkdir()
    (source_dir / "OK.txt").write_text(
        "0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t0\t1000\n"
        "0\t113\t0\t0\t0\t123\t84\t0\t0\t0\t130\t0\t0\t0\t0\t96\t1000\n",
        encoding="utf-8",
    )
    window = MainWindow(config_path=tmp_path / "config.json")
    window._actions_path = tmp_path / "actions.json"
    window._actions = []

    imported = window._import_demo_actions(source_dir)

    assert [action.name for action in imported] == ["ok"]
    assert window._actions_path.exists()
    assert "ok" in window._actions_path.read_text(encoding="utf-8")
    window.close()
    window.deleteLater()


def test_main_window_reads_state_in_background(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    positions = list(HOME_POSITIONS)
    positions[5] = 66

    class FakeBackend:
        is_connected = True

        def get_state(self):
            return O20DeviceState(
                connected=True,
                side="right",
                backend="direct",
                positions=positions,
                public20=list(range(20)),
                current_ma=[1.0] * 16,
                temperature_c=[32.0] * 16,
                fault_status=[0] * 16,
            )

        def disconnect(self) -> None:
            self.is_connected = False

    window._backend = FakeBackend()
    window._refresh_state()

    assert _drain_events_until(lambda: window._state_task is None)
    assert window._latest_state is not None
    assert window._joint_editor.positions()[5] == 66
    assert "直连模式 / 右手" in window._backend_status.text()
    assert window._read_btn.text() == "刷新"
    window.close()
    window.deleteLater()


def test_idle_state_refresh_keeps_unsent_manual_editor_edit(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    state_positions = list(HOME_POSITIONS)
    state_positions[5] = 66

    class FakeBackend:
        is_connected = True

        def get_state(self):
            return O20DeviceState(
                connected=True,
                side="left",
                backend="direct",
                positions=state_positions,
                public20=list(range(20)),
                current_ma=[1.0] * 16,
                temperature_c=[32.0] * 16,
                fault_status=[0] * 16,
            )

        def disconnect(self) -> None:
            self.is_connected = False

    window._backend = FakeBackend()
    window._refresh_state()
    assert _drain_events_until(lambda: window._state_task is None)
    assert window._joint_editor.positions()[5] == 66

    edited = list(HOME_POSITIONS)
    edited[5] = 12
    window._joint_editor.set_positions(edited)
    window._refresh_state()
    assert _drain_events_until(lambda: window._state_task is None)
    assert window._joint_editor.positions()[5] == 12

    window._set_control_source("teleop", "手势遥控")
    window._refresh_state()
    assert _drain_events_until(lambda: window._state_task is None)
    assert window._joint_editor.positions()[5] == 66
    window._release_control_source("teleop")
    window.close()
    window.deleteLater()


def test_scan_environment_runs_in_background_and_saves_report(tmp_path, monkeypatch) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    report = ScanReport(
        lsusb=["Bus 001 Device 001: CANFD"],
        sys_usb=[],
        dev_links={"/dev/O20_LEFT": None},
        ros2={"ros2_command": None},
        libraries={"resolved": {"ready": True}},
        canfd_library_scan={"attempted": True, "count": 1, "error": ""},
    )

    monkeypatch.setattr(desktop_console, "build_scan_report", lambda **_kwargs: report)
    monkeypatch.setattr(desktop_console, "format_scan_report", lambda _report: "O20 环境扫描\n- OK")

    window._scan_environment()

    assert _drain_events_until(lambda: window._scan_task is None)
    assert "设备诊断" in window._scan_btn.text()
    assert list((tmp_path / "diagnostics").glob("scan-*.txt"))
    assert list((tmp_path / "diagnostics").glob("scan-*.json"))
    assert "设备诊断报告已保存" in window._log.toPlainText()
    window.close()
    window.deleteLater()


def test_log_line_writes_timestamped_file(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")

    window._log_line("测试日志")

    assert "测试日志" in window._log.toPlainText()
    assert window._log_path.exists()
    assert "测试日志" in window._log_path.read_text(encoding="utf-8")
    window.close()
    window.deleteLater()


class FakeSendBackend:
    is_connected = True

    def __init__(self) -> None:
        self.sent: list[tuple[list[float], int]] = []

    def send_positions(self, positions: list[float], *, speed: int = 60) -> bool:
        self.sent.append((list(positions), speed))
        return True

    def disconnect(self) -> None:
        self.is_connected = False


def _safe_state(*, positions: list[float] | None = None, current_ma: list[float] | None = None) -> O20DeviceState:
    return O20DeviceState(
        connected=True,
        side="left",
        backend="direct",
        positions=positions or list(HOME_POSITIONS),
        public20=list(range(20)),
        current_ma=current_ma if current_ma is not None else [0.0] * 16,
        temperature_c=[30.0] * 16,
        fault_status=[0] * 16,
    )


def test_queued_send_blocks_when_cached_safety_state_is_unsafe(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = FakeSendBackend()
    window._backend = backend
    window._latest_state = _safe_state(current_ma=[2000.0] * 16)

    ok, _sent = window._queue_live_positions(
        "manual_send",
        "手动发送",
        list(HOME_POSITIONS),
        speed=60,
        transient=True,
    )

    assert ok is False
    assert backend.sent == []
    assert "保护停止" in window._log.toPlainText()
    window.close()
    window.deleteLater()


def test_queued_send_respects_active_control_source(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = FakeSendBackend()
    window._backend = backend
    window._latest_state = _safe_state()
    window._control_source = "teleop"
    window._control_source_label = "手势遥控"

    ok, _sent = window._queue_live_positions(
        "manual_send",
        "手动发送",
        list(HOME_POSITIONS),
        speed=60,
        transient=True,
    )

    assert ok is False
    assert backend.sent == []
    assert "手势遥控" in window._info_panel._status.text()
    window.close()
    window.deleteLater()


def test_queued_send_limits_large_steps_before_sending(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = FakeSendBackend()
    window._backend = backend
    window._latest_state = _safe_state()
    target = list(HOME_POSITIONS)
    target[5] = 180

    ok, sent = window._queue_live_positions(
        "manual_send",
        "手动发送",
        target,
        speed=77,
        transient=True,
    )

    assert ok is True
    assert sent[5] == 180
    assert _drain_events_until(
        lambda: bool(backend.sent) and window._control_source == "idle"
    )
    assert backend.sent[-1][0][5] == 45
    assert backend.sent[-1][1] == 77
    assert window._joint_editor.positions()[5] == 45
    window.close()
    window.deleteLater()


def test_display_pose_can_sync_or_leave_editor_unchanged(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    positions = list(HOME_POSITIONS)
    positions[5] = 31
    other = list(HOME_POSITIONS)
    other[5] = 62

    window._set_display_pose(positions, sync_editor=True)
    assert window._joint_editor.positions()[5] == 31
    assert window._twin._positions[5] == 31

    window._set_display_pose(other, sync_editor=False)
    assert window._joint_editor.positions()[5] == 31
    assert window._twin._positions[5] == 62
    window.close()
    window.deleteLater()


def test_manual_live_and_teleop_are_mutually_exclusive(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")

    window._manual_live_check.setChecked(True)
    window._teleop_check.setChecked(True)

    assert window._manual_live_check.isChecked() is False
    assert window._teleop_check.isChecked() is True
    assert window._control_source == "teleop"
    assert window._manual_mode_label.text() == "只读"
    assert all(not slider.isEnabled() for slider in window._joint_editor._sliders)

    window._teleop_check.setChecked(False)
    assert window._control_source == "idle"
    assert window._manual_mode_label.text() == "可编辑"
    assert all(slider.isEnabled() for slider in window._joint_editor._sliders)
    window.close()
    window.deleteLater()


def test_action_control_source_makes_manual_editor_read_only(tmp_path) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")

    assert window._claim_control_source("action", "预设手势") is True
    assert window._manual_mode_label.text() == "只读"
    assert window._control_badge.text() == "控制：预设手势"
    assert window._info_panel._summary["控制源"].text() == "预设手势"
    assert window._send_pose_btn.isEnabled() is False
    assert all(not slider.isEnabled() for slider in window._joint_editor._sliders)

    window._release_control_source("action")
    assert window._manual_mode_label.text() == "可编辑"
    assert window._control_badge.text() == "控制：空闲"
    assert window._info_panel._summary["控制源"].text() == "空闲"
    assert window._send_pose_btn.isEnabled() is True
    assert all(slider.isEnabled() for slider in window._joint_editor._sliders)
    window.close()
    window.deleteLater()


def test_teleop_parameters_are_used_for_frame_mapping(tmp_path, monkeypatch) -> None:
    _app()
    window = MainWindow(config_path=tmp_path / "config.json")
    backend = FakeSendBackend()
    window._backend = backend
    window._latest_state = _safe_state()
    window._camera_service = SimpleNamespace(is_running=True, last_error="", stop=lambda: None)
    window._teleop_smoothing_spin.setValue(0.70)
    window._teleop_splay_gain_spin.setValue(3.10)
    window._teleop_splay_deadzone_spin.setValue(2.0)
    window._teleop_send_delta_spin.setValue(0.0)
    captured: dict[str, float] = {}
    positions = list(HOME_POSITIONS)
    positions[4] = -12
    positions[7] = 3
    positions[10] = -5
    positions[13] = -18

    def fake_mapper(_landmarks, **kwargs):
        captured.update(kwargs)
        return desktop_console.TeleopPose(positions=positions, flexions={})

    monkeypatch.setattr(desktop_console, "landmarks_to_o20_positions", fake_mapper)

    window._teleop_check.setChecked(True)
    window._handle_teleop_frame(SimpleNamespace(landmarks=[object()] * 21, handedness="Left", gesture="Paper"))

    assert captured["smoothing"] == 0.70
    assert captured["splay_gain"] == 3.10
    assert captured["splay_deadzone_deg"] == 2.0
    assert _drain_events_until(lambda: bool(backend.sent))
    assert backend.sent[-1][0] == positions
    assert window._teleop_splay_status.text() == "-12 +3 -5 -18"
    window.close()
    window.deleteLater()
