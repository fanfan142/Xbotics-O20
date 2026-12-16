from __future__ import annotations

import base64
import copy
import json
import threading
import time
import math
import traceback
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFrame,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from . import camera_service as camera_mod
from .actions import (
    ActionDefinition,
    action_identity_from_prompt,
    load_actions,
    load_demo_txt_action,
    normalize_action,
    save_actions,
    validate_action_library,
)
from .backends import O20Backend, build_backend
from .config import (
    DEFAULT_CONFIG_PATH,
    AppConfig,
    load_app_config,
    resolve_action_library_path,
    resolve_project_path,
    save_app_config,
)
from .device_scan import build_scan_report, format_scan_report
from .joints import HOME_POSITIONS, JOINTS, clamp_positions, limit_step_sequence, motor17_to_public20
from .macro_service import MacroService, MacroStep
from .player import ActionPlayer, SafetyStop, ensure_state_safe
from .teleop import TeleopPose, landmarks_to_o20_positions
from .udev_rules import install_command_for_current_python

try:
    from PySide6.QtWebEngineCore import QWebEngineSettings
    from PySide6.QtWebEngineWidgets import QWebEngineView
except Exception:  # pragma: no cover - optional Qt component
    QWebEngineSettings = None
    QWebEngineView = None


APP_STYLE = """
/* 产品主题：中性、紧凑、无渐变和装饰性阴影。 */
QMainWindow, QDialog {
    background: #f4f5f7;
}
QWidget {
    background: #f4f5f7;
    color: #17191c;
    font-size: 13px;
    letter-spacing: 0px;
}
QWidget#Transparent {
    background: transparent;
}
QFrame#Card, QFrame#Toolbar, QFrame#CameraBar {
    background: #ffffff;
    border: 1px solid #d7dadd;
    border-radius: 6px;
}
QFrame#Card:hover {
    border-color: #d7dadd;
}
QLabel {
    background: transparent;
}
QLabel#ToolbarTitle {
    color: #111315;
    font-size: 16px;
    font-weight: 600;
}
QLabel#SectionTitle {
    color: #202327;
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0px;
}
QLabel#Subtle {
    color: #676d75;
    font-size: 12px;
}
QLabel#MetricValue {
    color: #202327;
    font-weight: 600;
}
QLabel#Badge, QLabel#BadgeMuted {
    background: #f1f3f4;
    color: #3e444a;
    border: 1px solid #d7dadd;
    border-radius: 4px;
    padding: 4px 8px;
    font-weight: 600;
    font-size: 12px;
}
QLabel#JointMetaAccent {
    background: #eef6f2;
    color: #176b53;
    border: 1px solid #c8ddd5;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#JointMeta {
    color: #727880;
    font-size: 11px;
}
QLabel#StatusOk {
    color: #176b53;
    font-weight: 600;
}
QLabel#StatusBad {
    color: #b42318;
    font-weight: 600;
}
QLabel#ConnectionDot {
    color: #8a9097;
    font-size: 14px;
}
QPushButton {
    background: #ffffff;
    color: #202327;
    border: 1px solid #bfc4c9;
    border-radius: 5px;
    padding: 7px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background: #f0f2f3;
    border-color: #8f969d;
}
QPushButton:pressed {
    background: #e5e8ea;
}
QPushButton:focus {
    border: 2px solid #176b53;
}
QPushButton:disabled {
    background: #f1f3f4;
    color: #9ba0a6;
    border-color: #dde0e2;
}
QPushButton#Primary {
    background: #176b53;
    color: #ffffff;
    border: 1px solid #176b53;
    font-weight: 600;
}
QPushButton#Primary:hover {
    background: #125b46;
    border-color: #125b46;
}
QPushButton#Primary:pressed {
    background: #0f4d3c;
}
QPushButton#Danger {
    background: #ffffff;
    color: #b42318;
    border: 1px solid #d92d20;
    font-weight: 600;
}
QPushButton#Danger:hover {
    background: #fff1f0;
    border-color: #b42318;
}
QPushButton#ActionButton {
    min-width: 72px;
    min-height: 30px;
    padding: 6px 10px;
    border-radius: 5px;
}
QPushButton#ActionButton:hover {
    background: #eef6f2;
    border-color: #176b53;
    color: #125b46;
}
QPushButton#ViewButton {
    min-width: 44px;
    min-height: 26px;
    padding: 4px 7px;
}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #ffffff;
    color: #202327;
    border: 1px solid #bfc4c9;
    border-radius: 5px;
    padding: 5px 7px;
    selection-background-color: #d7ebe3;
}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
    border: 2px solid #176b53;
}
QTextEdit, QListWidget, QTableWidget {
    background: #ffffff;
    color: #202327;
    border: 1px solid #d7dadd;
    border-radius: 4px;
    padding: 4px;
}
QTabWidget::pane {
    border: 1px solid #d7dadd;
    background: #ffffff;
    border-radius: 0 0 5px 5px;
}
QTabBar::tab {
    background: transparent;
    color: #5c6269;
    padding: 9px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    margin-right: 2px;
    font-weight: 500;
}
QTabBar::tab:hover {
    background: #eceeef;
    color: #202327;
}
QTabBar::tab:selected {
    background: #ffffff;
    color: #125b46;
    border: none;
    border-bottom: 2px solid #176b53;
    font-weight: 600;
}
QProgressBar {
    background: #e5e8ea;
    border: none;
    border-radius: 4px;
    height: 8px;
    color: transparent;
}
QProgressBar::chunk {
    background: #176b53;
    border-radius: 4px;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #cdd1d5;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    width: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: #176b53;
    border: 1px solid #ffffff;
}
QSlider::handle:horizontal:hover {
    background: #125b46;
}
QSlider::sub-page:horizontal {
    background: #83b5a3;
    border-radius: 2px;
}
QHeaderView::section {
    background: #f1f3f4;
    color: #3e444a;
    border: 0;
    border-right: 1px solid #dde0e2;
    border-bottom: 1px solid #dde0e2;
    padding: 6px 8px;
    font-weight: 600;
    font-size: 12px;
}
QTableWidget {
    gridline-color: #eceeef;
    alternate-background-color: #f8f9fa;
    selection-background-color: #d7ebe3;
    selection-color: #202327;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
}
QScrollBar::handle:vertical {
    background: #b8bdc2;
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background: #b8bdc2;
    border-radius: 4px;
    min-width: 32px;
}
QToolTip {
    background: #202327;
    color: #ffffff;
    border: 1px solid #202327;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 12px;
}
QStatusBar {
    background: #f4f5f7;
    color: #676d75;
    border-top: 1px solid #d7dadd;
    font-size: 12px;
    padding: 2px 8px;
}
"""


RPS_COUNTER_ACTION = {
    "Rock": ("Paper", "reset"),
    "Paper": ("Scissors", "yeal"),
    "Scissors": ("Rock", "fist"),
}

RPS_GESTURE_LABELS = {
    "Rock": "石头",
    "Paper": "布",
    "Scissors": "剪刀",
}

BACKEND_OPTIONS: tuple[tuple[str, str], ...] = (
    ("direct", "直连模式"),
    ("ros2-topic", "ROS2节点模式"),
    ("mock", "虚拟模式"),
)

SIDE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("left", "左手"),
    ("right", "右手"),
)


def _card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 14, 14, 14)
    layout.setSpacing(8)
    if title:
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
    return frame, layout


def _scrollable_page(widget: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(widget)
    return scroll


def _gesture_display(gesture: str | None) -> str:
    if not gesture:
        return "--"
    return RPS_GESTURE_LABELS.get(gesture, gesture)


def _normalize_side(side: str | None) -> str:
    return "left" if side == "left" else "right"


def _side_label(side: str | None) -> str:
    return {"left": "左手", "right": "右手"}.get(side or "", side or "--")


def _backend_label(backend: str | None) -> str:
    labels = dict(BACKEND_OPTIONS)
    return labels.get(backend or "", backend or "--")


def _gesture_runtime_label(status: str) -> str:
    if status == "MediaPipe 就绪":
        return "手势识别就绪"
    return status.replace("MediaPipe", "手势识别")


def _camera_status_label(text: str) -> str:
    text = text.replace("状态：", "")
    if "启动失败" in text:
        return "启动失败"
    if "不可用" in text:
        return "识别不可用"
    if "未启动" in text:
        return "未启动"
    if "运行中" in text:
        return "运行中"
    return text[:10]


def _teleop_status_label(text: str) -> str:
    text = text.replace("遥控：", "")
    labels = {
        "关闭": "遥控关",
        "等待摄像头": "等摄像头",
        "等待手部识别": "等手势",
        "请先连接设备": "未连接",
        "动作执行中暂停": "动作暂停",
        "发送失败": "发送失败",
    }
    return labels.get(text, text[:10])


def _populate_combo(combo: QComboBox, options: tuple[tuple[str, str], ...], current_value: str) -> None:
    combo.clear()
    for value, label in options:
        combo.addItem(label, value)
    _set_combo_value(combo, current_value)


def _set_combo_value(combo: QComboBox, value: str) -> None:
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)


def _combo_value(combo: QComboBox) -> str:
    data = combo.currentData()
    return str(data) if data is not None else combo.currentText()


def _telemetry_value(values: list[float] | list[int] | None, index: int, suffix: str = "", *, decimals: int = 0) -> str:
    if values is None or index >= len(values):
        return "--"
    try:
        value = float(values[index])
    except Exception:
        return "--"
    return f"{value:.{decimals}f}{suffix}"


def _fault_value(values: list[int] | None, index: int) -> str:
    if values is None or index >= len(values):
        return "--"
    try:
        value = int(values[index])
    except Exception:
        return "--"
    return "正常" if value == 0 else str(value)


def _format_joint_bound(value: float) -> str:
    if value > 0:
        return f"+{value:.0f}"
    return f"{value:.0f}"


def _joint_meta_label(joint) -> str:
    prefix = "侧摆 " if joint.key.endswith("_abd") else ""
    return f"{prefix}{_format_joint_bound(joint.min_value)}..{_format_joint_bound(joint.max_value)} | 初始 {_format_joint_bound(joint.home)}"


def _action_duration(action: ActionDefinition) -> float:
    return sum(frame.hold_sec for frame in action.frames) * max(1, action.loop)


class ConnectTask(QThread):
    finished_result = Signal(bool, str)

    def __init__(self, backend: O20Backend) -> None:
        super().__init__()
        self._backend = backend

    def run(self) -> None:
        try:
            ok = bool(self._backend.connect())
            error = ""
            if not ok:
                try:
                    error = self._backend.get_state().error
                except Exception:
                    error = ""
            self.finished_result.emit(ok, error)
        except Exception as exc:
            self.finished_result.emit(False, str(exc))


class DisconnectTask(QThread):
    def __init__(self, backend: O20Backend, *, log_result: bool) -> None:
        super().__init__()
        self.backend = backend
        self.log_result = log_result
        self.error = ""

    def run(self) -> None:
        try:
            self.backend.disconnect()
        except Exception as exc:
            self.error = str(exc)


class StateReadTask(QThread):
    finished_state = Signal(object)
    failed = Signal(str)

    def __init__(self, backend: O20Backend, generation: int = 0) -> None:
        super().__init__()
        self._backend = backend
        self.generation = generation

    @property
    def backend(self) -> O20Backend:
        return self._backend

    def run(self) -> None:
        try:
            self.finished_state.emit(self._backend.get_state())
        except Exception as exc:
            self.failed.emit(str(exc))


class ScanTask(QThread):
    finished_scan = Signal(object, str)
    failed = Signal(str)

    def __init__(self, *, include_ros2_cli: bool) -> None:
        super().__init__()
        self._include_ros2_cli = include_ros2_cli

    def run(self) -> None:
        try:
            report = build_scan_report(include_canfd_library=True, include_ros2_cli=self._include_ros2_cli)
            self.finished_scan.emit(report, format_scan_report(report))
        except Exception as exc:
            self.failed.emit(str(exc))


class ActionTask(QThread):
    finished_text = Signal(str)
    failed = Signal(str)
    progress = Signal(int, int)
    frame_sent = Signal(list)

    def __init__(self, fn: Callable[[Callable[[int, int], None], Callable[[list[float]], None]], str]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished_text.emit(self._fn(self.progress.emit, self.frame_sent.emit))
        except Exception:
            self.failed.emit(traceback.format_exc())


@dataclass(frozen=True)
class LiveSendRequest:
    backend: O20Backend
    generation: int
    control_generation: int
    source: str
    label: str
    positions: list[float]
    requested_positions: list[float]
    reference_positions: list[float]
    max_step_per_frame: float
    speed: int
    update_visual: bool
    sync_editor: bool
    transient: bool = False
    refresh_after: bool = False
    success_status: str = ""


class LiveSendThread(QThread):
    send_finished = Signal(object, bool, str)

    def __init__(self) -> None:
        super().__init__()
        self._condition = threading.Condition()
        self._pending: LiveSendRequest | None = None
        self._active_source: str | None = None
        self._reference_backend: O20Backend | None = None
        self._reference_generation = -1
        self._last_successful_positions: list[float] | None = None
        self._stop_requested = False

    def submit(self, request: LiveSendRequest) -> bool:
        with self._condition:
            if self._stop_requested:
                return False
            self._pending = request
            self._condition.notify()
            return True

    def cancel_pending(self, source: str | None = None) -> None:
        with self._condition:
            if source is None or (self._pending is not None and self._pending.source == source):
                self._pending = None

    def set_reference(
        self,
        backend: O20Backend,
        generation: int,
        positions: list[float],
    ) -> None:
        with self._condition:
            self._reference_backend = backend
            self._reference_generation = generation
            self._last_successful_positions = clamp_positions(positions)

    def stop(self) -> None:
        with self._condition:
            self._stop_requested = True
            self._pending = None
            self._condition.notify()

    @property
    def active_source(self) -> str | None:
        with self._condition:
            return self._active_source

    @property
    def is_stopping(self) -> bool:
        with self._condition:
            return self._stop_requested

    def run(self) -> None:
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._stop_requested or self._pending is not None)
                if self._stop_requested:
                    return
                request = self._pending
                self._pending = None
                if request is not None:
                    self._active_source = request.source
            if request is None:
                continue
            with self._condition:
                if (
                    self._reference_backend is request.backend
                    and self._reference_generation == request.generation
                    and self._last_successful_positions is not None
                ):
                    reference = list(self._last_successful_positions)
                else:
                    reference = clamp_positions(request.reference_positions)
            effective_positions = clamp_positions(request.requested_positions)
            if request.max_step_per_frame > 0:
                effective_positions = limit_step_sequence(
                    [reference, effective_positions],
                    request.max_step_per_frame,
                )[1]
            request = replace(request, positions=effective_positions)
            error = ""
            try:
                ok = bool(request.backend.send_positions(request.positions, speed=request.speed))
            except Exception as exc:
                ok = False
                error = str(exc)
            finally:
                with self._condition:
                    if ok:
                        self._reference_backend = request.backend
                        self._reference_generation = request.generation
                        self._last_successful_positions = list(request.positions)
                    self._active_source = None
                    self._condition.notify_all()
            self.send_finished.emit(request, ok, error)


class CameraStartTask(QThread):
    def __init__(self, service: camera_mod.CameraService) -> None:
        super().__init__()
        self.service = service
        self.ok = False
        self.error = ""

    def run(self) -> None:
        try:
            self.ok = bool(self.service.start())
            if not self.ok:
                self.error = self.service.last_error or "未知错误"
        except Exception as exc:
            self.error = str(exc)


class CameraStopTask(QThread):
    def __init__(self, service: camera_mod.CameraService) -> None:
        super().__init__()
        self.service = service
        self.error = ""

    def run(self) -> None:
        try:
            self.service.stop()
        except Exception as exc:
            self.error = str(exc)


class CameraThread(QThread):
    frame_ready = Signal(object, object)

    def __init__(self, service: camera_mod.CameraService, mirrored: bool, max_fps: float = 30.0) -> None:
        super().__init__()
        self._service = service
        self._mirrored = mirrored
        self._min_interval = 1.0 / max(float(max_fps), 1.0)
        self._stop_event = threading.Event()
        self._mirror_lock = threading.Lock()
        self.error = ""

    def run(self) -> None:
        last_emit = 0.0
        while not self._stop_event.is_set():
            with self._mirror_lock:
                mirrored = self._mirrored
            try:
                frame = self._service.read_frame(mirrored=mirrored)
            except Exception as exc:
                self.error = str(exc)
                return
            if frame is None:
                self._stop_event.wait(0.03)
                continue
            now = time.monotonic()
            wait_s = self._min_interval - (now - last_emit)
            if wait_s > 0 and self._stop_event.wait(wait_s):
                return
            if self._stop_event.is_set():
                return
            self.frame_ready.emit(frame[0], frame[1])
            last_emit = time.monotonic()

    def set_mirrored(self, mirrored: bool) -> None:
        with self._mirror_lock:
            self._mirrored = mirrored

    def stop(self) -> None:
        self._stop_event.set()


class RPSTask(QThread):
    result_ready = Signal(str, str, str)
    failed = Signal(str)

    def __init__(
        self,
        frame_provider: Callable[[], tuple[int, float, object, object] | None],
    ) -> None:
        super().__init__()
        self._frame_provider = frame_provider
        self._stop = False

    def run(self) -> None:
        debouncer = camera_mod.GestureDebouncer(required_frames=3)
        started_at = time.monotonic()
        deadline = started_at + 5.0
        last_frame_id = -1
        while time.monotonic() < deadline and not self._stop:
            frame_data = self._frame_provider()
            if frame_data is None:
                time.sleep(0.03)
                continue
            frame_id, captured_at, _frame, detection = frame_data
            if frame_id == last_frame_id or captured_at <= started_at:
                time.sleep(0.03)
                continue
            last_frame_id = frame_id
            gesture = getattr(detection, "gesture", None)
            confirmed = debouncer.push(gesture)
            if confirmed in RPS_COUNTER_ACTION:
                computer, _action_name = RPS_COUNTER_ACTION[confirmed]
                self.result_ready.emit(confirmed, computer, "你输了")
                return
            time.sleep(0.03)
        if not self._stop:
            self.failed.emit("5 秒内没有识别到稳定的石头/布/剪刀")

    def stop(self) -> None:
        self._stop = True


class InfoPanel(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("设备状态")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._status = QLabel("状态：就绪")
        self._status.setObjectName("StatusOk")
        self._status.setMinimumWidth(0)
        self._status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self._status)
        layout.addLayout(head)

        self._summary: dict[str, QLabel] = {}
        summary = QGridLayout()
        summary.setColumnStretch(1, 1)
        summary.setHorizontalSpacing(16)
        summary.setVerticalSpacing(8)
        for index, (key, value) in enumerate([
            ("连接", "未连接"),
            ("连接方式", "--"),
            ("设备侧", "--"),
            ("控制源", "空闲"),
            ("当前动作", "--"),
            ("最近错误", "--"),
        ]):
            self._add_summary_cell(summary, index, key, value)
        layout.addLayout(summary)

        self._telemetry = QTableWidget(len(JOINTS), 6)
        self._telemetry.setHorizontalHeaderLabels(["#", "关节", "位置", "电流", "温度", "故障"])
        self._telemetry.verticalHeader().setVisible(False)
        self._telemetry.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._telemetry.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._telemetry.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._telemetry.setAlternatingRowColors(True)
        self._telemetry.setMinimumHeight(80)
        self._telemetry.verticalHeader().setDefaultSectionSize(24)
        self._telemetry.setStyleSheet(
            self._telemetry.styleSheet() +
            "QTableWidget { font-size: 12px; } "
            "QTableWidget::item { padding: 2px 4px; }"
        )
        self._telemetry.setColumnWidth(0, 42)
        self._telemetry.setColumnWidth(1, 116)
        self._telemetry.setColumnWidth(2, 64)
        self._telemetry.setColumnWidth(3, 70)
        self._telemetry.setColumnWidth(4, 64)
        header = self._telemetry.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self._telemetry_items: dict[tuple[int, str], QTableWidgetItem] = {}
        for row, joint in enumerate(JOINTS):
            self._set_static_cell(row, 0, f"{joint.index + 1:02d}")
            self._set_static_cell(row, 1, joint.name, align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            for column, key in [(2, "position"), (3, "current"), (4, "temperature"), (5, "fault")]:
                item = QTableWidgetItem("--")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._telemetry.setItem(row, column, item)
                self._telemetry_items[(row, key)] = item
        layout.addWidget(self._telemetry, 1)

    def _add_summary_cell(self, layout: QGridLayout, index: int, key: str, value: str) -> None:
        row = index
        name = QLabel(key)
        name.setObjectName("Subtle")
        val = QLabel(value)
        val.setObjectName("MetricValue")
        val.setWordWrap(True)
        layout.addWidget(name, row, 0)
        layout.addWidget(val, row, 1)
        self._summary[key] = val

    def _set_static_cell(self, row: int, column: int, text: str, *, align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter) -> None:
        item = QTableWidgetItem(text)
        item.setTextAlignment(align)
        self._telemetry.setItem(row, column, item)

    def set_current_action(self, text: str) -> None:
        self._summary["当前动作"].setText(text)

    def set_control_source(self, text: str) -> None:
        self._summary["控制源"].setText(text)

    def reset_state(self) -> None:
        self._summary["连接"].setText("未连接")
        self._summary["连接方式"].setText("--")
        self._summary["设备侧"].setText("--")
        self._summary["当前动作"].setText("--")
        self._summary["最近错误"].setText("--")
        for item in self._telemetry_items.values():
            item.setText("--")

    def set_status(self, text: str, ok: bool = True) -> None:
        self._status.setObjectName("StatusOk" if ok else "StatusBad")
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)
        full_text = f"状态：{text}"
        summary = text if len(text) <= 28 else f"{text[:26]}..."
        self._status.setText(f"状态：{summary}")
        self._status.setToolTip(full_text)

    def update_state(self, state) -> None:
        self._summary["连接"].setText("已连接" if state.connected else "未连接")
        self._summary["连接方式"].setText(_backend_label(state.backend))
        self._summary["设备侧"].setText(_side_label(state.side))
        self._summary["最近错误"].setText(state.error or "--")
        for index in range(len(JOINTS)):
            self._telemetry_items[(index, "position")].setText(_telemetry_value(state.positions, index, "°", decimals=0))
            self._telemetry_items[(index, "current")].setText(_telemetry_value(state.current_ma, index, "mA", decimals=0))
            self._telemetry_items[(index, "temperature")].setText(_telemetry_value(state.temperature_c, index, "C", decimals=0))
            self._telemetry_items[(index, "fault")].setText(_fault_value(state.fault_status, index))


class ActionLibraryPanel(QFrame):
    def __init__(
        self,
        on_action: Callable[[ActionDefinition], None],
        *,
        title: str = "动作库",
        action_names: tuple[str, ...] | None = None,
        columns: int = 4,
    ) -> None:
        super().__init__()
        self.setObjectName("Card")
        self._on_action = on_action
        self._title = title
        self._action_names = action_names
        self._max_columns = max(1, int(columns))
        self._columns = self._max_columns
        self._source_actions: list[ActionDefinition] = []
        self._buttons: list[QPushButton] = []
        self._enabled = True
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("SectionTitle")
        head.addWidget(title_label)
        head.addStretch(1)
        self._count_label = QLabel("0 个")
        self._count_label.setObjectName("Subtle")
        head.addWidget(self._count_label)
        layout.addLayout(head)

        self._progress_box = QFrame()
        self._progress_box.setStyleSheet("QFrame { background: transparent; border: none; }")
        progress_layout = QVBoxLayout(self._progress_box)
        progress_layout.setContentsMargins(0, 0, 0, 6)
        self._progress_label = QLabel("未播放")
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1000)
        self._progress_detail = QLabel("0 / 0 帧")
        self._progress_detail.setObjectName("Subtle")
        progress_layout.addWidget(self._progress_label)
        progress_layout.addWidget(self._progress_bar)
        progress_layout.addWidget(self._progress_detail)
        self._progress_box.setVisible(False)
        layout.addWidget(self._progress_box)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._scroll = scroll
        body = QWidget()
        self._body = QVBoxLayout(body)
        self._body.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

    def set_actions(self, actions: list[ActionDefinition]) -> None:
        self._source_actions = list(actions)
        self._render_actions()

    def _render_actions(self) -> None:
        scroll_position = self._scroll.verticalScrollBar().value()
        while self._body.count():
            item = self._body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            layout = item.layout()
            if layout is not None:
                while layout.count():
                    child = layout.takeAt(0)
                    child_widget = child.widget()
                    if child_widget is not None:
                        child_widget.deleteLater()
        self._buttons.clear()
        actions = list(self._source_actions)
        if self._action_names is not None:
            by_name = {action.name: action for action in actions}
            actions = [by_name[name] for name in self._action_names if name in by_name]
        self._count_label.setText(f"{len(actions)} 个")
        grouped: dict[str, list[ActionDefinition]] = {}
        for action in actions:
            grouped.setdefault(action.category or "custom", []).append(action)
        if not grouped:
            empty = QLabel("动作库为空")
            empty.setObjectName("Subtle")
            self._body.addWidget(empty)
            return
        order = ["preset", "system", "demo", "custom", "draft", "raw"]
        categories = sorted(grouped, key=lambda item: (order.index(item) if item in order else 99, item))
        for category in categories:
            label = QLabel(self._category_label(category))
            label.setStyleSheet("background: transparent; color: #405164; font-weight: 700; margin-top: 6px;")
            self._body.addWidget(label)
            grid = QGridLayout()
            grid.setHorizontalSpacing(6)
            grid.setVerticalSpacing(6)
            for index, action in enumerate(grouped[category]):
                button = QPushButton(action.title)
                button.setObjectName("ActionButton")
                button.setEnabled(self._enabled)
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                button.setToolTip(f"{action.name}\n{action.description}\n{len(action.frames)} 帧 / {_action_duration(action):.2f}s")
                button.clicked.connect(lambda _=False, selected=action: self._on_action(selected))
                self._buttons.append(button)
                grid.addWidget(button, index // self._columns, index % self._columns)
            self._body.addLayout(grid)
        self._body.addStretch(1)
        QTimer.singleShot(0, lambda value=scroll_position: self._scroll.verticalScrollBar().setValue(value))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        width = max(0, event.size().width())
        responsive_columns = 4 if width >= 960 else 3 if width >= 720 else 2 if width >= 480 else 1
        columns = min(self._max_columns, responsive_columns)
        if columns != self._columns:
            self._columns = columns
            self._render_actions()

    @staticmethod
    def _category_label(category: str) -> str:
        return {
            "preset": "预设手势",
            "system": "系统动作",
            "demo": "导入动作",
            "custom": "自定义",
            "draft": "草稿",
            "raw": "原始动作",
        }.get(category, category)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        for button in self._buttons:
            button.setEnabled(self._enabled)

    def start_progress(self, action: ActionDefinition) -> None:
        self._progress_box.setVisible(True)
        self._progress_label.setText(action.title)
        self.update_progress(0, len(action.frames) * max(1, action.loop))

    def update_progress(self, sent: int, total: int) -> None:
        total = max(0, total)
        sent = max(0, min(sent, total)) if total else max(0, sent)
        self._progress_bar.setValue(int(sent * 1000 / total) if total else 0)
        percent = int(sent * 100 / total) if total else 0
        self._progress_detail.setText(f"{sent} / {total} 帧  {percent}%")

    def finish_progress(self, text: str) -> None:
        self._progress_box.setVisible(True)
        self._progress_label.setText(text)


class JointEditor(QWidget):
    changed = Signal(list)

    # 手指分组：(组名, 起始关节索引)
    _FINGER_GROUPS = (
        ("拇指", 0),
        ("食指", 4),
        ("中指", 7),
        ("无名指", 10),
        ("小指", 13),
    )

    def __init__(self) -> None:
        super().__init__()
        self._sliders: list[QSlider] = []
        self._spins: list[QDoubleSpinBox] = []
        self._meta_labels: list[QLabel] = []
        self._updating = False

        layout = QGridLayout(self)
        layout.setColumnStretch(1, 1)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(4)

        # 构建关节索引 -> 组名的映射
        group_starts = {start: name for name, start in self._FINGER_GROUPS}
        grid_row = 0
        for joint_index, joint in enumerate(JOINTS):
            # 插入手指分组标题
            if joint_index in group_starts:
                group_label = QLabel(f"  {group_starts[joint_index]}")
                group_label.setStyleSheet(
                    "background: #f1f3f4; color: #3e444a; font-weight: 600; "
                    "font-size: 12px; border-radius: 4px; padding: 4px 8px; "
                    "margin-top: 6px; margin-bottom: 2px; "
                    "border-left: 2px solid #176b53;"
                )
                layout.addWidget(group_label, grid_row, 0, 1, 4)
                grid_row += 1

            label = QLabel(f"{joint.index + 1:02d} {joint.name}")
            label.setToolTip(f"{joint.name}：{_joint_meta_label(joint)}")
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(int(joint.min_value), int(joint.max_value))
            slider.setToolTip(f"{joint.name}：{_joint_meta_label(joint)}")
            spin = QDoubleSpinBox()
            spin.setRange(joint.min_value, joint.max_value)
            spin.setDecimals(0)
            spin.setSingleStep(1)
            spin.setMaximumWidth(88)
            spin.setToolTip(f"{joint.name}：{_joint_meta_label(joint)}")
            meta = QLabel(_joint_meta_label(joint))
            meta.setObjectName("JointMetaAccent" if joint.key.endswith("_abd") else "JointMeta")
            meta.setToolTip("该关节的运动范围和初始位置")
            slider.valueChanged.connect(lambda value, index=joint_index: self._slider_changed(index, value))
            spin.valueChanged.connect(lambda value, index=joint_index: self._spin_changed(index, value))
            layout.addWidget(label, grid_row, 0)
            layout.addWidget(slider, grid_row, 1)
            layout.addWidget(spin, grid_row, 2)
            layout.addWidget(meta, grid_row, 3)
            self._sliders.append(slider)
            self._spins.append(spin)
            self._meta_labels.append(meta)
            grid_row += 1
        self.set_positions(HOME_POSITIONS)

    def positions(self) -> list[float]:
        return [spin.value() for spin in self._spins]

    def set_positions(self, values: list[float], *, emit: bool = True) -> None:
        positions = clamp_positions(values)
        self._updating = True
        try:
            for value, slider, spin in zip(positions, self._sliders, self._spins):
                slider.setValue(int(round(value)))
                spin.setValue(float(round(value)))
        finally:
            self._updating = False
        if emit:
            self.changed.emit(self.positions())

    def set_read_only(self, read_only: bool) -> None:
        enabled = not read_only
        for widget in (*self._sliders, *self._spins):
            widget.setEnabled(enabled)

    def _slider_changed(self, index: int, value: int) -> None:
        if self._updating:
            return
        self._updating = True
        self._spins[index].setValue(float(value))
        self._updating = False
        self.changed.emit(self.positions())

    def _spin_changed(self, index: int, value: float) -> None:
        if self._updating:
            return
        self._updating = True
        self._sliders[index].setValue(int(round(value)))
        self._updating = False
        self.changed.emit(self.positions())


class O20TwinWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._positions = list(HOME_POSITIONS)
        self._side = "right"
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_positions(self, values: list[float]) -> None:
        self._positions = clamp_positions(values)
        self.update()

    def set_side(self, side: str) -> None:
        normalized = _normalize_side(side)
        if normalized == self._side:
            return
        self._side = normalized
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()

        painter.fillRect(rect, QColor("#f7f8f9"))

        painter.setPen(QPen(QColor("#e2e5e7"), 1, Qt.PenStyle.DotLine))
        for i in range(0, rect.width(), 36):
            painter.drawLine(i, 0, i, rect.height())
        for j in range(0, rect.height(), 36):
            painter.drawLine(0, j, rect.width(), j)

        cx = rect.width() * 0.52
        cy = rect.height() * 0.76
        scale = max(0.28, min(rect.width() / 720.0, rect.height() / 520.0))
        painter.save()
        painter.translate(cx, cy)
        painter.scale(scale, scale)

        painter.setBrush(QColor("#eef0f2"))
        painter.setPen(QPen(QColor("#50565d"), 2))
        painter.drawRoundedRect(QRectF(-86, -120, 172, 170), 30, 30)

        painter.setBrush(QColor("#e1e5e8"))
        painter.setPen(QPen(QColor("#687078"), 2))
        painter.drawRoundedRect(QRectF(-52, 34, 104, 80), 22, 22)

        finger_color = QColor("#68737c")
        finger_specs = [
            ("小指", 13, QPointF(72, -106), -78, 58, 43, 31, finger_color),
            ("无名", 10, QPointF(36, -126), -88, 72, 50, 36, finger_color),
            ("中指", 7, QPointF(0, -134), -92, 82, 56, 40, finger_color),
            ("食指", 4, QPointF(-38, -126), -102, 75, 52, 37, finger_color),
        ]
        for name, start_index, base, base_angle, l1, l2, l3, color in finger_specs:
            abd = self._positions[start_index]
            mcp = self._positions[start_index + 1]
            pip = self._positions[start_index + 2]
            angle = self._mirror_angle(base_angle + abd * 0.55)
            self._draw_finger(painter, name, self._mirror_point(base), angle, mcp, pip, l1, l2, l3, color)

        thumb_base = self._mirror_point(QPointF(-76, -62))
        thumb_angle = -168 + (self._positions[2] - 90) * 0.22
        thumb_bend = self._positions[0]
        thumb_tip = self._positions[1]
        self._draw_finger(painter, "拇指", thumb_base, self._mirror_angle(thumb_angle), thumb_bend, thumb_tip, 54, 42, 32, finger_color)

        painter.restore()

        # 标题文字
        painter.setPen(QColor("#202327"))
        font = self.font()
        font.setPointSize(font.pointSize() + 1)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(16, 26, f"O20 数字孪生 | {_side_label(self._side)}")
        font.setBold(False)
        font.setPointSize(font.pointSize() - 1)
        painter.setFont(font)
        painter.setPen(QColor("#676d75"))
        painter.drawText(16, 48, "16 关节实时姿态")

    def _mirror_point(self, point: QPointF) -> QPointF:
        if self._side != "left":
            return point
        return QPointF(-point.x(), point.y())

    def _mirror_angle(self, angle: float) -> float:
        return 180.0 - angle if self._side == "left" else angle

    def _draw_finger(
        self,
        painter: QPainter,
        name: str,
        base: QPointF,
        base_angle: float,
        bend_a: float,
        bend_b: float,
        length_a: float,
        length_b: float,
        length_c: float,
        color: QColor,
    ) -> None:
        angle1 = base_angle + max(0.0, min(1.0, bend_a / 180.0)) * 62.0
        angle2 = angle1 + max(0.0, min(1.0, bend_b / 180.0)) * 54.0
        angle3 = angle2 + max(0.0, min(1.0, bend_b / 180.0)) * 36.0
        points = [base]
        for angle, length in [(angle1, length_a), (angle2, length_b), (angle3, length_c)]:
            rad = angle * 3.1415926 / 180.0
            prev = points[-1]
            points.append(QPointF(prev.x() + length * math_cos(rad), prev.y() + length * math_sin(rad)))
        # 指段 - 粗圆线段
        painter.setPen(QPen(color.darker(125), 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for start, end in zip(points, points[1:]):
            painter.drawLine(start, end)
        # 高光内线
        painter.setPen(QPen(color.lighter(140), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for start, end in zip(points, points[1:]):
            painter.drawLine(start, end)
        # 关节圆点
        painter.setBrush(color.lighter(130))
        painter.setPen(QPen(color.darker(145), 2))
        for point in points:
            painter.drawEllipse(point, 7, 7)
        # 指尖高亮
        painter.setBrush(QColor("#ffffff"))
        painter.setPen(QPen(color.darker(130), 2))
        painter.drawEllipse(points[-1], 5, 5)
        # 标签
        painter.setPen(color.darker(160))
        font = painter.font()
        font.setBold(True)
        font.setPointSize(max(9, font.pointSize() - 1))
        painter.setFont(font)
        painter.drawText(points[-1] + QPointF(-16, -10), name)
        font.setBold(False)
        painter.setFont(font)


def math_cos(value: float) -> float:
    return math.cos(value)


def math_sin(value: float) -> float:
    return math.sin(value)


class UrdfTwinPanel(QFrame):
    def __init__(self, side: str = "right") -> None:
        super().__init__()
        self.setObjectName("Card")
        self._positions = list(HOME_POSITIONS)
        self._side = _normalize_side(side)
        self._web = None
        self._loaded = False
        self._view_mode = "back"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        title = QLabel("URDF 模型")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._view_buttons: dict[str, QPushButton] = {}
        for text, mode, tooltip in (
            ("手背", "back", "切到手背视角"),
            ("掌心", "palm", "切到掌心视角"),
            ("侧面", "side", "切到侧面视角"),
            ("复位", "reset", "恢复默认视角"),
        ):
            button = QPushButton(text)
            button.setObjectName("ViewButton")
            button.setToolTip(tooltip)
            button.clicked.connect(lambda _checked=False, view_mode=mode: self.set_view_mode(view_mode))
            self._view_buttons[mode] = button
            head.addWidget(button)
        self._status = QLabel("加载中")
        self._status.setObjectName("Subtle")
        head.addWidget(self._status)
        layout.addLayout(head)

        if QWebEngineView is None or QApplication.platformName() == "offscreen":
            self._status.setText("三维视图不可用，已切换姿态视图")
            fallback = QLabel("当前环境无法加载三维视图，可在“姿态视图”页查看实时姿态。")
            fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fallback.setStyleSheet("background: #eef3f7; border: 1px solid #d6e0ea; border-radius: 8px; color: #657385;")
            layout.addWidget(fallback, 1)
            return

        html = self._render_html()
        if html is None:
            self._status.setText("URDF 资源缺失")
            fallback = QLabel("未找到 URDF/STL 资源\n请检查 resources/urdf/model 目录")
            fallback.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fallback.setWordWrap(True)
            fallback.setStyleSheet(
                "background: #fff8e8; border: 1px solid #d6a84b; border-radius: 6px; "
                "color: #704f16; font-size: 13px; padding: 20px;"
            )
            layout.addWidget(fallback, 1)
            return

        self._web = QWebEngineView()
        settings = self._web.settings()
        if QWebEngineSettings is not None:
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self._web.loadFinished.connect(self._on_loaded)
        self._web.setHtml(html, QUrl.fromLocalFile(str(resolve_project_path("resources/urdf").resolve()) + "/"))
        layout.addWidget(self._web, 1)

    def set_positions(self, values: list[float]) -> None:
        self._positions = clamp_positions(values)
        self._push_positions()

    def set_side(self, side: str) -> None:
        normalized = _normalize_side(side)
        if normalized == self._side:
            # 周期状态刷新每秒都会回传同一侧别，重复推送会触发 JS 重置用户视角。
            return
        self._side = normalized
        self._push_side()

    def set_view_mode(self, mode: str) -> None:
        self._view_mode = mode if mode in {"back", "palm", "side"} else "back"
        self._push_view_mode()

    def _on_loaded(self, ok: bool) -> None:
        self._loaded = ok
        self._status.setText(f"已加载 | {_side_label(self._side)}" if ok else "加载失败")
        self._push_side()
        self._push_positions()
        self._push_view_mode()

    def _push_positions(self) -> None:
        if self._web is None:
            return
        payload = json.dumps([round(value, 3) for value in self._positions], ensure_ascii=False)
        self._web.page().runJavaScript(f"window.setO20Positions && window.setO20Positions({payload});")

    def _push_side(self) -> None:
        if self._web is None:
            self._status.setText(f"姿态视图 | {_side_label(self._side)}")
            return
        payload = json.dumps(self._side)
        self._web.page().runJavaScript(f"window.setO20Side && window.setO20Side({payload});")
        if self._loaded:
            self._status.setText(f"已加载 | {_side_label(self._side)}")
        self._push_view_mode()

    def _push_view_mode(self) -> None:
        if self._web is None:
            return
        payload = json.dumps(self._view_mode)
        self._web.page().runJavaScript(f"window.setO20ViewMode && window.setO20ViewMode({payload});")

    def _render_html(self) -> str | None:
        urdf_path = resolve_project_path("resources/urdf/model/urdf/R20V10.6(完整)-jian24.urdf")
        mesh_dir = resolve_project_path("resources/urdf/model/meshes")
        script_path = resolve_project_path("resources/urdf/urdf_viewer.js")
        if not (urdf_path.exists() and mesh_dir.exists() and script_path.exists()):
            return None
        urdf_text = urdf_path.read_text(encoding="utf-8", errors="ignore")
        mesh_base = QUrl.fromLocalFile(str(mesh_dir.resolve()) + "/").toString()
        script_url = QUrl.fromLocalFile(str(script_path.resolve())).toString()
        model_payload = json.dumps({"model": {"urdf": urdf_text, "mesh_base": mesh_base}}, ensure_ascii=False)
        model_payload_b64 = base64.b64encode(model_payload.encode("utf-8")).decode("ascii")
        side_payload = json.dumps(self._side)
        return f"""
<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <style>
    html, body {{ margin: 0; width: 100%; height: 100%; overflow: hidden; background: #eef3f7; }}
    #canvas {{ width: 100vw; height: 100vh; display: block; }}
    #status {{
      position: fixed; left: 14px; top: 12px; padding: 6px 10px;
      border-radius: 6px; background: rgba(255,255,255,0.86);
      color: #314155; font: 13px "Microsoft YaHei UI", sans-serif;
    }}
  </style>
</head>
<body>
  <canvas id="canvas"></canvas>
  <div id="status">模型加载中</div>
  <script>
    const modelPayload = JSON.parse(new TextDecoder().decode(Uint8Array.from(atob("{model_payload_b64}"), c => c.charCodeAt(0))));
    const nativeFetch = window.fetch.bind(window);
    window.fetch = (url, options) => {{
      const text = String(url);
      if (text === "/api/urdf/model" || text.endsWith("/api/urdf/model")) {{
        return Promise.resolve(new Response(JSON.stringify(modelPayload), {{
          status: 200,
          headers: {{ "Content-Type": "application/json" }}
        }}));
      }}
      return nativeFetch(url, options);
    }};
  </script>
  <script src="{script_url}"></script>
  <script>
	    const statusEl = document.getElementById("status");
	    let viewer = null;
	    let latestPositions = Array(16).fill(0);
	    let latestSide = {side_payload};
	    let latestViewMode = "back";
	    window.setO20Positions = (positions) => {{
	      if (Array.isArray(positions)) {{
	        latestPositions = positions;
	        if (viewer) viewer.setJointPositions(positions);
	      }}
	    }};
	    window.setO20Side = (side) => {{
	      latestSide = side === "left" ? "left" : "right";
	      if (viewer) viewer.setSide(latestSide);
	      applyViewMode(latestViewMode);
	    }};
	    window.setO20ViewMode = (mode) => {{
	      applyViewMode(mode);
	    }};
	    function applyViewMode(mode) {{
	      latestViewMode = ["back", "palm", "side"].includes(mode) ? mode : "back";
	      if (!viewer) return;
	      const presets = {{
	        back: {{ yaw: latestSide === "left" ? 2.59 : -0.55, pitch: 0.34, distance: 0.68 }},
	        palm: {{ yaw: latestSide === "left" ? -0.55 : 2.59, pitch: 0.28, distance: 0.68 }},
	        side: {{ yaw: latestSide === "left" ? 1.35 : -1.35, pitch: 0.24, distance: 0.72 }},
	      }};
	      const preset = presets[latestViewMode];
	      viewer.yaw = preset.yaw;
	      viewer.pitch = preset.pitch;
	      viewer.distance = preset.distance;
	      viewer.target = [0, 0, 0.045];
	    }}
	    async function boot() {{
	      try {{
	        viewer = new O20UrdfViewer(document.getElementById("canvas"), {{
	          autoRotate: false,
	          rootPitch: 0,
	          side: latestSide,
	          yaw: -0.55,
	          leftYaw: 2.59,
	          pitch: 0.34,
	          distance: 0.68
	        }});
        viewer.target = [0, 0, 0.045];
        await viewer.load();
	        viewer.setJointPositions(latestPositions);
	        viewer.setSide(latestSide);
	        applyViewMode(latestViewMode);
	        const meshCount = viewer.linkMeshes ? viewer.linkMeshes.size : 0;
	        const linkCount = viewer.links ? viewer.links.size : 0;
	        const jointCount = viewer.joints ? viewer.joints.length : 0;
	        statusEl.textContent = `模型就绪 | ${{latestSide === "left" ? "左手" : "右手"}} | 网格 ${{meshCount}}/${{linkCount}} | 关节 ${{jointCount}}`;
        requestAnimationFrame(loop);
      }} catch (error) {{
        statusEl.textContent = "模型加载失败：" + (error && error.message ? error.message : error);
      }}
    }}
    function loop(time) {{
      if (!viewer) return;
      viewer.render(time);
      requestAnimationFrame(loop);
    }}
    boot();
  </script>
</body>
</html>
"""


class _MacroQueueMixin:
    """MacroDialog / MacroPanel 共享的宏队列管理逻辑。"""

    _macro: MacroService
    _queue: QListWidget
    _action_list: QListWidget
    _repeat: QSpinBox

    def _add_selected(self) -> None:
        item = self._action_list.currentItem()
        if item is None:
            return
        action_name, kind, title = item.data(Qt.ItemDataRole.UserRole)
        self._macro.add_step(
            MacroStep(
                action_name=action_name,
                action_type="preset" if kind == "预设" else "trajectory",
                label=title,
                repeat=self._repeat.value(),
            )
        )
        self._refresh_queue()

    def _selected_queue_index(self) -> int:
        row = self._queue.currentRow()
        return row if row >= 0 else -1

    def _move_up(self) -> None:
        row = self._selected_queue_index()
        if row < 0:
            return
        self._macro.move_up(row)
        self._refresh_queue(max(0, row - 1))

    def _move_down(self) -> None:
        row = self._selected_queue_index()
        if row < 0:
            return
        self._macro.move_down(row)
        self._refresh_queue(min(len(self._macro.steps) - 1, row + 1))

    def _remove(self) -> None:
        row = self._selected_queue_index()
        if row < 0:
            return
        self._macro.remove_step(row)
        self._refresh_queue(min(len(self._macro.steps) - 1, row))

    def _clear(self) -> None:
        self._macro.clear()
        self._refresh_queue()

    def _refresh_queue(self, select_row: int | None = None) -> None:
        self._queue.clear()
        for step in self._macro.steps:
            kind = "预设" if step.action_type == "preset" else "轨迹"
            self._queue.addItem(f"{kind} · {step.label} x {step.repeat}")
        if select_row is not None and select_row >= 0:
            self._queue.setCurrentRow(select_row)


class MacroDialog(_MacroQueueMixin, QDialog):
    def __init__(
        self,
        parent: QWidget,
        actions: list[ActionDefinition],
        execute_callback: Callable[[MacroService], None],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("宏")
        available = parent.screen().availableGeometry()
        self.resize(min(760, max(320, available.width() - 32)), min(500, max(300, available.height() - 32)))
        self._actions = actions
        self._macro = MacroService()
        self._execute_callback = execute_callback

        layout = QVBoxLayout(self)
        body = QGridLayout()
        layout.addLayout(body, 1)
        body.addWidget(QLabel("动作库"), 0, 0)
        body.addWidget(QLabel("宏队列"), 0, 2)

        self._action_list = QListWidget()
        for action in actions:
            kind = "预设" if action.category in {"preset", "system", "demo"} else "轨迹"
            item = QListWidgetItem(f"{kind} · {action.title}")
            item.setData(Qt.ItemDataRole.UserRole, (action.name, kind, action.title))
            self._action_list.addItem(item)
        body.addWidget(self._action_list, 1, 0)

        middle = QVBoxLayout()
        self._repeat = QSpinBox()
        self._repeat.setRange(1, 20)
        self._repeat.setValue(1)
        add_btn = QPushButton("添加 ->")
        add_btn.clicked.connect(self._add_selected)
        middle.addWidget(QLabel("重复次数"))
        middle.addWidget(self._repeat)
        middle.addWidget(add_btn)
        middle.addStretch(1)
        body.addLayout(middle, 1, 1)

        self._queue = QListWidget()
        body.addWidget(self._queue, 1, 2)

        queue_actions = QHBoxLayout()
        for label, handler in [
            ("上移", self._move_up),
            ("下移", self._move_down),
            ("删除", self._remove),
            ("清空", self._clear),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(handler)
            queue_actions.addWidget(btn)
        queue_actions.addStretch(1)
        layout.addLayout(queue_actions)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        execute_btn = QPushButton("执行宏")
        execute_btn.setObjectName("Primary")
        execute_btn.clicked.connect(lambda: self._execute_callback(self._macro))
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        bottom.addWidget(execute_btn)
        bottom.addWidget(close_btn)
        layout.addLayout(bottom)

class MacroPanel(_MacroQueueMixin, QFrame):
    def __init__(
        self,
        execute_callback: Callable[[MacroService], None],
    ) -> None:
        super().__init__()
        self.setObjectName("Card")
        self._actions: list[ActionDefinition] = []
        self._macro = MacroService()
        self._execute_callback = execute_callback

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        title = QLabel("宏")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        body = QGridLayout()
        body.setColumnStretch(0, 3)
        body.setColumnStretch(2, 3)
        layout.addLayout(body, 1)
        body.addWidget(QLabel("动作库"), 0, 0)
        body.addWidget(QLabel("宏队列"), 0, 2)

        self._action_list = QListWidget()
        body.addWidget(self._action_list, 1, 0)

        middle = QVBoxLayout()
        self._repeat = QSpinBox()
        self._repeat.setRange(1, 20)
        self._repeat.setValue(1)
        add_btn = QPushButton("添加 ->")
        add_btn.clicked.connect(self._add_selected)
        middle.addWidget(QLabel("重复次数"))
        middle.addWidget(self._repeat)
        middle.addWidget(add_btn)
        middle.addStretch(1)
        body.addLayout(middle, 1, 1)

        self._queue = QListWidget()
        body.addWidget(self._queue, 1, 2)

        queue_actions = QHBoxLayout()
        for label, handler in [
            ("上移", self._move_up),
            ("下移", self._move_down),
            ("删除", self._remove),
            ("清空", self._clear),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(handler)
            queue_actions.addWidget(btn)
        queue_actions.addStretch(1)
        self._execute_btn = QPushButton("执行宏")
        self._execute_btn.setObjectName("Primary")
        self._execute_btn.clicked.connect(lambda: self._execute_callback(self._macro))
        queue_actions.addWidget(self._execute_btn)
        layout.addLayout(queue_actions)

    def set_actions(self, actions: list[ActionDefinition]) -> None:
        self._actions = list(actions)
        self._action_list.clear()
        for action in self._actions:
            kind = "预设" if action.category in {"preset", "system", "demo"} else "轨迹"
            item = QListWidgetItem(f"{kind} · {action.title}")
            item.setData(Qt.ItemDataRole.UserRole, (action.name, kind, action.title))
            self._action_list.addItem(item)

    def set_enabled(self, enabled: bool) -> None:
        self.setEnabled(enabled)

class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget, config: AppConfig) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self._config = copy.deepcopy(config)

        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)

        conn_header = QLabel("连接参数")
        conn_header.setObjectName("SectionTitle")
        layout.addWidget(conn_header)
        conn = QFormLayout()
        self._backend = QComboBox()
        _populate_combo(self._backend, BACKEND_OPTIONS, config.o20.backend)
        self._side = QComboBox()
        _populate_combo(self._side, SIDE_OPTIONS, config.o20.side)
        self._sdk_root = QLineEdit(config.o20.sdk_root)
        self._device = QSpinBox()
        self._device.setRange(0, 8)
        self._device.setValue(config.o20.canfd_device)
        self._speed = QSpinBox()
        self._speed.setRange(0, 130)
        self._speed.setValue(config.o20.default_speed)
        conn.addRow("连接方式", self._backend)
        conn.addRow("手型", self._side)
        conn.addRow("扩展路径", self._sdk_root)
        conn.addRow("CANFD 设备号", self._device)
        conn.addRow("默认速度", self._speed)
        layout.addLayout(conn)

        safety_header = QLabel("安全防护")
        safety_header.setObjectName("SectionTitle")
        layout.addWidget(safety_header)
        safety = QFormLayout()
        self._clamp = QCheckBox("启用逐帧步长保护")
        self._clamp.setChecked(config.safety.clamp_positions)
        self._puppet_safe = QCheckBox("启用避让姿态保护")
        self._puppet_safe.setChecked(config.safety.puppet_safe_mode)
        self._max_step = QDoubleSpinBox()
        self._max_step.setRange(1.0, 1000.0)
        self._max_step.setDecimals(1)
        self._max_step.setValue(config.safety.max_step_per_frame)
        self._min_dt = QDoubleSpinBox()
        self._min_dt.setRange(0.005, 1.0)
        self._min_dt.setDecimals(3)
        self._min_dt.setValue(config.safety.min_frame_dt_s)
        self._current_enabled = QCheckBox("启用电流保护")
        self._current_enabled.setChecked(config.safety.current_protection_enabled)
        self._max_current = QDoubleSpinBox()
        self._max_current.setRange(0.0, 10000.0)
        self._max_current.setDecimals(1)
        self._max_current.setValue(config.safety.max_current_ma)
        self._temp_enabled = QCheckBox("启用温度保护")
        self._temp_enabled.setChecked(config.safety.temperature_protection_enabled)
        self._max_temp = QDoubleSpinBox()
        self._max_temp.setRange(0.0, 120.0)
        self._max_temp.setDecimals(1)
        self._max_temp.setValue(config.safety.max_temperature_c)
        self._stop_on_read_error = QCheckBox("读数缺失时停止")
        self._stop_on_read_error.setChecked(config.safety.stop_on_read_error)
        self._return_home = QCheckBox("停止/失败时低速回初始")
        self._return_home.setChecked(config.safety.return_home_on_stop)
        self._return_home_speed = QSpinBox()
        self._return_home_speed.setRange(0, 130)
        self._return_home_speed.setValue(config.safety.return_home_speed)
        safety.addRow(self._clamp)
        safety.addRow(self._puppet_safe)
        safety.addRow("单帧最大变化", self._max_step)
        safety.addRow("最小发送间隔(s)", self._min_dt)
        safety.addRow(self._current_enabled)
        safety.addRow("最大电流(mA)", self._max_current)
        safety.addRow(self._temp_enabled)
        safety.addRow("最高温度(C)", self._max_temp)
        safety.addRow(self._stop_on_read_error)
        safety.addRow(self._return_home)
        safety.addRow("回初始速度", self._return_home_speed)
        layout.addLayout(safety)

        camera_header = QLabel("摄像头 / 手势识别")
        camera_header.setObjectName("SectionTitle")
        layout.addWidget(camera_header)
        camera = QFormLayout()
        self._camera_index = QSpinBox()
        self._camera_index.setRange(0, 16)
        self._camera_index.setValue(config.camera.camera_index)
        self._mirror = QCheckBox("镜像画面")
        self._mirror.setChecked(config.camera.mirror)
        self._camera_fps = QDoubleSpinBox()
        self._camera_fps.setRange(1.0, 60.0)
        self._camera_fps.setDecimals(1)
        self._camera_fps.setValue(config.camera.detection_fps)
        camera.addRow("摄像头编号", self._camera_index)
        camera.addRow(self._mirror)
        camera.addRow("识别 FPS", self._camera_fps)
        layout.addLayout(camera)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        outer.addWidget(buttons)

        available = parent.screen().availableGeometry()
        self.resize(min(560, max(300, available.width() - 32)), min(680, max(320, available.height() - 32)))

    def result_config(self) -> AppConfig:
        config = copy.deepcopy(self._config)
        config.o20.backend = _combo_value(self._backend)
        config.o20.side = _combo_value(self._side)
        config.o20.sdk_root = self._sdk_root.text().strip()
        config.o20.canfd_device = self._device.value()
        config.o20.default_speed = self._speed.value()
        config.safety.clamp_positions = self._clamp.isChecked()
        config.safety.puppet_safe_mode = self._puppet_safe.isChecked()
        config.safety.max_step_per_frame = self._max_step.value()
        config.safety.min_frame_dt_s = self._min_dt.value()
        config.safety.current_protection_enabled = self._current_enabled.isChecked()
        config.safety.max_current_ma = self._max_current.value()
        config.safety.temperature_protection_enabled = self._temp_enabled.isChecked()
        config.safety.max_temperature_c = self._max_temp.value()
        config.safety.stop_on_read_error = self._stop_on_read_error.isChecked()
        config.safety.return_home_on_stop = self._return_home.isChecked()
        config.safety.return_home_speed = self._return_home_speed.value()
        config.camera.camera_index = self._camera_index.value()
        config.camera.mirror = self._mirror.isChecked()
        config.camera.detection_fps = self._camera_fps.value()
        return config


class CameraPreviewPanel(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("Card")
        self._mirror = False
        self._last_frame_at = 0.0
        self._fps_ema = 0.0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        title = QLabel("手势识别")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._gesture = QLabel("手势：--")
        self._gesture.setStyleSheet("background: transparent; color: #176b53; font-size: 16px; font-weight: 600;")
        head.addWidget(self._gesture)
        layout.addLayout(head)
        self._image = QLabel("<center><span style='color:#6b7280'>摄像头未启动</span></center>")
        self._image.setMinimumHeight(100)
        self._image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image.setStyleSheet("background: #eef0f2; border: 1px solid #d7dadd; border-radius: 5px; color: #676d75;")
        layout.addWidget(self._image, 1)
        self._status = QLabel("识别状态：等待摄像头")
        self._status.setObjectName("Subtle")
        layout.addWidget(self._status)

    def set_mirror(self, mirror: bool) -> None:
        self._mirror = mirror

    def on_frame(self, bgr, detection) -> None:
        if camera_mod.cv2 is None:
            self._status.setText(camera_mod.camera_dependency_error())
            return
        annotated = camera_mod.annotate_hand_overlay(bgr, detection, mirrored=False)
        rgb = camera_mod.cv2.cvtColor(annotated, camera_mod.cv2.COLOR_BGR2RGB)
        height, width, _ = rgb.shape
        image = QImage(rgb.data, width, height, width * 3, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(image).scaled(
            max(self._image.width(), 1),
            max(self._image.height(), 1),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._image.setPixmap(pixmap)
        gesture = getattr(detection, "gesture", None) if detection else None
        handedness = getattr(detection, "handedness", "") if detection else ""
        now = time.monotonic()
        if self._last_frame_at > 0:
            instant_fps = 1.0 / max(now - self._last_frame_at, 1e-6)
            self._fps_ema = instant_fps if self._fps_ema <= 0 else self._fps_ema * 0.85 + instant_fps * 0.15
        self._last_frame_at = now
        self._gesture.setText(f"手势：{_gesture_display(gesture)}")
        fps_text = f"{self._fps_ema:.1f}fps" if self._fps_ema > 0 else "--fps"
        self._status.setText(f"识别状态：{handedness or '--'} | {_gesture_display(gesture)} | {fps_text}")

    def on_camera_stopped(self) -> None:
        self._gesture.setText("手势：--")
        self._image.clear()
        self._image.setText("<center><span style='color:#6b7280'>摄像头未启动</span></center>")
        self._status.setText("识别状态：等待摄像头")
        self._last_frame_at = 0.0
        self._fps_ema = 0.0


class RPSPanel(QFrame):
    def __init__(self, play_callback: Callable[[str], None]) -> None:
        super().__init__()
        self.setObjectName("Card")
        self._play_callback = play_callback
        self._mirror = False
        self._latest_frame_detection = None
        self._frame_id = 0
        self._thread: RPSTask | None = None
        self._game_generation = 0
        self._wins = 0
        self._losses = 0
        self._draws = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        title = QLabel("猜拳")
        title.setObjectName("SectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        self._score = QLabel("胜:0 负:0 平:0")
        head.addWidget(self._score)
        self._start_btn = QPushButton("开始")
        self._start_btn.setObjectName("Primary")
        self._start_btn.clicked.connect(self._toggle)
        head.addWidget(self._start_btn)
        layout.addLayout(head)

        self._image = QLabel("<center><span style='color:#6b7280;font-size:14px'>摄像头未启动<br><small>先启动摄像头再开始猜拳</small></span></center>")
        self._image.setMinimumHeight(100)
        self._image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image.setStyleSheet(
            "background: #eef0f2; border: 1px solid #d7dadd; "
            "border-radius: 5px; color: #676d75;"
        )
        layout.addWidget(self._image, 1)
        self._detected = QLabel("检测到手势：--")
        self._detected.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._detected)
        self._result = QLabel("做出石头 / 布 / 剪刀，O20 会出克制动作")
        self._result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._result.setStyleSheet(
            "background: transparent; font-size: 14px; font-weight: 600; "
            "color: #30343b; padding: 6px 0;"
        )
        layout.addWidget(self._result)

    def set_mirror(self, mirror: bool) -> None:
        self._mirror = mirror

    def on_frame(self, bgr, detection) -> None:
        self._frame_id += 1
        self._latest_frame_detection = (
            self._frame_id,
            time.monotonic(),
            bgr,
            detection,
        )
        if camera_mod.cv2 is None:
            return
        annotated = camera_mod.annotate_hand_overlay(bgr, detection, mirrored=False)
        rgb = camera_mod.cv2.cvtColor(annotated, camera_mod.cv2.COLOR_BGR2RGB)
        height, width, _ = rgb.shape
        image = QImage(rgb.data, width, height, width * 3, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(image).scaled(
            max(self._image.width(), 1),
            max(self._image.height(), 1),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._image.setPixmap(pixmap)
        gesture = getattr(detection, "gesture", None) if detection else None
        self._detected.setText(f"检测到手势：{_gesture_display(gesture)}")

    def on_camera_stopped(self) -> None:
        self._latest_frame_detection = None
        self._image.clear()
        self._image.setText("<center><span style='color:#6b7280;font-size:14px'>摄像头未启动<br><small>点击上方按钮开启</small></span></center>")
        self._detected.setText("检测到手势：--")
        self._stop_game()

    def _current_frame(self):
        return self._latest_frame_detection

    def _toggle(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._stop_game()
        else:
            self._start_game()

    def _start_game(self) -> None:
        if self._latest_frame_detection is None:
            self._result.setText("先启动摄像头")
            return
        self._game_generation += 1
        generation = self._game_generation
        task = RPSTask(self._current_frame)
        self._thread = task
        task.result_ready.connect(
            lambda player, computer, outcome, task=task, generation=generation: self._on_result(
                task, generation, player, computer, outcome
            )
        )
        task.failed.connect(
            lambda text, task=task, generation=generation: self._on_failed(task, generation, text)
        )
        task.finished.connect(lambda task=task: self._cleanup_thread(task))
        task.start()
        self._start_btn.setText("停止")
        self._result.setText("识别中，保持手势稳定")

    def _stop_game(self) -> None:
        self._game_generation += 1
        task = self._thread
        if task is not None:
            task.stop()
            task.quit()
            if task.wait(800):
                self._cleanup_thread(task)
        self._start_btn.setText("开始")

    def _task_is_current(self, task: RPSTask, generation: int) -> bool:
        return task is self._thread and generation == self._game_generation

    def _on_result(
        self,
        task: RPSTask,
        generation: int,
        player: str,
        computer: str,
        outcome: str,
    ) -> None:
        if not self._task_is_current(task, generation):
            return
        self._losses += 1 if outcome == "你输了" else 0
        self._wins += 1 if outcome == "你赢了" else 0
        self._draws += 1 if outcome == "平局" else 0
        self._score.setText(f"胜:{self._wins} 负:{self._losses} 平:{self._draws}")
        self._result.setText(
            f"你出 {_gesture_display(player)}，O20 出 {_gesture_display(computer)}：{outcome}"
        )
        self._start_btn.setText("开始")
        action_name = RPS_COUNTER_ACTION.get(player, ("", ""))[1]
        if action_name:
            self._play_callback(action_name)

    def _on_failed(self, task: RPSTask, generation: int, text: str) -> None:
        if not self._task_is_current(task, generation):
            return
        self._start_btn.setText("开始")
        self._result.setText(text)

    def _cleanup_thread(self, task: RPSTask) -> None:
        if self._thread is task:
            self._thread = None


class MainWindow(QMainWindow):
    def __init__(self, config_path: Path = DEFAULT_CONFIG_PATH) -> None:
        super().__init__()
        self._config_path = config_path
        self._config = load_app_config(config_path)
        self._actions_path = resolve_action_library_path(
            self._config.action_library.path,
            data_root=self._config_path.parent,
        )
        self._actions: list[ActionDefinition] = []
        self._backend: O20Backend | None = None
        self._backend_generation = 0
        self._connect_task: ConnectTask | None = None
        self._disconnect_task: DisconnectTask | None = None
        self._disconnect_requested = False
        self._disconnect_log_result = False
        self._connect_after_disconnect = False
        self._closing = False
        self._state_task: StateReadTask | None = None
        self._state_tasks: set[StateReadTask] = set()
        self._scan_task: ScanTask | None = None
        self._action_task: ActionTask | None = None
        self._live_send_thread: LiveSendThread | None = None
        self._user_stop_waiting_for_send = False
        self._stop_event = threading.Event()
        self._camera_service: camera_mod.CameraService | None = None
        self._camera_start_task: CameraStartTask | None = None
        self._camera_thread: CameraThread | None = None
        self._camera_stop_task: CameraStopTask | None = None
        self._camera_finish_status: str | None = None
        self._latest_state = None
        self._latest_state_at = 0.0
        self._teleop_last_pose: list[float] | None = None
        self._teleop_last_sent_pose: list[float] | None = None
        self._teleop_last_send_at = 0.0
        self._teleop_last_status = ""
        self._manual_live_last_send_at = 0.0
        self._manual_live_pending_positions: list[float] | None = None
        self._syncing_joint_editor = False
        self._manual_editor_dirty = False
        self._control_generation = 0
        self._set_control_source("idle", "空闲")
        self._last_sent_positions: list[float] | None = None
        self._last_step_limit_log_at = 0.0
        self._runtime_root = self._config_path.parent
        self._log_path = self._runtime_root / "logs" / f"console-{datetime.now():%Y%m%d}.log"

        self.setWindowTitle(f"{self._config.ui.window_title} v{__version__}")
        self.setStyleSheet(APP_STYLE)
        self._build_ui()
        self._fit_initial_geometry()
        self._update_control_badge()
        self._load_actions()
        self._set_backend_status("未连接", ok=True)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh_state)
        self._timer.start()
        self._manual_live_timer = QTimer(self)
        self._manual_live_timer.setSingleShot(True)
        self._manual_live_timer.timeout.connect(self._flush_manual_live_positions)

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 10, 12, 6)
        outer.setSpacing(8)

        toolbar, toolbar_layout = _card()
        toolbar.setObjectName("Toolbar")
        toolbar_layout.setSpacing(8)
        toolbar_layout.setContentsMargins(12, 8, 12, 8)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        product_label = QLabel("Xbotics O20")
        product_label.setObjectName("ToolbarTitle")
        status_row.addWidget(product_label)

        self._backend_combo = QComboBox()
        _populate_combo(self._backend_combo, BACKEND_OPTIONS, self._config.o20.backend)
        self._side_combo = QComboBox()
        _populate_combo(self._side_combo, SIDE_OPTIONS, self._config.o20.side)
        self._device_spin = QSpinBox()
        self._device_spin.setRange(0, 8)
        self._device_spin.setValue(self._config.o20.canfd_device)
        self._speed_spin = QSpinBox()
        self._speed_spin.setRange(0, 130)
        self._speed_spin.setValue(self._config.o20.default_speed)
        self._connect_btn = QPushButton("连接")
        self._connect_btn.setObjectName("Primary")
        self._connect_btn.clicked.connect(self._connect_backend)
        self._settings_btn = QPushButton("设置")
        self._settings_btn.clicked.connect(self._show_settings)
        self._import_demo_btn = QPushButton("导入动作")
        self._import_demo_btn.setToolTip("从 txt 动作目录导入到当前动作库")
        self._import_demo_btn.clicked.connect(self._import_txt_actions)
        self._macro_btn = QPushButton("宏")
        self._macro_btn.clicked.connect(self._show_macro_dialog)
        self._read_btn = QPushButton("刷新")
        self._read_btn.clicked.connect(self._refresh_state)
        self._scan_btn = QPushButton("诊断")
        self._scan_btn.clicked.connect(self._scan_environment)
        self._stop_btn = QPushButton("停止")
        self._stop_btn.setObjectName("Danger")
        self._stop_btn.clicked.connect(self._request_stop)
        self._status_dot = QLabel("●")
        self._status_dot.setObjectName("ConnectionDot")
        self._status_dot.setToolTip("设备连接状态")
        self._backend_status = QLabel()
        self._backend_status.setObjectName("StatusOk")
        self._backend_status.setMinimumWidth(72)
        self._backend_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._control_badge = QLabel("控制：空闲")
        self._control_badge.setObjectName("BadgeMuted")
        self._control_badge.setToolTip("当前没有持续发送源，滑块可编辑目标姿态")

        status_row.addWidget(self._status_dot)
        status_row.addWidget(self._backend_status, 1)
        status_row.addWidget(self._control_badge)
        status_row.addWidget(self._settings_btn)
        toolbar_layout.addLayout(status_row)

        connection_grid = QGridLayout()
        connection_grid.setContentsMargins(0, 0, 0, 0)
        connection_grid.setHorizontalSpacing(8)
        connection_grid.setVerticalSpacing(6)
        connection_grid.addWidget(QLabel("模式"), 0, 0)
        connection_grid.addWidget(self._backend_combo, 0, 1)
        connection_grid.addWidget(QLabel("侧别"), 0, 2)
        connection_grid.addWidget(self._side_combo, 0, 3)
        connection_grid.addWidget(self._connect_btn, 0, 4)
        connection_grid.addWidget(self._stop_btn, 0, 5)
        connection_grid.addWidget(QLabel("设备号"), 1, 0)
        connection_grid.addWidget(self._device_spin, 1, 1)
        connection_grid.addWidget(QLabel("速度"), 1, 2)
        connection_grid.addWidget(self._speed_spin, 1, 3)
        connection_grid.setColumnStretch(6, 1)
        toolbar_layout.addLayout(connection_grid)
        outer.addWidget(toolbar)

        self._info_panel = InfoPanel()
        self._manual_panel = self._build_manual_tab()
        model_page = self._build_twin_tab()
        log_page = self._build_log_panel()
        self._action_panel = ActionLibraryPanel(self._run_action, title="预设手势", columns=4)
        self._camera_preview = CameraPreviewPanel()
        self._rps_panel = RPSPanel(self._play_action_by_name)
        self._macro_panel = MacroPanel(self._execute_macro)
        self._camera_preview.set_mirror(self._config.camera.mirror)
        self._rps_panel.set_mirror(self._config.camera.mirror)

        status_page = QWidget()
        status_layout = QVBoxLayout(status_page)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(8)
        status_actions = QHBoxLayout()
        status_actions.addWidget(self._read_btn)
        status_actions.addWidget(self._scan_btn)
        status_actions.addStretch(1)
        status_layout.addLayout(status_actions)
        status_layout.addWidget(self._info_panel, 1)

        actions_page = QWidget()
        self._actions_page = actions_page
        actions_layout = QVBoxLayout(actions_page)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(8)
        action_tools = QHBoxLayout()
        action_tools.addWidget(self._import_demo_btn)
        action_tools.addWidget(self._macro_btn)
        action_tools.addStretch(1)
        actions_layout.addLayout(action_tools)
        self._action_tabs = QTabWidget()
        self._action_tabs.addTab(self._action_panel, "预设动作")
        self._action_tabs.addTab(self._macro_panel, "宏")
        actions_layout.addWidget(self._action_tabs, 1)

        vision_page = QWidget()
        vision_layout = QVBoxLayout(vision_page)
        vision_layout.setContentsMargins(0, 0, 0, 0)
        vision_layout.setSpacing(8)
        vision_layout.addWidget(self._build_camera_bar())
        self._vision_tabs = QTabWidget()
        self._vision_tabs.addTab(self._camera_preview, "手势识别")
        self._vision_tabs.addTab(self._rps_panel, "猜拳")
        vision_layout.addWidget(self._vision_tabs, 1)

        self._workspace_tabs = QTabWidget()
        self._workspace_tabs.setObjectName("WorkspaceTabs")
        self._workspace_tabs.addTab(_scrollable_page(status_page), "状态")
        self._workspace_tabs.addTab(self._manual_panel, "关节")
        self._workspace_tabs.addTab(_scrollable_page(model_page), "模型")
        self._workspace_tabs.addTab(actions_page, "动作")
        self._workspace_tabs.addTab(_scrollable_page(vision_page), "视觉")
        self._workspace_tabs.addTab(log_page, "日志")
        outer.addWidget(self._workspace_tabs, 1)

        self._side_combo.currentIndexChanged.connect(self._on_side_changed)
        self._apply_side_to_visual(self._config.o20.side, update_combo=True)

        status_bar = self.statusBar()
        status_bar.showMessage(f"v{__version__}  |  就绪")

        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self._show_settings)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self._refresh_state)
        QShortcut(QKeySequence("Escape"), self, activated=lambda: self._request_stop(log=True))

    def _fit_initial_geometry(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            self.setMinimumSize(640, 360)
            self.resize(self._config.ui.window_width, self._config.ui.window_height)
            return

        available = screen.availableGeometry()
        max_width = max(320, available.width() - 24)
        max_height = max(240, available.height() - 24)
        self.setMinimumSize(min(640, max_width), min(360, max_height))
        width = min(self._config.ui.window_width, max_width)
        height = min(self._config.ui.window_height, max_height)
        self.resize(width, height)
        self.move(
            available.x() + max(0, (available.width() - width) // 2),
            available.y() + max(0, (available.height() - height) // 2),
        )

    def _build_twin_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        visual_tabs = QTabWidget()
        self._urdf_twin = UrdfTwinPanel(side=self._config.o20.side)
        self._twin = O20TwinWidget()
        self._twin.set_side(self._config.o20.side)
        visual_tabs.addTab(self._urdf_twin, "三维")
        visual_tabs.addTab(self._twin, "二维")
        layout.addWidget(visual_tabs, 1)
        panel, panel_layout = _card("20 位姿态数据")
        self._public20_text = QTextEdit()
        self._public20_text.setReadOnly(True)
        self._public20_text.setMaximumHeight(64)
        panel_layout.addWidget(self._public20_text)
        layout.addWidget(panel)
        self._apply_positions_to_visual(HOME_POSITIONS)
        return tab

    def _build_log_panel(self) -> QWidget:
        panel, layout = _card("运行日志")
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setStyleSheet(
            "QTextEdit { font-family: 'Cascadia Code', 'Consolas', 'Microsoft YaHei UI', monospace; "
            "font-size: 12px; background: #ffffff; color: #30343b; "
            "border: 1px solid #d7dadd; border-radius: 4px; padding: 8px; }"
        )
        layout.addWidget(self._log, 1)
        return panel

    def _build_manual_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        controls, controls_layout = _card()
        button_grid = QGridLayout()
        button_grid.setContentsMargins(0, 0, 0, 0)
        button_grid.setHorizontalSpacing(8)
        button_grid.setVerticalSpacing(6)
        self._home_btn = QPushButton("回初始")
        self._home_btn.clicked.connect(lambda: self._joint_editor.set_positions(HOME_POSITIONS))
        self._send_pose_btn = QPushButton("发送姿态")
        self._send_pose_btn.setObjectName("Primary")
        self._send_pose_btn.clicked.connect(self._send_current_pose)
        self._copy20_btn = QPushButton("复制数据")
        self._copy20_btn.clicked.connect(self._copy_public20)
        self._save_pose_btn = QPushButton("保存动作")
        self._save_pose_btn.clicked.connect(self._save_current_pose_as_action)
        self._manual_live_check = QCheckBox("实时发送")
        self._manual_live_check.setToolTip("开启后，手动拖动滑块会按当前速度下发；刷新读数同步滑块时不会自动下发。")
        self._manual_live_check.stateChanged.connect(self._on_manual_live_toggle)
        for column, button in enumerate((self._home_btn, self._send_pose_btn, self._copy20_btn, self._save_pose_btn)):
            button_grid.addWidget(button, 0, column)
            button_grid.setColumnStretch(column, 1)
        button_grid.addWidget(self._manual_live_check, 1, 0, 1, 2)
        self._manual_mode_label = QLabel("可编辑")
        self._manual_mode_label.setObjectName("StatusOk")
        self._manual_mode_label.setToolTip("当前滑块可直接编辑目标姿态")
        button_grid.addWidget(self._manual_mode_label, 1, 3, alignment=Qt.AlignmentFlag.AlignRight)
        controls_layout.addLayout(button_grid)
        layout.addWidget(controls)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._joint_editor = JointEditor()
        self._joint_editor.changed.connect(self._on_joint_editor_changed)
        scroll.setWidget(self._joint_editor)
        layout.addWidget(scroll, 1)
        self._update_manual_editor_mode()
        return tab

    def _build_camera_bar(self) -> QWidget:
        camera_bar, camera_layout = _card()
        camera_bar.setObjectName("CameraBar")
        camera_layout.setSpacing(6)

        controls = QWidget()
        controls.setObjectName("Transparent")
        controls_layout = QGridLayout(controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setHorizontalSpacing(8)
        controls_layout.setVerticalSpacing(4)
        controls_layout.addWidget(QLabel("相机"), 0, 0)
        self._camera_index_spin = QSpinBox()
        self._camera_index_spin.setRange(0, 16)
        self._camera_index_spin.setValue(self._config.camera.camera_index)
        controls_layout.addWidget(self._camera_index_spin, 0, 1)
        self._mirror_check = QCheckBox("镜像")
        self._mirror_check.setChecked(self._config.camera.mirror)
        self._mirror_check.stateChanged.connect(self._on_mirror_changed)
        controls_layout.addWidget(self._mirror_check, 0, 2)
        self._teleop_check = QCheckBox("手势遥控")
        self._teleop_check.stateChanged.connect(self._on_teleop_toggle)
        controls_layout.addWidget(self._teleop_check, 0, 3)
        self._camera_toggle_btn = QPushButton("启动相机")
        self._camera_toggle_btn.setObjectName("Primary")
        self._camera_toggle_btn.clicked.connect(self._toggle_camera)
        controls_layout.addWidget(self._camera_toggle_btn, 0, 4)
        controls_layout.setColumnStretch(5, 1)
        camera_layout.addWidget(controls)

        teleop_params = QWidget()
        teleop_params.setObjectName("Transparent")
        params_layout = QGridLayout(teleop_params)
        params_layout.setContentsMargins(0, 0, 0, 0)
        params_layout.setHorizontalSpacing(8)
        params_layout.setVerticalSpacing(4)
        self._teleop_rate_spin = QSpinBox()
        self._teleop_rate_spin.setRange(2, 20)
        self._teleop_rate_spin.setValue(10)
        self._teleop_rate_spin.setMaximumWidth(64)
        self._teleop_smoothing_spin = QDoubleSpinBox()
        self._teleop_smoothing_spin.setRange(0.10, 1.00)
        self._teleop_smoothing_spin.setDecimals(2)
        self._teleop_smoothing_spin.setSingleStep(0.05)
        self._teleop_smoothing_spin.setValue(0.45)
        self._teleop_smoothing_spin.setMaximumWidth(76)
        self._teleop_smoothing_spin.setToolTip("手势遥控位置平滑系数，数值越大跟手越快")
        self._teleop_splay_gain_spin = QDoubleSpinBox()
        self._teleop_splay_gain_spin.setRange(0.50, 4.00)
        self._teleop_splay_gain_spin.setDecimals(2)
        self._teleop_splay_gain_spin.setSingleStep(0.10)
        self._teleop_splay_gain_spin.setValue(2.40)
        self._teleop_splay_gain_spin.setMaximumWidth(76)
        self._teleop_splay_gain_spin.setToolTip("手势侧摆角到关节侧摆的映射倍率")
        self._teleop_splay_deadzone_spin = QDoubleSpinBox()
        self._teleop_splay_deadzone_spin.setRange(0.00, 8.00)
        self._teleop_splay_deadzone_spin.setDecimals(1)
        self._teleop_splay_deadzone_spin.setSingleStep(0.5)
        self._teleop_splay_deadzone_spin.setValue(0.0)
        self._teleop_splay_deadzone_spin.setMaximumWidth(72)
        self._teleop_splay_deadzone_spin.setToolTip("小于该角度的手指侧摆会被忽略")
        self._teleop_send_delta_spin = QDoubleSpinBox()
        self._teleop_send_delta_spin.setRange(0.00, 6.00)
        self._teleop_send_delta_spin.setDecimals(1)
        self._teleop_send_delta_spin.setSingleStep(0.2)
        self._teleop_send_delta_spin.setValue(1.2)
        self._teleop_send_delta_spin.setMaximumWidth(72)
        self._teleop_send_delta_spin.setToolTip("姿态变化小于该角度时不重复发送")
        for row, column, label, control in (
            (0, 0, "频率", self._teleop_rate_spin),
            (0, 2, "平滑", self._teleop_smoothing_spin),
            (0, 4, "侧摆增益", self._teleop_splay_gain_spin),
            (1, 0, "死区 (°)", self._teleop_splay_deadzone_spin),
            (1, 2, "阈值 (°)", self._teleop_send_delta_spin),
        ):
            params_layout.addWidget(QLabel(label), row, column)
            params_layout.addWidget(control, row, column + 1)
        params_layout.setColumnStretch(6, 1)
        self._advanced_camera_check = QCheckBox("高级参数")
        self._advanced_camera_check.toggled.connect(teleop_params.setVisible)
        self._advanced_camera_check.setChecked(False)
        camera_layout.addWidget(self._advanced_camera_check)
        teleop_params.setVisible(False)
        camera_layout.addWidget(teleop_params)

        status_row = QWidget()
        status_row.setObjectName("Transparent")
        status_layout = QGridLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setHorizontalSpacing(12)
        status_layout.setVerticalSpacing(4)
        status_layout.setColumnStretch(1, 1)
        status_layout.setColumnStretch(3, 1)
        self._camera_status = QLabel("未启动")
        self._camera_status.setObjectName("Subtle")
        self._camera_status.setToolTip("状态：未启动")
        self._teleop_status = QLabel("遥控关")
        self._teleop_status.setObjectName("Subtle")
        self._teleop_status.setToolTip("遥控：关闭")
        self._mediapipe_status = QLabel()
        self._refresh_mediapipe_status()
        self._teleop_splay_status = QLabel("侧摆 --")
        self._teleop_splay_status.setObjectName("Subtle")
        self._teleop_splay_status.setToolTip("手势遥控最近一次侧摆输出")
        for label in (self._camera_status, self._teleop_status, self._mediapipe_status, self._teleop_splay_status):
            label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        status_layout.addWidget(QLabel("相机"), 0, 0)
        status_layout.addWidget(self._camera_status, 0, 1)
        status_layout.addWidget(QLabel("遥控"), 0, 2)
        status_layout.addWidget(self._teleop_status, 0, 3)
        status_layout.addWidget(QLabel("识别"), 1, 0)
        status_layout.addWidget(self._mediapipe_status, 1, 1)
        status_layout.addWidget(QLabel("侧摆"), 1, 2)
        status_layout.addWidget(self._teleop_splay_status, 1, 3)
        camera_layout.addWidget(status_row)
        return camera_bar

    def _load_actions(self) -> None:
        try:
            issues = validate_action_library(self._actions_path)
            self._actions = load_actions(self._actions_path, puppet_safe_mode=self._config.safety.puppet_safe_mode)
            self._action_panel.set_actions(self._actions)
            self._macro_panel.set_actions(self._actions)
            self._log_line(f"动作库已加载：{len(self._actions)} 个动作")
            if issues:
                preview = "；".join(f"{issue.path} {issue.message}" for issue in issues[:3])
                suffix = f"；另有 {len(issues) - 3} 项" if len(issues) > 3 else ""
                self._log_line(f"动作库校验发现 {len(issues)} 项问题：{preview}{suffix}")
                self._info_panel.set_status("动作库需要检查，详见日志", ok=False)
        except Exception as exc:
            self._actions = []
            self._action_panel.set_actions([])
            self._macro_panel.set_actions([])
            self._log_line(f"动作库加载失败：{exc}")
            self._info_panel.set_status(f"动作库加载失败：{exc}", ok=False)

    def _sync_config_from_toolbar(self) -> None:
        self._config.o20.backend = _combo_value(self._backend_combo)
        self._config.o20.side = _combo_value(self._side_combo)
        self._config.o20.canfd_device = self._device_spin.value()
        self._config.o20.default_speed = self._speed_spin.value()
        self._config.camera.camera_index = self._camera_index_spin.value()
        self._config.camera.mirror = self._mirror_check.isChecked()

    def _on_side_changed(self, *_args) -> None:
        normalized = _normalize_side(_combo_value(self._side_combo))
        if self._backend is not None and self._backend.is_connected:
            self._info_panel.set_status("已连接时手型以设备回报为准，断开后再修改连接手型", ok=False)
            self._apply_side_to_visual(self._config.o20.side, update_combo=True)
            return
        self._config.o20.side = normalized
        self._apply_side_to_visual(normalized)

    def _apply_side_to_visual(self, side: str, *, update_combo: bool = False) -> None:
        normalized = _normalize_side(side)
        self._config.o20.side = normalized
        if update_combo and hasattr(self, "_side_combo") and _combo_value(self._side_combo) != normalized:
            was_blocked = self._side_combo.blockSignals(True)
            try:
                _set_combo_value(self._side_combo, normalized)
            finally:
                self._side_combo.blockSignals(was_blocked)
        if hasattr(self, "_urdf_twin"):
            self._urdf_twin.set_side(normalized)
        if hasattr(self, "_twin"):
            self._twin.set_side(normalized)

    def _connect_backend(self) -> None:
        if self._closing:
            return
        if self._connect_task is not None and not self._connect_task.isRunning():
            self._cleanup_connect_task(self._connect_task)
        if self._connect_task is not None:
            QMessageBox.information(self, "设备", "连接流程正在执行")
            return
        if self._disconnect_task is not None and not self._disconnect_task.isRunning():
            self._cleanup_disconnect_task(self._disconnect_task)
        if self._disconnect_task is not None or self._disconnect_requested:
            QMessageBox.information(self, "设备", "设备正在断开")
            return
        if self._backend is not None and self._backend.is_connected:
            self._disconnect_backend()
            return
        if not self._disconnect_backend(log=False):
            if self._disconnect_task is not None or self._disconnect_requested:
                self._connect_after_disconnect = True
            return
        self._sync_config_from_toolbar()
        self._backend = build_backend(self._config.o20)
        self._set_backend_status("连接中...", ok=True)
        self._connect_btn.setEnabled(False)
        self._connect_btn.setText("连接中")
        task = ConnectTask(self._backend)
        self._connect_task = task
        task.finished_result.connect(lambda ok, error, task=task: self._on_connect_finished(task, ok, error))
        task.finished.connect(lambda task=task: self._cleanup_connect_task(task))
        task.start()

    def _on_connect_finished(self, task: ConnectTask, ok: bool, error: str) -> None:
        if task is not self._connect_task:
            return
        if ok:
            self._connect_btn.setText("断开")
            self._info_panel.set_status("设备连接成功", ok=True)
            self._log_line("设备连接成功")
            self._refresh_state()
            self._set_backend_status(f"已连接：{_backend_label(self._config.o20.backend)} / {_side_label(self._config.o20.side)}", ok=True)
        else:
            self._connect_btn.setText("连接")
            self._set_backend_status(f"连接失败：{error or '未知错误'}", ok=False)
            self._info_panel.set_status(f"连接失败：{error or '未知错误'}", ok=False)
            self._log_line(f"连接失败：{error or '未知错误'}")
            self._maybe_show_permission_help(error)

    def _cleanup_connect_task(self, task: ConnectTask) -> None:
        if task is not self._connect_task or task.isRunning():
            return
        self._connect_task = None
        self._connect_btn.setEnabled(True)
        if self._backend is not None and self._backend.is_connected:
            self._connect_btn.setText("断开")
            self._refresh_state()
        else:
            self._connect_btn.setText("连接")

    def _maybe_show_permission_help(self, error: str) -> None:
        if "无写权限" not in error and "write=False" not in error:
            return
        command = install_command_for_current_python()
        message = (
            "当前用户没有 USB-CANFD 写权限，系统只能识别适配器，不能打开设备。\n\n"
            "需要安装一次 udev 权限规则。安装后拔插 CANFD 适配器，再重新连接。\n\n"
            f"{command}"
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("CANFD 权限不足")
        box.setText("USB-CANFD 设备无写权限")
        box.setInformativeText("请在终端执行下方命令，系统会用 sudo 弹出/请求密码。程序不会保存密码。")
        box.setDetailedText(message)
        box.exec()

    def _disconnect_backend(self, *, log: bool = True) -> bool:
        if self._disconnect_task is not None and not self._disconnect_task.isRunning():
            self._cleanup_disconnect_task(self._disconnect_task)
        if self._disconnect_task is not None:
            return False
        if self._connect_task is not None and self._connect_task.isRunning():
            self._log_line("连接仍在执行，暂不允许断开")
            return False
        if self._backend is None and self._action_task is None and self._live_send_thread is None:
            self._invalidate_state_reads()
            self._connect_btn.setEnabled(True)
            self._connect_btn.setText("连接")
            self._set_backend_status("未连接", ok=True)
            return True

        first_request = not self._disconnect_requested
        self._disconnect_requested = True
        self._disconnect_log_result = self._disconnect_log_result or log
        self._invalidate_state_reads()
        self._connect_btn.setEnabled(False)
        self._connect_btn.setText("断开中")
        self._set_backend_status("正在停止控制...", ok=True)
        self._request_stop(log=False, wait_ms=0)
        if first_request and log:
            self._log_line("正在断开设备")
        self._continue_backend_disconnect()
        return False

    def _continue_backend_disconnect(self) -> None:
        if not self._disconnect_requested or self._disconnect_task is not None:
            return
        action_task = self._action_task
        if action_task is not None:
            if action_task.isRunning():
                return
            self._cleanup_action_task(action_task)
            return
        live_thread = self._live_send_thread
        if live_thread is not None:
            if live_thread.isRunning():
                return
            self._cleanup_live_send_thread(live_thread)
            return

        backend = self._backend
        log_result = self._disconnect_log_result
        self._disconnect_requested = False
        self._disconnect_log_result = False
        self._backend = None
        self._latest_state = None
        self._teleop_last_pose = None
        self._teleop_last_sent_pose = None
        self._teleop_last_send_at = 0.0
        self._set_control_source("idle", "空闲")
        self._last_sent_positions = None
        self._manual_editor_dirty = False
        self._info_panel.reset_state()
        self._update_manual_editor_mode()
        if backend is None:
            self._connect_btn.setEnabled(True)
            self._connect_btn.setText("连接")
            self._set_backend_status("未连接", ok=True)
            self._info_panel.set_status("未连接", ok=True)
            if self._connect_after_disconnect:
                self._connect_after_disconnect = False
                QTimer.singleShot(0, self._resume_connection_after_disconnect)
            return

        task = DisconnectTask(backend, log_result=log_result)
        self._disconnect_task = task
        task.finished.connect(lambda task=task: self._cleanup_disconnect_task(task))
        self._connect_btn.setEnabled(False)
        self._connect_btn.setText("断开中")
        self._set_backend_status("断开中...", ok=True)
        task.start()

    def _cleanup_disconnect_task(self, task: DisconnectTask) -> None:
        if task is not self._disconnect_task or task.isRunning():
            return
        reconnect = self._connect_after_disconnect
        self._connect_after_disconnect = False
        self._disconnect_task = None
        self._connect_btn.setEnabled(True)
        self._connect_btn.setText("连接")
        if task.error:
            self._set_backend_status(f"断开异常：{task.error}", ok=False)
            self._info_panel.set_status(f"断开异常：{task.error}", ok=False)
            self._log_line(f"断开异常：{task.error}")
            return
        self._set_backend_status("未连接", ok=True)
        self._info_panel.set_status("未连接", ok=True)
        if task.log_result:
            self._log_line("设备已断开")
        if reconnect:
            QTimer.singleShot(0, self._resume_connection_after_disconnect)

    def _resume_connection_after_disconnect(self) -> None:
        if not self._closing:
            self._connect_backend()

    def _ensure_backend_ready(self) -> bool:
        if (
            not self._disconnect_requested
            and self._disconnect_task is None
            and self._backend is not None
            and self._backend.is_connected
        ):
            return True
        if self._disconnect_requested or self._disconnect_task is not None:
            QMessageBox.information(self, "设备", "设备正在断开")
            return False
        QMessageBox.information(self, "设备", "请先连接设备。虚拟模式不会连接硬件；直连模式和 ROS2节点模式会连接真实设备或节点。")
        return False

    def _run_action(self, action: ActionDefinition) -> None:
        if not self._ensure_backend_ready():
            return
        if self._action_task is not None and self._action_task.isRunning():
            QMessageBox.information(self, "动作", "当前已有动作在执行")
            return
        if not self._claim_control_source("action", "预设手势"):
            return
        self._stop_event.clear()
        self._info_panel.set_current_action(action.title)
        self._info_panel.set_status(f"播放 {action.title}...", ok=True)
        self._action_panel.start_progress(action)
        self._set_action_controls_enabled(False)

        def do_it(progress_emit, frame_emit) -> str:
            assert self._backend is not None
            result = ActionPlayer(self._config.safety).play(
                action,
                self._backend,
                stop_event=self._stop_event,
                progress_callback=progress_emit,
                frame_callback=frame_emit,
            )
            return result.message

        task = ActionTask(do_it)
        self._action_task = task
        task.progress.connect(self._action_panel.update_progress)
        task.frame_sent.connect(lambda positions, task=task: self._on_action_frame(task, positions))
        task.finished_text.connect(lambda text, task=task: self._on_action_done(task, text))
        task.failed.connect(lambda text, task=task: self._on_action_failed(task, text))
        task.finished.connect(lambda task=task: self._cleanup_action_task(task))
        task.start()

    def _play_action_by_name(self, action_name: str) -> None:
        for action in self._actions:
            if action.name == action_name:
                self._run_action(action)
                return
        self._log_line(f"找不到动作：{action_name}")

    def _execute_macro(self, macro: MacroService) -> None:
        if not self._ensure_backend_ready():
            return
        if self._action_task is not None and self._action_task.isRunning():
            QMessageBox.information(self, "宏功能", "当前已有动作在执行")
            return
        if not self._claim_control_source("macro", "宏功能"):
            return
        self._stop_event.clear()
        self._info_panel.set_current_action("宏执行")
        self._info_panel.set_status("宏执行中...", ok=True)
        self._set_action_controls_enabled(False)

        actions_by_name = {action.name: action for action in self._actions}

        def do_it(progress_emit, frame_emit) -> str:
            assert self._backend is not None

            def runner(step: MacroStep) -> tuple[bool, str]:
                action = actions_by_name.get(step.action_name)
                if action is None:
                    return False, f"宏动作缺失：{step.label}"
                result = ActionPlayer(self._config.safety).play(
                    action,
                    self._backend,
                    stop_event=self._stop_event,
                    progress_callback=progress_emit,
                    frame_callback=frame_emit,
                )
                return result.ok, result.message

            ok, message = macro.execute(runner, stop_event=self._stop_event)
            return message if ok else f"宏失败：{message}"

        task = ActionTask(do_it)
        self._action_task = task
        task.frame_sent.connect(lambda positions, task=task: self._on_action_frame(task, positions))
        task.finished_text.connect(lambda text, task=task: self._on_action_done(task, text))
        task.failed.connect(lambda text, task=task: self._on_action_failed(task, text))
        task.finished.connect(lambda task=task: self._cleanup_action_task(task))
        task.start()

    def _on_action_frame(self, task: ActionTask, positions: list[float]) -> None:
        if task is self._action_task:
            sent_positions = self._set_display_pose(positions, sync_editor=True)
            self._manual_editor_dirty = False
            self._last_sent_positions = sent_positions
            self._sync_live_send_reference(sent_positions)

    def _sync_live_send_reference(self, positions: list[float]) -> None:
        if self._live_send_thread is not None and self._backend is not None:
            self._live_send_thread.set_reference(
                self._backend,
                self._backend_generation,
                positions,
            )

    def _on_action_done(self, task: ActionTask, text: str) -> None:
        if task is not self._action_task:
            return
        self._release_control_source("action")
        self._release_control_source("macro")
        ok = not any(
            marker in text
            for marker in ("失败", "异常", "错误", "保护停止", "回初始取消", "无法回初始")
        )
        self._info_panel.set_current_action("--")
        self._info_panel.set_status(text, ok=ok)
        self._action_panel.finish_progress(text)
        self._set_action_controls_enabled(True)
        self._log_line(text)
        self._refresh_state()

    def _on_action_failed(self, task: ActionTask, text: str) -> None:
        if task is not self._action_task:
            return
        self._release_control_source("action")
        self._release_control_source("macro")
        self._info_panel.set_current_action("--")
        self._info_panel.set_status("动作线程异常", ok=False)
        self._set_action_controls_enabled(True)
        self._log_line(f"动作线程异常：{text}")

    def _cleanup_action_task(self, task: ActionTask) -> None:
        if task is not self._action_task or task.isRunning():
            return
        self._action_task = None
        self._release_control_source("action")
        self._release_control_source("macro")
        self._set_action_controls_enabled(True)
        self._continue_backend_disconnect()

    def _request_stop(self, *, log: bool = True, wait_ms: int = 0) -> bool:
        self._stop_event.set()
        self._disarm_live_controls(log=log)
        self._release_control_source("manual_send")
        self._release_control_source("manual_live")
        self._release_control_source("teleop")
        live_stopped = self._stop_live_send_thread(wait_ms=wait_ms, log=False)
        task = self._action_task
        action_stopped = True
        if task is not None and task.isRunning():
            if wait_ms > 0 and task.wait(wait_ms):
                self._cleanup_action_task(task)
            else:
                action_stopped = False
        elif task is not None:
            self._cleanup_action_task(task)
        if not live_stopped or not action_stopped:
            waiting = []
            if not action_stopped:
                waiting.append("动作")
            if not live_stopped:
                waiting.append("发送")
            detail = "和".join(waiting)
            if log:
                self._user_stop_waiting_for_send = not live_stopped
                self._info_panel.set_status(f"已请求停止，等待{detail}退出", ok=False)
                self._log_line(f"停止请求已发送，等待{detail}线程退出")
            return False
        self._set_action_controls_enabled(True)
        self._release_control_source("action")
        self._release_control_source("macro")
        self._info_panel.set_current_action("停止请求")
        if log:
            self._info_panel.set_status("已请求停止当前动作/宏", ok=False)
            self._log_line("停止请求已发送")
        return True

    def _disarm_live_controls(self, *, log: bool) -> None:
        self._cancel_pending_live_sends()
        if hasattr(self, "_manual_live_timer"):
            self._manual_live_timer.stop()
        self._manual_live_pending_positions = None
        if hasattr(self, "_manual_live_check") and self._manual_live_check.isChecked():
            was_blocked = self._manual_live_check.blockSignals(True)
            try:
                self._manual_live_check.setChecked(False)
            finally:
                self._manual_live_check.blockSignals(was_blocked)
            self._release_control_source("manual_live")
            if log:
                self._log_line("实时发送已关闭")
        if hasattr(self, "_teleop_check") and self._teleop_check.isChecked():
            was_blocked = self._teleop_check.blockSignals(True)
            try:
                self._teleop_check.setChecked(False)
            finally:
                self._teleop_check.blockSignals(was_blocked)
            self._teleop_last_pose = None
            self._teleop_last_sent_pose = None
            self._teleop_last_send_at = 0.0
            self._update_teleop_status("遥控：关闭", ok=True)
            self._release_control_source("teleop")
            if log:
                self._log_line("手势遥控已关闭")

    def _set_action_controls_enabled(self, enabled: bool) -> None:
        self._action_panel.set_enabled(enabled)
        self._macro_panel.set_enabled(enabled)
        self._macro_btn.setEnabled(enabled)
        self._update_manual_editor_mode()

    def _set_control_source(self, source: str, label: str) -> None:
        if getattr(self, "_control_source", None) != source:
            self._control_generation += 1
        self._control_source = source
        self._control_source_label = label
        self._update_control_badge()

    def _update_control_badge(self) -> None:
        active = self._control_source != "idle"
        text = f"控制：{self._control_source_label}"
        if hasattr(self, "_control_badge"):
            self._control_badge.setText(text)
            self._control_badge.setObjectName("Badge" if active else "BadgeMuted")
            self._control_badge.setToolTip(
                f"当前由{self._control_source_label}持续发送，滑块只同步实时读数"
                if active
                else "当前没有持续发送源，滑块可编辑目标姿态"
            )
            self._control_badge.style().unpolish(self._control_badge)
            self._control_badge.style().polish(self._control_badge)
        if hasattr(self, "_info_panel"):
            self._info_panel.set_control_source(self._control_source_label)

    def _claim_control_source(self, source: str, label: str, *, transient: bool = False) -> bool:
        live_thread = self._live_send_thread
        if live_thread is not None:
            active_source = live_thread.active_source
            if live_thread.is_stopping or (
                active_source is not None and active_source != source
            ):
                self._info_panel.set_status("上一条发送仍在完成，请稍候", ok=False)
                return False
        if self._control_source in {"idle", source}:
            if not transient:
                self._set_control_source(source, label)
                self._update_manual_editor_mode()
            return True
        self._info_panel.set_status(f"当前由{self._control_source_label}控制，请先停止或关闭该模式", ok=False)
        return False

    def _release_control_source(self, source: str) -> None:
        if self._control_source != source:
            return
        self._set_control_source("idle", "空闲")
        self._update_manual_editor_mode()

    def _manual_editor_is_read_only(self) -> bool:
        task_running = self._action_task is not None and self._action_task.isRunning()
        return (
            self._disconnect_requested
            or self._disconnect_task is not None
            or self._control_source in {"manual_send", "teleop", "action", "macro"}
            or task_running
        )

    def _update_manual_editor_mode(self) -> None:
        if not hasattr(self, "_joint_editor"):
            return
        read_only = self._manual_editor_is_read_only()
        self._joint_editor.set_read_only(read_only)
        for button_name in ("_home_btn", "_send_pose_btn", "_save_pose_btn", "_manual_live_check"):
            if hasattr(self, button_name):
                getattr(self, button_name).setEnabled(not read_only)
        if hasattr(self, "_manual_mode_label"):
            self._manual_mode_label.setText("只读" if read_only else "可编辑")
            self._manual_mode_label.setToolTip(
                f"滑块正在跟随{self._control_source_label}回读姿态"
                if read_only
                else "当前滑块可直接编辑目标姿态"
            )
            self._manual_mode_label.setObjectName("Subtle" if read_only else "StatusOk")
            self._manual_mode_label.style().unpolish(self._manual_mode_label)
            self._manual_mode_label.style().polish(self._manual_mode_label)

    def _check_send_safety(self, source_label: str) -> bool:
        state_missing = self._latest_state is None or not getattr(self._latest_state, "connected", False)
        state_stale = self._latest_state_at > 0 and time.monotonic() - self._latest_state_at > 3.0
        if state_missing or state_stale:
            if self._config.safety.stop_on_read_error:
                reason = "设备读数已过期" if state_stale else "等待设备读数"
                self._info_panel.set_status(f"{source_label}暂停：{reason}", ok=False)
                self._cancel_pending_live_sends()
                self._disarm_live_controls(log=False)
                self._release_control_source("manual_live")
                self._release_control_source("teleop")
                return False
            return True
        try:
            ensure_state_safe(self._latest_state, self._config.safety)
            return True
        except SafetyStop as exc:
            self._info_panel.set_status(f"{source_label}保护停止：{exc}", ok=False)
            self._log_line(f"{source_label}保护停止：{exc}")
            self._cancel_pending_live_sends()
            self._disarm_live_controls(log=False)
            return False

    def _step_limited_positions(self, target: list[float], source_label: str) -> list[float]:
        if not self._config.safety.clamp_positions or self._config.safety.max_step_per_frame <= 0:
            return target
        reference = self._last_sent_positions
        if reference is None and self._latest_state is not None:
            reference = clamp_positions(self._latest_state.positions)
        if reference is None:
            reference = list(HOME_POSITIONS)
        max_delta = max((abs(a - b) for a, b in zip(target, reference)), default=0.0)
        if max_delta <= float(self._config.safety.max_step_per_frame):
            return target
        limited = limit_step_sequence([reference, target], float(self._config.safety.max_step_per_frame))[1]
        now = time.monotonic()
        if now - self._last_step_limit_log_at > 1.0:
            self._last_step_limit_log_at = now
            self._info_panel.set_status(f"{source_label}步长已限制，继续发送会逐步到达目标", ok=True)
            self._log_line(f"{source_label}步长限制：{max_delta:.1f}°")
        return clamp_positions(limited)

    def _prepare_send_positions(
        self,
        source: str,
        label: str,
        positions: list[float],
        *,
        transient: bool,
    ) -> tuple[O20Backend | None, int, list[float]]:
        backend = self._backend
        target = clamp_positions(positions)
        if (
            self._disconnect_requested
            or self._disconnect_task is not None
            or backend is None
            or not backend.is_connected
        ):
            self._info_panel.set_status(f"{label}失败：设备未连接", ok=False)
            return None, self._backend_generation, target
        if not self._claim_control_source(source, label, transient=transient):
            return None, self._backend_generation, target
        if not self._check_send_safety(label):
            if transient:
                self._release_control_source(source)
            return None, self._backend_generation, target
        return backend, self._backend_generation, target

    def _ensure_live_send_thread(self) -> LiveSendThread:
        thread = self._live_send_thread
        if thread is not None and not thread.isRunning():
            self._cleanup_live_send_thread(thread)
            thread = self._live_send_thread
        if thread is None:
            thread = LiveSendThread()
            self._live_send_thread = thread
            thread.send_finished.connect(
                lambda request, ok, error, thread=thread: self._on_live_send_finished(
                    thread, request, ok, error
                )
            )
            thread.finished.connect(lambda thread=thread: self._cleanup_live_send_thread(thread))
            thread.start()
        return thread

    def _queue_live_positions(
        self,
        source: str,
        label: str,
        positions: list[float],
        *,
        speed: int,
        update_visual: bool = True,
        sync_editor: bool = True,
        transient: bool = False,
        refresh_after: bool = False,
        success_status: str = "",
    ) -> tuple[bool, list[float]]:
        backend, generation, target = self._prepare_send_positions(
            source,
            label,
            positions,
            transient=False,
        )
        if backend is None:
            if transient:
                self._release_control_source(source)
            return False, target
        reference = self._last_sent_positions
        if reference is None and self._latest_state is not None:
            reference = clamp_positions(self._latest_state.positions)
        if reference is None:
            reference = list(HOME_POSITIONS)
        max_step = (
            float(self._config.safety.max_step_per_frame)
            if self._config.safety.clamp_positions
            else 0.0
        )
        request = LiveSendRequest(
            backend=backend,
            generation=generation,
            control_generation=self._control_generation,
            source=source,
            label=label,
            positions=list(target),
            requested_positions=list(target),
            reference_positions=list(reference),
            max_step_per_frame=max_step,
            speed=int(speed),
            update_visual=update_visual,
            sync_editor=sync_editor,
            transient=transient,
            refresh_after=refresh_after,
            success_status=success_status,
        )
        if not self._ensure_live_send_thread().submit(request):
            self._info_panel.set_status(f"{label}发送线程正在停止", ok=False)
            if transient:
                self._release_control_source(source)
            return False, target
        return True, target

    def _on_live_send_finished(
        self,
        thread: LiveSendThread,
        request: LiveSendRequest,
        ok: bool,
        error: str,
    ) -> None:
        if (
            thread is not self._live_send_thread
            or request.backend is not self._backend
            or request.generation != self._backend_generation
            or request.control_generation != self._control_generation
            or request.source != self._control_source
        ):
            return
        try:
            if not ok:
                detail = f"：{error}" if error else ""
                self._info_panel.set_status(f"{request.label}失败{detail}", ok=False)
                self._log_line(f"{request.label}失败{detail}")
                if request.source == "teleop":
                    self._teleop_last_pose = None
                    self._teleop_last_sent_pose = None
                    self._update_teleop_status("遥控：发送失败", ok=False)
                return
            self._last_sent_positions = list(request.positions)
            if request.source == "teleop":
                self._teleop_last_sent_pose = list(request.positions)
            if request.positions != request.requested_positions:
                now = time.monotonic()
                if now - self._last_step_limit_log_at > 1.0:
                    self._last_step_limit_log_at = now
                    self._info_panel.set_status(
                        f"{request.label}步长已限制，继续发送会逐步到达目标",
                        ok=True,
                    )
                    self._log_line(f"{request.label}步长已限制")
            if request.update_visual:
                self._set_display_pose(request.positions, sync_editor=request.sync_editor)
                self._manual_editor_dirty = False
            if request.transient:
                self._info_panel.set_status(f"{request.label}成功", ok=True)
                self._log_line(f"{request.label}成功")
            if request.success_status:
                self._update_teleop_status(request.success_status, ok=True)
        finally:
            if request.transient:
                self._release_control_source(request.source)
            if request.refresh_after:
                self._refresh_state()

    def _cancel_pending_live_sends(self, source: str | None = None) -> None:
        if self._live_send_thread is not None:
            self._live_send_thread.cancel_pending(source)

    def _stop_live_send_thread(self, *, wait_ms: int, log: bool) -> bool:
        thread = self._live_send_thread
        if thread is None:
            return True
        thread.stop()
        if thread.isRunning():
            if wait_ms <= 0 or not thread.wait(wait_ms):
                if log:
                    self._info_panel.set_status("实时发送线程仍在停止中", ok=False)
                return False
        self._cleanup_live_send_thread(thread)
        return True

    def _cleanup_live_send_thread(self, thread: LiveSendThread) -> None:
        if thread is self._live_send_thread and not thread.isRunning():
            self._live_send_thread = None
            notify_stopped = self._user_stop_waiting_for_send
            self._user_stop_waiting_for_send = False
            if notify_stopped and not self._closing and not self._disconnect_requested:
                self._info_panel.set_status("发送已停止", ok=True)
                self._log_line("发送线程已停止")
            self._continue_backend_disconnect()

    def _on_manual_live_toggle(self) -> None:
        if self._manual_live_check.isChecked():
            if self._teleop_check.isChecked():
                was_blocked = self._teleop_check.blockSignals(True)
                try:
                    self._teleop_check.setChecked(False)
                finally:
                    self._teleop_check.blockSignals(was_blocked)
                self._cancel_pending_live_sends("teleop")
                self._release_control_source("teleop")
                self._teleop_last_pose = None
                self._teleop_last_sent_pose = None
                self._teleop_last_send_at = 0.0
                self._update_teleop_status("遥控：关闭", ok=True)
                self._log_line("手势遥控已关闭")
            if self._claim_control_source("manual_live", "手动实时"):
                self._manual_live_last_send_at = 0.0
                self._info_panel.set_status("手动实时已开启", ok=True)
                self._log_line("手动实时已开启")
            else:
                self._manual_live_check.setChecked(False)
        else:
            self._manual_live_timer.stop()
            self._manual_live_pending_positions = None
            self._cancel_pending_live_sends("manual_live")
            self._release_control_source("manual_live")
            self._log_line("手动实时已关闭")
        self._update_manual_editor_mode()

    def _on_joint_editor_changed(self, positions: list[float]) -> None:
        self._set_display_pose(positions, sync_editor=False)
        if self._syncing_joint_editor:
            return
        self._manual_editor_dirty = True
        if not self._manual_live_check.isChecked():
            return
        if self._backend is None or not self._backend.is_connected:
            return
        if self._action_task is not None and self._action_task.isRunning():
            return
        self._manual_live_pending_positions = list(positions)
        now = time.monotonic()
        remaining = 0.05 - (now - self._manual_live_last_send_at)
        if remaining > 0:
            self._manual_live_timer.start(max(1, int(remaining * 1000) + 1))
            return
        self._flush_manual_live_positions()

    def _flush_manual_live_positions(self) -> None:
        positions = self._manual_live_pending_positions
        self._manual_live_pending_positions = None
        if positions is None or not self._manual_live_check.isChecked():
            return
        if self._backend is None or not self._backend.is_connected:
            return
        if self._action_task is not None and self._action_task.isRunning():
            return
        if self._control_source != "manual_live":
            return
        self._manual_live_last_send_at = time.monotonic()
        self._queue_live_positions(
            "manual_live",
            "手动实时",
            positions,
            speed=self._speed_spin.value(),
        )

    def _send_current_pose(self) -> None:
        if not self._ensure_backend_ready():
            return
        positions = self._joint_editor.positions()
        queued, _sent = self._queue_live_positions(
            "manual_send",
            "手动发送",
            positions,
            speed=self._speed_spin.value(),
            transient=True,
            refresh_after=True,
        )
        if queued:
            self._info_panel.set_status("手动发送中...", ok=True)
        else:
            self._log_line("手动发送未启动")

    def _save_current_pose_as_action(self) -> None:
        title, ok = QInputDialog.getText(self, "保存动作", "动作名称：", text="自定义姿态")
        if not ok or not title.strip():
            return
        name, default_title = action_identity_from_prompt(title)
        action = normalize_action(
            {
                "name": name,
                "title": title.strip() or default_title,
                "description": "从 O20 控制台手动姿态保存",
                "category": "custom",
                "aliases": [title.strip()],
                "loop": 1,
                "frames": [
                    {
                        "positions": self._joint_editor.positions(),
                        "speed": self._speed_spin.value(),
                        "hold_sec": 0.25,
                    }
                ],
            },
            puppet_safe_mode=False,
        )
        actions = [*self._actions, action]
        try:
            save_actions(self._actions_path, actions)
        except Exception as exc:
            QMessageBox.critical(self, "保存动作失败", str(exc))
            self._log_line(f"保存动作失败：{exc}")
            return
        self._actions = actions
        self._load_actions()
        self._log_line(f"已保存动作：{action.title}")

    def _import_txt_actions(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "选择 txt 动作目录", str(self._runtime_root))
        if not selected:
            return
        source_dir = Path(selected)
        try:
            imported = self._import_demo_actions(source_dir)
        except Exception as exc:
            QMessageBox.critical(self, "导入动作失败", str(exc))
            self._log_line(f"导入动作失败：{exc}")
            return
        self._load_actions()
        self._workspace_tabs.setCurrentWidget(self._actions_page)
        self._action_tabs.setCurrentWidget(self._action_panel)
        names = "、".join(action.title for action in imported[:6])
        suffix = f" 等 {len(imported)} 个" if len(imported) > 6 else ""
        self._info_panel.set_status(f"已导入动作：{len(imported)} 个", ok=True)
        self._log_line(f"已导入动作：{names}{suffix}")

    def _import_demo_actions(self, source_dir: Path) -> list[ActionDefinition]:
        source_paths = sorted(source_dir.glob("*.txt"))
        if not source_paths:
            raise ValueError(f"目录中没有 txt 动作文件：{source_dir}")
        imported = [load_demo_txt_action(path) for path in source_paths]
        by_name = {action.name: action for action in self._actions}
        by_name.update({action.name: action for action in imported})
        self._actions = list(by_name.values())
        save_actions(self._actions_path, self._actions)
        return imported

    def _copy_public20(self) -> None:
        public20 = motor17_to_public20(self._joint_editor.positions())
        QApplication.clipboard().setText(json.dumps(public20, ensure_ascii=False))
        self._log_line("20 位 position 已复制")

    def _apply_positions_to_visual(self, positions: list[float]) -> None:
        clamped = clamp_positions(positions)
        if hasattr(self, "_urdf_twin"):
            self._urdf_twin.set_positions(clamped)
        if hasattr(self, "_twin"):
            self._twin.set_positions(clamped)
        if hasattr(self, "_public20_text"):
            self._public20_text.setPlainText(json.dumps(motor17_to_public20(clamped), ensure_ascii=False))

    def _set_display_pose(self, positions: list[float], *, sync_editor: bool = True) -> list[float]:
        clamped = clamp_positions(positions)
        self._apply_positions_to_visual(clamped)
        if sync_editor:
            self._sync_joint_editor_positions(clamped)
        return clamped

    def _sync_joint_editor_positions(self, positions: list[float]) -> None:
        if not hasattr(self, "_joint_editor"):
            return
        self._syncing_joint_editor = True
        try:
            self._joint_editor.set_positions(positions, emit=False)
        finally:
            self._syncing_joint_editor = False

    def _refresh_state(self) -> None:
        backend = self._backend
        if (
            backend is None
            or not backend.is_connected
            or self._connect_task is not None
            or self._disconnect_requested
            or self._disconnect_task is not None
        ):
            return
        if self._state_task is not None:
            if (
                self._state_task.isRunning()
                and self._state_task.backend is backend
                and self._state_task.generation == self._backend_generation
            ):
                return
            if not self._state_task.isRunning():
                self._cleanup_state_task(self._state_task)
            else:
                self._state_task = None
        self._read_btn.setEnabled(False)
        self._read_btn.setText("刷新中")
        task = StateReadTask(backend, self._backend_generation)
        self._state_task = task
        self._state_tasks.add(task)
        task.finished_state.connect(lambda state, task=task: self._on_state_ready(task, state))
        task.failed.connect(lambda text, task=task: self._on_state_failed(task, text))
        task.finished.connect(lambda task=task: self._cleanup_state_task(task))
        task.start()

    def _state_task_is_current(self, task: StateReadTask) -> bool:
        return (
            task is self._state_task
            and task.backend is self._backend
            and task.generation == self._backend_generation
        )

    def _on_state_ready(self, task: StateReadTask, state) -> None:
        if not self._state_task_is_current(task):
            return
        self._apply_side_to_visual(state.side, update_combo=True)
        self._info_panel.update_state(state)
        if not state.connected:
            detail = f"：{state.error}" if getattr(state, "error", "") else ""
            self._handle_state_unavailable(f"连接已断开{detail}", disconnected=True)
            return
        self._latest_state = state
        self._latest_state_at = time.monotonic()
        self._set_backend_status(f"已连接：{_backend_label(state.backend)} / {_side_label(state.side)}", ok=True)
        if self._control_source not in {"manual_live", "teleop"} or self._last_sent_positions is None:
            self._last_sent_positions = clamp_positions(state.positions)
            self._sync_live_send_reference(self._last_sent_positions)
        # 空闲且用户已手动改过滑块时，不让周期读数覆盖尚未发送的目标姿态；
        # 有控制源接管（遥控/实时/动作/宏）或读取异常后，恢复跟随设备实时读数。
        follow_state = self._control_source != "idle" or self._manual_editor_is_read_only()
        if follow_state:
            self._manual_editor_dirty = False
        if follow_state or not self._manual_editor_dirty:
            self._set_display_pose(state.positions, sync_editor=True)

    def _on_state_failed(self, task: StateReadTask, text: str) -> None:
        if not self._state_task_is_current(task):
            return
        message = f"状态读取失败：{text}"
        self._handle_state_unavailable(message, disconnected=False)
        self._log_line(message)

    def _handle_state_unavailable(self, message: str, *, disconnected: bool) -> None:
        self._latest_state = None
        self._latest_state_at = 0.0
        self._last_sent_positions = None
        self._manual_editor_dirty = False
        self._info_panel.set_status(message, ok=False)
        self._set_backend_status(message, ok=False)
        if disconnected:
            self._connect_btn.setText("连接")
            self._connect_btn.setEnabled(self._connect_task is None)
        if self._config.safety.stop_on_read_error:
            self._stop_event.set()
            self._cancel_pending_live_sends()
            self._disarm_live_controls(log=False)
            self._release_control_source("manual_live")
            self._release_control_source("teleop")
            self._update_manual_editor_mode()

    def _invalidate_state_reads(self) -> None:
        self._backend_generation += 1
        self._latest_state = None
        self._latest_state_at = 0.0
        self._last_sent_positions = None
        self._manual_editor_dirty = False
        self._state_task = None
        if hasattr(self, "_read_btn"):
            self._read_btn.setEnabled(True)
            self._read_btn.setText("刷新")

    def _cleanup_state_task(self, task: StateReadTask) -> None:
        self._state_tasks.discard(task)
        if self._state_task is task:
            self._state_task = None
            self._read_btn.setEnabled(True)
            self._read_btn.setText("刷新")

    def _scan_environment(self) -> None:
        if self._scan_task is not None and self._scan_task.isRunning():
            self._info_panel.set_status("设备诊断正在执行", ok=True)
            return
        include_ros2_cli = _combo_value(self._backend_combo) == "ros2-topic"
        self._scan_btn.setEnabled(False)
        self._scan_btn.setText("诊断中")
        self._info_panel.set_status("设备诊断中...", ok=True)
        self._log_line("设备诊断开始")
        task = ScanTask(include_ros2_cli=include_ros2_cli)
        self._scan_task = task
        task.finished_scan.connect(
            lambda report, text, task=task: self._on_scan_ready(task, report, text)
        )
        task.failed.connect(lambda text, task=task: self._on_scan_failed(task, text))
        task.finished.connect(lambda task=task: self._cleanup_scan_task(task))
        task.start()

    def _on_scan_ready(self, task: ScanTask, report, text: str) -> None:
        if task is not self._scan_task or self._closing:
            return
        self._log_line(text)
        saved = self._save_scan_report(report, text)
        if saved:
            self._log_line(f"设备诊断报告已保存：{saved}")
        self._info_panel.set_status("设备诊断完成", ok=True)
        for item in report.sys_usb:
            if item.get("dev_path") and item.get("writable") == "False":
                self._maybe_show_permission_help(f"USB 节点 write=False：{item.get('dev_path')}")
                break

    def _on_scan_failed(self, task: ScanTask, text: str) -> None:
        if task is not self._scan_task or self._closing:
            return
        self._info_panel.set_status(f"设备诊断失败：{text}", ok=False)
        self._log_line(f"设备诊断失败：{text}")

    def _cleanup_scan_task(self, task: ScanTask) -> None:
        if self._scan_task is not task:
            return
        self._scan_task = None
        self._scan_btn.setEnabled(True)
        self._scan_btn.setText("设备诊断")

    def _save_scan_report(self, report, text: str) -> Path | None:
        try:
            diag_dir = self._runtime_root / "diagnostics"
            diag_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            text_path = diag_dir / f"scan-{stamp}.txt"
            json_path = diag_dir / f"scan-{stamp}.json"
            text_path.write_text(text + "\n", encoding="utf-8")
            json_path.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            return text_path
        except Exception as exc:
            self._log_line(f"设备诊断报告保存失败：{exc}")
            return None

    def _show_settings(self) -> None:
        self._sync_config_from_toolbar()
        dialog = SettingsDialog(self, self._config)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._config = dialog.result_config()
        save_app_config(self._config_path, self._config)
        _set_combo_value(self._backend_combo, self._config.o20.backend)
        _set_combo_value(self._side_combo, self._config.o20.side)
        self._device_spin.setValue(self._config.o20.canfd_device)
        self._speed_spin.setValue(self._config.o20.default_speed)
        self._camera_index_spin.setValue(self._config.camera.camera_index)
        self._mirror_check.setChecked(self._config.camera.mirror)
        self._apply_side_to_visual(self._config.o20.side, update_combo=True)
        self._load_actions()
        self._info_panel.set_status("设置已保存", ok=True)
        self._log_line(f"设置已保存：{self._config_path}")

    def _show_macro_dialog(self) -> None:
        self._workspace_tabs.setCurrentWidget(self._actions_page)
        self._action_tabs.setCurrentWidget(self._macro_panel)

    def _toggle_camera(self) -> None:
        if self._camera_start_task is not None:
            self._set_camera_status("状态：摄像头正在启动")
            return
        if self._camera_stop_task is not None or self._camera_thread is not None or (
            self._camera_service is not None and self._camera_service.is_running
        ):
            self._stop_camera()
        else:
            self._start_camera()

    def _on_teleop_toggle(self) -> None:
        self._teleop_last_pose = None
        self._teleop_last_sent_pose = None
        self._teleop_last_send_at = 0.0
        if self._teleop_check.isChecked():
            if self._manual_live_check.isChecked():
                was_blocked = self._manual_live_check.blockSignals(True)
                try:
                    self._manual_live_check.setChecked(False)
                finally:
                    self._manual_live_check.blockSignals(was_blocked)
                self._manual_live_timer.stop()
                self._manual_live_pending_positions = None
                self._cancel_pending_live_sends("manual_live")
                self._release_control_source("manual_live")
                self._log_line("手动实时已关闭")
            if not self._claim_control_source("teleop", "手势遥控"):
                was_blocked = self._teleop_check.blockSignals(True)
                try:
                    self._teleop_check.setChecked(False)
                finally:
                    self._teleop_check.blockSignals(was_blocked)
                self._update_manual_editor_mode()
                return
            self._update_teleop_status("遥控：等待手部识别", ok=True)
            self._log_line("手势遥控已开启")
        else:
            self._cancel_pending_live_sends("teleop")
            self._release_control_source("teleop")
            self._update_teleop_status("遥控：关闭", ok=True)
            self._log_line("手势遥控已关闭")
        self._update_manual_editor_mode()

    def _update_teleop_status(self, text: str, *, ok: bool) -> None:
        if text == self._teleop_last_status:
            return
        self._teleop_last_status = text
        self._teleop_status.setObjectName("StatusOk" if ok else "StatusBad")
        self._teleop_status.style().unpolish(self._teleop_status)
        self._teleop_status.style().polish(self._teleop_status)
        self._teleop_status.setText(_teleop_status_label(text))
        self._teleop_status.setToolTip(text)

    def _update_teleop_splay_status(self, positions: list[float] | None) -> None:
        if not hasattr(self, "_teleop_splay_status"):
            return
        if positions is None:
            self._teleop_splay_status.setText("侧摆 --")
            self._teleop_splay_status.setToolTip("手势遥控最近一次侧摆输出")
            return
        indexes = (4, 7, 10, 13)
        values = [positions[index] for index in indexes]
        text = " ".join(f"{value:+.0f}" for value in values)
        self._teleop_splay_status.setText(text)
        self._teleop_splay_status.setToolTip("食指 / 中指 / 无名指 / 小指侧摆输出：" + text)

    def _set_camera_status(self, text: str) -> None:
        self._camera_status.setText(_camera_status_label(text))
        self._camera_status.setToolTip(text)

    def _refresh_mediapipe_status(self, status: str | None = None) -> str:
        status = status or camera_mod.camera_runtime_status()
        self._mediapipe_status.setObjectName("StatusOk" if status == "MediaPipe 就绪" else "StatusBad")
        self._mediapipe_status.style().unpolish(self._mediapipe_status)
        self._mediapipe_status.style().polish(self._mediapipe_status)
        label = _gesture_runtime_label(status).replace("手势识别", "识别")
        self._mediapipe_status.setText(label[:10])
        self._mediapipe_status.setToolTip(_gesture_runtime_label(status))
        return status

    def _start_camera(self) -> None:
        if self._camera_start_task is not None and not self._camera_start_task.isRunning():
            self._cleanup_camera_start_task(self._camera_start_task, self._camera_service)
        if self._camera_start_task is not None:
            self._set_camera_status("状态：摄像头正在启动")
            return
        if self._camera_stop_task is not None and not self._camera_stop_task.isRunning():
            self._cleanup_camera_stop_task(self._camera_stop_task, self._camera_service)
        if self._camera_stop_task is not None:
            self._set_camera_status("状态：摄像头仍在停止中")
            return
        if self._camera_thread is not None:
            if not self._camera_thread.isRunning():
                self._cleanup_camera_thread(self._camera_thread, self._camera_service)
            if self._camera_thread is not None:
                self._set_camera_status("状态：摄像头仍在停止中")
                return
        runtime_status = self._refresh_mediapipe_status()
        if runtime_status != "MediaPipe 就绪":
            self._set_camera_status(f"状态：手势识别不可用（{_gesture_runtime_label(runtime_status)}）")
            self._log_line(f"手势识别不可用：{_gesture_runtime_label(runtime_status)}")
            return
        self._config.camera.camera_index = self._camera_index_spin.value()
        self._config.camera.mirror = self._mirror_check.isChecked()
        service = camera_mod.CameraService(
            camera_index=self._config.camera.camera_index,
            detection_fps=self._config.camera.detection_fps,
        )
        self._camera_service = service
        self._camera_finish_status = None
        task = CameraStartTask(service)
        self._camera_start_task = task
        task.finished.connect(
            lambda task=task, service=service: self._cleanup_camera_start_task(task, service)
        )
        self._camera_toggle_btn.setText("启动中")
        self._camera_toggle_btn.setEnabled(False)
        self._camera_index_spin.setEnabled(False)
        self._set_camera_status("状态：摄像头正在启动")
        task.start()

    def _cleanup_camera_start_task(
        self,
        task: CameraStartTask,
        service: camera_mod.CameraService | None,
    ) -> None:
        if task is not self._camera_start_task or task.isRunning():
            return
        self._camera_start_task = None
        if service is None or service is not self._camera_service:
            return
        if not task.ok:
            error = task.error or "未知错误"
            self._camera_finish_status = f"状态：启动失败（{error}）"
            self._set_camera_status(self._camera_finish_status)
            self._log_line(f"摄像头启动失败：{error}")
            if "MediaPipe" in error:
                self._refresh_mediapipe_status(error)
            else:
                self._refresh_mediapipe_status()
            self._begin_camera_service_stop(service)
            return
        if self._closing:
            self._begin_camera_service_stop(service)
            return
        thread = CameraThread(service, mirrored=self._config.camera.mirror)
        self._camera_thread = thread
        thread.frame_ready.connect(
            lambda bgr, detection, thread=thread: self._on_camera_thread_frame(thread, bgr, detection)
        )
        thread.finished.connect(
            lambda thread=thread, service=service: self._cleanup_camera_thread(thread, service)
        )
        thread.start()
        self._camera_toggle_btn.setText("停止相机")
        self._camera_toggle_btn.setEnabled(True)
        self._camera_index_spin.setEnabled(False)
        if service.last_error:
            self._set_camera_status(f"状态：运行中，识别不可用（{service.last_error}）")
        else:
            self._set_camera_status("状态：运行中")
        self._log_line("摄像头已启动")

    def _begin_camera_service_stop(
        self,
        service: camera_mod.CameraService,
    ) -> CameraStopTask:
        task = self._camera_stop_task
        if task is not None:
            return task
        task = CameraStopTask(service)
        self._camera_stop_task = task
        task.finished.connect(
            lambda task=task, service=service: self._cleanup_camera_stop_task(task, service)
        )
        task.start()
        return task

    def _stop_camera(self, *, wait_ms: int = 0) -> bool:
        stop_started_at = time.monotonic()

        def wait_for(worker: QThread | None) -> None:
            if wait_ms <= 0 or worker is None or not worker.isRunning():
                return
            deadline = stop_started_at + wait_ms / 1000.0
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms > 0:
                worker.wait(remaining_ms)

        start_task = self._camera_start_task
        if start_task is not None:
            wait_for(start_task)
            if start_task.isRunning():
                self._camera_toggle_btn.setText("启动中")
                self._camera_toggle_btn.setEnabled(False)
                self._set_camera_status("状态：等待摄像头启动退出")
                return False
            self._cleanup_camera_start_task(start_task, self._camera_service)

        thread = self._camera_thread
        service = self._camera_service
        if thread is not None:
            thread.stop()
            wait_for(thread)
        if thread is not None and not thread.isRunning():
            self._cleanup_camera_thread(thread, service)

        stop_task = self._camera_stop_task
        if thread is None and service is not None and stop_task is None:
            stop_task = self._begin_camera_service_stop(service)
        wait_for(stop_task)
        if stop_task is not None and not stop_task.isRunning():
            self._cleanup_camera_stop_task(stop_task, service)

        if (
            self._camera_start_task is not None
            or self._camera_thread is not None
            or self._camera_stop_task is not None
        ):
            self._camera_toggle_btn.setText("停止中")
            self._camera_toggle_btn.setEnabled(False)
            self._set_camera_status("状态：摄像头仍在停止中")
            return False
        self._maybe_finalize_camera_stopped(service)
        return True

    def _cleanup_camera_thread(
        self,
        thread: CameraThread,
        service: camera_mod.CameraService | None,
    ) -> None:
        if thread is not self._camera_thread or thread.isRunning():
            return
        self._camera_thread = None
        error = getattr(thread, "error", "")
        if error:
            self._camera_finish_status = f"状态：运行异常（{error}）"
            self._log_line(f"摄像头读取异常：{error}")
        if (
            service is not None
            and service is self._camera_service
            and self._camera_stop_task is None
        ):
            self._begin_camera_service_stop(service)
            return
        self._maybe_finalize_camera_stopped(service)

    def _cleanup_camera_stop_task(
        self,
        task: CameraStopTask,
        service: camera_mod.CameraService | None,
    ) -> None:
        if task is not self._camera_stop_task or task.isRunning():
            return
        self._camera_stop_task = None
        if task.error:
            self._camera_finish_status = f"状态：停止异常（{task.error}）"
            self._log_line(f"摄像头停止异常：{task.error}")
        self._maybe_finalize_camera_stopped(service)

    def _maybe_finalize_camera_stopped(
        self,
        service: camera_mod.CameraService | None,
    ) -> None:
        if (
            self._camera_start_task is not None
            or self._camera_thread is not None
            or self._camera_stop_task is not None
        ):
            return
        if service is not None and service is not self._camera_service:
            return
        self._camera_service = None
        self._finalize_camera_stopped()

    def _finalize_camera_stopped(self) -> None:
        self._camera_toggle_btn.setText("启动相机")
        self._camera_toggle_btn.setEnabled(True)
        self._camera_index_spin.setEnabled(True)
        self._set_camera_status(self._camera_finish_status or "状态：未启动")
        self._camera_finish_status = None
        self._teleop_last_pose = None
        self._teleop_last_sent_pose = None
        self._update_teleop_splay_status(None)
        if self._teleop_check.isChecked():
            self._update_teleop_status("遥控：等待摄像头", ok=False)
        else:
            self._update_teleop_status("遥控：关闭", ok=True)
        self._refresh_mediapipe_status()
        self._camera_preview.on_camera_stopped()
        self._rps_panel.on_camera_stopped()
        self._log_line("摄像头已停止")

    def _on_camera_thread_frame(self, thread: CameraThread, bgr, detection) -> None:
        if thread is not self._camera_thread:
            return
        if self._camera_service is None or not self._camera_service.is_running:
            return
        self._on_camera_frame(bgr, detection)

    def _on_camera_frame(self, bgr, detection) -> None:
        self._camera_preview.on_frame(bgr, detection)
        self._rps_panel.on_frame(bgr, detection)
        self._handle_teleop_frame(detection)
        if self._camera_service is not None and self._camera_service.last_error:
            self._set_camera_status(f"状态：运行中，识别异常（{self._camera_service.last_error}）")
            if "MediaPipe" in self._camera_service.last_error:
                self._refresh_mediapipe_status(self._camera_service.last_error)

    def _handle_teleop_frame(self, detection) -> None:
        if not self._teleop_check.isChecked():
            return
        if self._camera_service is None or not self._camera_service.is_running:
            self._update_teleop_status("遥控：等待摄像头", ok=False)
            return
        if self._backend is None or not self._backend.is_connected:
            self._update_teleop_status("遥控：请先连接设备", ok=False)
            return
        if self._action_task is not None and self._action_task.isRunning():
            self._update_teleop_status("遥控：动作执行中暂停", ok=False)
            return
        if detection is None or not getattr(detection, "landmarks", None):
            self._update_teleop_status("遥控：等待手部识别", ok=True)
            return

        now = time.monotonic()
        min_interval = 1.0 / max(float(self._teleop_rate_spin.value()), 1.0)
        if now - self._teleop_last_send_at < min_interval:
            return

        try:
            pose: TeleopPose = landmarks_to_o20_positions(
                detection.landmarks,
                previous=self._teleop_last_pose,
                smoothing=self._teleop_smoothing_spin.value(),
                handedness=getattr(detection, "handedness", None),
                splay_gain=self._teleop_splay_gain_spin.value(),
                splay_deadzone_deg=self._teleop_splay_deadzone_spin.value(),
            )
        except Exception as exc:
            self._update_teleop_status(f"遥控：姿态解析失败 {exc}", ok=False)
            return

        previous_sent_pose = self._teleop_last_sent_pose
        self._teleop_last_pose = list(pose.positions)
        if previous_sent_pose is not None:
            max_delta = max(abs(a - b) for a, b in zip(pose.positions, previous_sent_pose))
            if max_delta < self._teleop_send_delta_spin.value():
                self._teleop_last_send_at = now
                return

        gesture = getattr(detection, "gesture", None) or "手部姿态"
        ok, _target_positions = self._queue_live_positions(
            "teleop",
            "手势遥控",
            pose.positions,
            speed=self._speed_spin.value(),
            sync_editor=True,
            success_status=f"遥控：已发送 {gesture}",
        )
        self._teleop_last_send_at = now
        if not ok:
            self._update_teleop_status("遥控：发送失败", ok=False)
            return
        self._update_teleop_splay_status(pose.positions)
        self._update_teleop_status(f"遥控：发送中 {gesture}", ok=True)

    def _on_mirror_changed(self) -> None:
        mirror = self._mirror_check.isChecked()
        self._camera_preview.set_mirror(mirror)
        self._rps_panel.set_mirror(mirror)
        if self._camera_thread is not None:
            self._camera_thread.set_mirrored(mirror)

    def _set_backend_status(self, text: str, *, ok: bool) -> None:
        self._backend_status.setObjectName("StatusOk" if ok else "StatusBad")
        self._backend_status.style().unpolish(self._backend_status)
        self._backend_status.style().polish(self._backend_status)
        full_text = f"设备：{text}"
        summary = text if len(text) <= 24 else f"{text[:22]}..."
        self._backend_status.setText(summary)
        self._backend_status.setToolTip(full_text)
        if hasattr(self, "_status_dot"):
            connected = self._backend is not None and self._backend.is_connected
            if not ok:
                color = "#ef4444"
            else:
                color = "#10b981" if connected else ("#f59e0b" if "连接中" in text else "#94a3b8")
            self._status_dot.setStyleSheet(f"color: {color}; font-size: 16px; background: transparent;")

    def _log_line(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        lines = str(text).splitlines() or [""]
        entry = "\n".join(f"[{stamp}] {line}" for line in lines)
        if hasattr(self, "_log"):
            self._log.append(entry)
        # 同步到状态栏（只显示最新一行）
        if hasattr(self, "statusBar"):
            self.statusBar().showMessage(f"[{stamp}] {lines[-1]}")
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("a", encoding="utf-8") as file:
                file.write(entry + "\n")
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self._closing = True
        self._timer.stop()
        self._connect_after_disconnect = False
        connect_task = self._connect_task
        if connect_task is not None:
            if connect_task.isRunning():
                connect_task.wait(3000)
                if connect_task.isRunning():
                    self._closing = False
                    self._timer.start()
                    self._info_panel.set_status("连接流程仍在执行，暂不能关闭", ok=False)
                    event.ignore()
                    return
            self._cleanup_connect_task(connect_task)
        for task in list(self._state_tasks):
            if task is None or not task.isRunning():
                continue
            task.wait(3000)
            if task.isRunning():
                self._closing = False
                self._timer.start()
                self._info_panel.set_status("状态读取仍在执行，请稍后再关闭", ok=False)
                event.ignore()
                return
        task = self._scan_task
        if task is not None and task.isRunning():
            task.wait(3000)
            if task.isRunning():
                self._closing = False
                self._timer.start()
                self._info_panel.set_status("设备诊断仍在执行，请稍后再关闭", ok=False)
                event.ignore()
                return
        self._cleanup_finished_background_tasks()
        if not self._request_stop(log=False, wait_ms=3000):
            self._closing = False
            self._timer.start()
            self._info_panel.set_status("动作仍在停止中，请稍后再关闭", ok=False)
            event.ignore()
            return
        if not self._stop_camera(wait_ms=3000):
            self._closing = False
            self._timer.start()
            self._info_panel.set_status("摄像头仍在停止中，请稍后再关闭", ok=False)
            event.ignore()
            return
        if not self._disconnect_backend(log=False):
            disconnect_task = self._disconnect_task
            if disconnect_task is not None and disconnect_task.isRunning():
                disconnect_task.wait(3000)
            if disconnect_task is not None and not disconnect_task.isRunning():
                self._cleanup_disconnect_task(disconnect_task)
            if (
                self._disconnect_requested
                or self._disconnect_task is not None
                or self._backend is not None
            ):
                self._closing = False
                self._timer.start()
                self._info_panel.set_status("设备 I/O 仍在停止中，请稍后再关闭", ok=False)
                event.ignore()
                return
        event.accept()

    def _cleanup_finished_background_tasks(self) -> None:
        if self._connect_task is not None and not self._connect_task.isRunning():
            self._cleanup_connect_task(self._connect_task)
        if self._disconnect_task is not None and not self._disconnect_task.isRunning():
            self._cleanup_disconnect_task(self._disconnect_task)
        for task in list(self._state_tasks):
            if not task.isRunning():
                self._cleanup_state_task(task)
        if self._scan_task is not None and not self._scan_task.isRunning():
            self._cleanup_scan_task(self._scan_task)
        if self._action_task is not None and not self._action_task.isRunning():
            self._cleanup_action_task(self._action_task)
        if self._camera_start_task is not None and not self._camera_start_task.isRunning():
            self._cleanup_camera_start_task(self._camera_start_task, self._camera_service)
        if self._camera_thread is not None and not self._camera_thread.isRunning():
            self._cleanup_camera_thread(self._camera_thread, self._camera_service)
        if self._camera_stop_task is not None and not self._camera_stop_task.isRunning():
            self._cleanup_camera_stop_task(self._camera_stop_task, self._camera_service)


def main(config_path: Path = DEFAULT_CONFIG_PATH) -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(config_path)
    window.show()
    return int(app.exec())
