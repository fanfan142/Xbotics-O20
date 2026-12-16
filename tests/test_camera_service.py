from __future__ import annotations

import time

from xbotics_o20 import camera_service


def test_camera_service_requires_mediapipe(monkeypatch) -> None:
    monkeypatch.setattr(camera_service, "camera_dependency_error", lambda: "")
    monkeypatch.setattr(camera_service, "mediapipe_dependency_error", lambda: "未安装 MediaPipe")

    service = camera_service.CameraService()

    assert service.start() is False
    assert service.last_error == "未安装 MediaPipe"


def test_camera_service_checks_device_before_opencv(monkeypatch) -> None:
    monkeypatch.setattr(camera_service, "camera_dependency_error", lambda: "")
    monkeypatch.setattr(camera_service, "mediapipe_dependency_error", lambda: "")
    monkeypatch.setattr(camera_service, "camera_device_error", lambda index: f"摄像头设备不存在：/dev/video{index}")

    service = camera_service.CameraService(camera_index=7)

    assert service.start() is False
    assert service.last_error == "摄像头设备不存在：/dev/video7"


def test_camera_service_mirrors_frame_before_return(monkeypatch) -> None:
    class FakeCv2:
        @staticmethod
        def flip(frame, code):
            return f"flipped:{frame}:{code}"

    class FakeCap:
        def read(self):
            return True, "raw"

    monkeypatch.setattr(camera_service, "cv2", FakeCv2)
    service = camera_service.CameraService()
    service._running = True
    service._cap = FakeCap()
    service._last_detection_at = time.monotonic()
    service._detection_interval_s = 10.0

    mirrored_frame, _detection = service.read_frame(mirrored=True)
    raw_frame, _detection = service.read_frame(mirrored=False)

    assert mirrored_frame == "flipped:raw:1"
    assert raw_frame == "raw"


def test_camera_service_releases_capture_when_mediapipe_init_fails(monkeypatch) -> None:
    class FakeCap:
        released = False

        def isOpened(self):
            return True

        def release(self):
            self.released = True

    cap = FakeCap()
    monkeypatch.setattr(camera_service, "camera_dependency_error", lambda: "")
    monkeypatch.setattr(camera_service, "mediapipe_dependency_error", lambda: "")
    monkeypatch.setattr(camera_service, "camera_device_error", lambda _index: "")
    monkeypatch.setattr(camera_service.cv2, "VideoCapture", lambda *_args: cap)
    service = camera_service.CameraService()
    monkeypatch.setattr(service, "_configure_capture", lambda _cap: None)
    monkeypatch.setattr(service, "_create_landmarker", lambda: None)

    assert service.start() is False
    assert service.is_running is False
    assert cap.released is True
    assert service._cap is None
    assert service.last_error == "MediaPipe 初始化失败"
