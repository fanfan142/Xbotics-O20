from __future__ import annotations

import time
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from xbotics_o20 import backends
from xbotics_o20 import native_libs
from xbotics_o20.backends import DirectO20Backend, O20BackendError, Ros2TopicBackend
from xbotics_o20.joints import HOME_POSITIONS, JOINT_COUNT, clamp_positions, motor17_to_public20
from xbotics_o20.native_o20 import NativeO20Controller
from xbotics_o20.native_libs import NativeLibraryStatus


def test_default_runtime_lookup_does_not_probe_workspace_paths() -> None:
    assert backends._candidate_sdk_paths(None) == []
    assert native_libs._sdk_roots(None) == []


class FakeController:
    def __init__(self) -> None:
        self.velocity = None
        self.positions = None

    def set_default_velocity(self, speed: int) -> None:
        self.velocity = speed

    def set_joint_positions(self, positions: list[int]) -> bool:
        self.positions = positions
        return True


def test_direct_backend_sends_16_public_joints_with_sdk_padding() -> None:
    controller = FakeController()
    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = controller
    positions = list(HOME_POSITIONS)
    positions[5] = 42

    assert backend.send_positions(positions, speed=77)

    assert controller.velocity == 77
    assert controller.positions == [int(round(value)) for value in clamp_positions(positions)] + [0]


class FakeJoint:
    def __init__(self, value: int) -> None:
        self.current_current = value


class FakeModel:
    joints = {index: FakeJoint(index) for index in range(1, JOINT_COUNT + 1)}


def test_direct_backend_sensor_lists_only_require_16_joints() -> None:
    values = DirectO20Backend._read_joint_attr_list(FakeModel(), "current_current")

    assert values == [float(index) for index in range(1, JOINT_COUNT + 1)]


def test_direct_backend_disconnects_controller_on_failed_connect(monkeypatch) -> None:
    class FakeLock:
        released = False

        def acquire(self) -> bool:
            return True

        def release(self) -> None:
            self.released = True

    class FailingConnectController:
        last_instance = None

        def __init__(self, *, hand_type: str, canfd_device: int) -> None:
            self.hand_type = hand_type
            self.canfd_device = canfd_device
            self.disconnected = False
            FailingConnectController.last_instance = self

        def connect(self):
            return False, ""

        def disconnect(self) -> None:
            self.disconnected = True

    lock = FakeLock()
    monkeypatch.setattr(backends, "CanfdProcessLock", lambda _device: lock)
    monkeypatch.setattr(backends, "_canfd_usb_permission_error", lambda: "")
    monkeypatch.setattr(
        backends,
        "ensure_canfd_native_libraries",
        lambda _sdk_root: NativeLibraryStatus(Path("libcanbus.so"), Path("libusb-1.0.so"), "test"),
    )
    monkeypatch.setattr(backends, "_load_ros2_canfd_controller", lambda _sdk_root: FailingConnectController)

    backend = DirectO20Backend()

    assert backend.connect() is False
    assert FailingConnectController.last_instance is not None
    assert FailingConnectController.last_instance.disconnected is True
    assert lock.released is True


def test_direct_backend_uses_native_controller_for_hcanbus(monkeypatch) -> None:
    class FakeLock:
        released = False

        def acquire(self) -> bool:
            return True

        def release(self) -> None:
            self.released = True

    class FakeNativeController:
        last_instance = None

        def __init__(self, *, hand_type: str, canfd_device: int, sdk_root=None) -> None:
            self.hand_type = hand_type
            self.canfd_device = canfd_device
            self.sdk_root = sdk_root
            self.started = False
            FakeNativeController.last_instance = self

        def connect(self):
            return True, "左手"

        def start_monitoring(self) -> None:
            self.started = True

        def disconnect(self) -> None:
            return None

    lock = FakeLock()
    monkeypatch.setattr(backends, "CanfdProcessLock", lambda _device: lock)
    monkeypatch.setattr(backends, "_canfd_usb_permission_error", lambda: "")
    monkeypatch.setattr(
        backends,
        "ensure_canfd_native_libraries",
        lambda _sdk_root: NativeLibraryStatus(Path("HCanbus.dll"), None, "test", driver="hcanbus"),
    )
    monkeypatch.setattr(backends, "NativeO20Controller", FakeNativeController)
    monkeypatch.setattr(backends, "_load_ros2_canfd_controller", lambda _sdk_root: (_ for _ in ()).throw(RuntimeError("should not load controller")))

    backend = DirectO20Backend(side="left")

    assert backend.connect() is True
    assert FakeNativeController.last_instance is not None
    assert FakeNativeController.last_instance.started is True
    assert backend.side == "left"
    backend.disconnect()
    assert lock.released is True


def test_direct_backend_send_failure_sets_error() -> None:
    class ExplodingController(FakeController):
        model = SimpleNamespace(
            get_all_current_positions=lambda: list(HOME_POSITIONS),
            joints={},
        )

        def set_joint_positions(self, positions: list[int]) -> bool:
            raise RuntimeError("boom")

    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = ExplodingController()

    assert backend.send_positions(list(HOME_POSITIONS), speed=60) is False
    assert "boom" in backend.get_state().error


def test_direct_disconnect_releases_lock_when_controller_raises() -> None:
    class ExplodingController:
        def disconnect(self) -> None:
            raise RuntimeError("disconnect failed")

    class FakeLock:
        released = False

        def release(self) -> None:
            self.released = True

    backend = DirectO20Backend()
    lock = FakeLock()
    backend._connected = True
    backend._controller = ExplodingController()
    backend._process_lock = lock

    with pytest.raises(RuntimeError, match="disconnect failed"):
        backend.disconnect()

    assert backend.is_connected is False
    assert backend._controller is None
    assert backend._process_lock is None
    assert lock.released is True


def test_direct_state_read_raises_when_all_position_getters_fail() -> None:
    class BrokenModel:
        joints = {}

        def get_all_current_positions(self):
            raise RuntimeError("current unavailable")

        def get_all_target_positions(self):
            raise RuntimeError("target unavailable")

    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = SimpleNamespace(model=BrokenModel())

    with pytest.raises(O20BackendError, match="无法读取关节位置"):
        backend.get_state()


def test_direct_state_never_masks_current_position_failure_with_target() -> None:
    class BrokenCurrentModel:
        joints = {}

        @staticmethod
        def get_all_current_positions():
            raise RuntimeError("current unavailable")

        @staticmethod
        def get_all_target_positions():
            return list(HOME_POSITIONS)

    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = SimpleNamespace(model=BrokenCurrentModel())

    with pytest.raises(O20BackendError, match="current unavailable"):
        backend.get_state()


def test_direct_state_read_rejects_silent_canfd_timeouts() -> None:
    class CachedModel:
        joints = {}

        @staticmethod
        def get_all_current_positions():
            return [42] * JOINT_COUNT

    class SilentController:
        model = CachedModel()

        @staticmethod
        def _read_current_positions() -> bool:
            return False

        @staticmethod
        def _read_current_temperatures() -> bool:
            return False

        @staticmethod
        def _read_motor_currents() -> bool:
            return False

        @staticmethod
        def _read_error_status() -> bool:
            return False

    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = SilentController()

    with pytest.raises(O20BackendError, match="未收到设备响应"):
        backend.get_state()
    with pytest.raises(O20BackendError, match="未收到设备响应"):
        backend.get_state()


def test_native_read_helpers_report_empty_frames(monkeypatch) -> None:
    controller = NativeO20Controller()
    monkeypatch.setattr(controller, "_read_register", lambda *_args, **_kwargs: [])

    assert controller._read_current_positions() is False
    assert controller._read_current_temperatures() is False
    assert controller._read_motor_currents() is False
    assert controller._read_error_status() is False


def test_native_read_helpers_reject_truncated_frames(monkeypatch) -> None:
    controller = NativeO20Controller()

    monkeypatch.setattr(
        controller,
        "_read_register",
        lambda *_args, **_kwargs: [SimpleNamespace(data=b"\x01" * (JOINT_COUNT - 1))],
    )
    assert controller._read_current_temperatures() is False
    assert controller._read_error_status() is False

    short_currents = b"\x01\x00" * (JOINT_COUNT - 1)
    monkeypatch.setattr(
        controller,
        "_read_register",
        lambda *_args, **_kwargs: [SimpleNamespace(data=short_currents)],
    )
    assert controller._read_motor_currents() is False


def test_direct_backend_detects_stale_async_sdk_model() -> None:
    model = SimpleNamespace(
        last_update_time=time.time() - 5.0,
        get_all_current_positions=lambda: list(HOME_POSITIONS),
        joints={},
    )
    backend = DirectO20Backend()
    backend._connected = True
    backend._controller = SimpleNamespace(model=model)

    with pytest.raises(O20BackendError, match="未更新"):
        backend.get_state()

    model.last_update_time = time.time()
    state = backend.get_state()
    assert state.connected is True
    assert state.positions == list(HOME_POSITIONS)

    for value in (True, None, "5"):
        model.last_update_time = value
        assert backend._stale_sdk_model_errors() == []


def test_native_disconnect_without_connection_does_not_touch_bus(monkeypatch) -> None:
    controller = NativeO20Controller()
    calls: list[str] = []
    monkeypatch.setattr(controller._bus, "close_device", lambda: calls.append("close"))

    controller.disconnect()

    assert calls == []
    assert controller.is_connected is False


def test_native_send_positions_does_not_fake_current_positions(monkeypatch) -> None:
    controller = NativeO20Controller()
    controller.is_connected = True
    monkeypatch.setattr(controller, "_send_register", lambda *_args, **_kwargs: True)
    positions = list(HOME_POSITIONS)
    positions[5] = 42.0

    assert controller.set_joint_positions([int(value) for value in positions] + [0]) is True

    assert controller.model.get_all_current_positions() == [0] * JOINT_COUNT
    assert controller.model.get_all_target_positions()[5] == 42


def test_ros2_disconnect_cleans_state_when_destroy_raises() -> None:
    class ExplodingNode:
        def destroy_node(self) -> None:
            raise RuntimeError("destroy failed")

    class FakeRclpy:
        shutdown_called = False

        @staticmethod
        def ok() -> bool:
            return True

        def shutdown(self) -> None:
            self.shutdown_called = True

    backend = Ros2TopicBackend()
    rclpy = FakeRclpy()
    backend._connected = True
    backend._node = ExplodingNode()
    backend._publisher = object()
    backend._rclpy = rclpy
    backend._shutdown_rclpy = True
    backend._state_msg = object()

    with pytest.raises(RuntimeError, match="destroy failed"):
        backend.disconnect()

    assert backend.is_connected is False
    assert backend._node is None
    assert backend._publisher is None
    assert backend._state_msg is None
    assert backend._rclpy is None
    assert rclpy.shutdown_called is True


def test_ros2_connect_rolls_back_node_and_context_on_setup_failure(monkeypatch) -> None:
    class FakeNode:
        destroyed = False

        def create_publisher(self, *_args):
            raise RuntimeError("publisher failed")

        def destroy_node(self) -> None:
            self.destroyed = True

    node = FakeNode()
    rclpy = ModuleType("rclpy")
    rclpy.running = False
    rclpy.shutdown_called = False
    rclpy.ok = lambda: rclpy.running  # type: ignore[attr-defined]

    def init(*, args=None) -> None:
        del args
        rclpy.running = True

    def shutdown() -> None:
        rclpy.running = False
        rclpy.shutdown_called = True

    rclpy.init = init  # type: ignore[attr-defined]
    rclpy.shutdown = shutdown  # type: ignore[attr-defined]
    rclpy.create_node = lambda _name: node  # type: ignore[attr-defined]
    sensor_msgs = ModuleType("sensor_msgs")
    sensor_msgs.__path__ = []  # type: ignore[attr-defined]
    sensor_msgs_msg = ModuleType("sensor_msgs.msg")
    sensor_msgs_msg.JointState = type("JointState", (), {})
    monkeypatch.setitem(sys.modules, "rclpy", rclpy)
    monkeypatch.setitem(sys.modules, "sensor_msgs", sensor_msgs)
    monkeypatch.setitem(sys.modules, "sensor_msgs.msg", sensor_msgs_msg)

    backend = Ros2TopicBackend()
    with pytest.raises(RuntimeError, match="publisher failed"):
        backend.connect()

    assert backend.is_connected is False
    assert backend._node is None
    assert backend._publisher is None
    assert backend._rclpy is None
    assert node.destroyed is True
    assert rclpy.shutdown_called is True


def test_ros2_state_subscription_keeps_only_latest_message(monkeypatch) -> None:
    class FakeNode:
        subscription_depth = None

        def create_publisher(self, *_args):
            return object()

        def create_subscription(self, _cls, _topic, _callback, depth):
            self.subscription_depth = depth
            return object()

        def destroy_node(self) -> None:
            pass

    node = FakeNode()
    rclpy = ModuleType("rclpy")
    rclpy.ok = lambda: True  # type: ignore[attr-defined]
    rclpy.create_node = lambda _name: node  # type: ignore[attr-defined]
    sensor_msgs = ModuleType("sensor_msgs")
    sensor_msgs.__path__ = []  # type: ignore[attr-defined]
    sensor_msgs_msg = ModuleType("sensor_msgs.msg")
    sensor_msgs_msg.JointState = type("JointState", (), {})
    monkeypatch.setitem(sys.modules, "rclpy", rclpy)
    monkeypatch.setitem(sys.modules, "sensor_msgs", sensor_msgs)
    monkeypatch.setitem(sys.modules, "sensor_msgs.msg", sensor_msgs_msg)

    backend = Ros2TopicBackend()
    assert backend.connect() is True
    assert node.subscription_depth == 1
    backend.disconnect()


def test_ros2_state_requires_a_received_message() -> None:
    backend = Ros2TopicBackend()
    backend._connected = True

    with pytest.raises(O20BackendError, match="尚未收到"):
        backend.get_state()


def test_ros2_state_rejects_stale_message() -> None:
    backend = Ros2TopicBackend()
    backend._connected = True
    backend._state_msg = SimpleNamespace(position=motor17_to_public20(HOME_POSITIONS))
    backend._state_received_at = time.monotonic() - 4.0

    with pytest.raises(O20BackendError, match="已过期"):
        backend.get_state()
