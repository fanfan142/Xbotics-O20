import json

from xbotics_o20.config import (
    CONFIG_SCHEMA_VERSION,
    PROJECT_ROOT,
    app_config_from_dict,
    load_app_config,
    resolve_resource_path,
    resource_roots,
    save_app_config,
)


def test_config_normalizes_bad_values():
    config = app_config_from_dict(
        {
            "o20": {
                "backend": "bad",
                "side": "up",
                "canfd_device": "x",
                "default_speed": 999,
            },
            "safety": {
                "max_step_per_frame": "abc",
                "min_frame_dt_s": -1,
                "return_home_speed": 999,
                "return_home_on_stop": "false",
            },
            "camera": {
                "camera_index": -2,
                "detection_fps": "fast",
                "mirror": "no",
            },
        }
    )

    assert config.o20.backend == "direct"
    assert config.schema_version == CONFIG_SCHEMA_VERSION
    assert config.o20.side == "left"
    assert config.o20.canfd_device == 0
    assert config.o20.default_speed == 130
    assert config.safety.max_step_per_frame == 45.0
    assert config.safety.min_frame_dt_s == 0.0
    assert config.safety.return_home_speed == 130
    assert config.safety.return_home_on_stop is False
    assert config.camera.camera_index == 0
    assert config.camera.detection_fps == 20.0
    assert config.camera.mirror is False


def test_config_normalizes_non_finite_numbers_partial_flags_and_blank_text():
    config = app_config_from_dict(
        {
            "o20": {
                "start_monitoring": 0,
                "calibrate_on_connect": 1,
                "sdk_root": "  /opt/o20  ",
            },
            "safety": {
                "max_step_per_frame": float("nan"),
                "max_current_ma": float("inf"),
                "min_frame_dt_s": 1,
                "stop_on_read_error": 0,
            },
            "action_library": {"path": "   "},
            "ui": {
                "window_title": "   ",
                "show_positions": "no",
                "show_public20": 1,
                "show_current": 0,
            },
        }
    )

    assert config.o20.start_monitoring is False
    assert config.o20.calibrate_on_connect is True
    assert config.o20.sdk_root == "/opt/o20"
    assert config.safety.max_step_per_frame == 45.0
    assert config.safety.max_current_ma == 1200.0
    assert config.safety.min_frame_dt_s == 1.0
    assert config.safety.stop_on_read_error is False
    assert config.action_library.path == "runtime/action_library/actions.json"
    assert config.ui.window_title == "Xbotics O20 控制台"
    assert config.ui.show_positions is False
    assert config.ui.show_public20 is True
    assert config.ui.show_current is False


def test_default_config_leaves_abduction_space_unlocked():
    config = app_config_from_dict({})

    assert config.safety.puppet_safe_mode is False


def test_config_can_enable_puppet_safe_mode_explicitly():
    config = app_config_from_dict({"safety": {"puppet_safe_mode": "true"}})

    assert config.safety.puppet_safe_mode is True


def test_load_app_config_backs_up_invalid_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{bad json", encoding="utf-8")

    config = load_app_config(path)

    assert config.o20.backend == "direct"
    assert not path.exists()
    backups = list(tmp_path.glob("config.json.invalid-*"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{bad json"


def test_load_app_config_accepts_old_partial_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"o20": {"backend": "mock"}}), encoding="utf-8")

    config = load_app_config(path)

    assert config.schema_version == CONFIG_SCHEMA_VERSION
    assert config.o20.backend == "mock"
    assert config.o20.side == "left"
    assert config.camera.mirror is False


def test_save_app_config_writes_complete_schema(tmp_path):
    path = tmp_path / "config.json"
    config = app_config_from_dict({"o20": {"backend": "mock"}})

    save_app_config(path, config)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == CONFIG_SCHEMA_VERSION
    assert set(payload) == {"schema_version", "o20", "safety", "action_library", "ui", "camera"}
    assert payload["o20"]["backend"] == "mock"


def test_resource_roots_include_project_root():
    assert PROJECT_ROOT in resource_roots()


def test_resolve_resource_path_finds_bundled_mediapipe_model():
    path = resolve_resource_path("assets/hand_landmarker.task")

    assert path.exists()
    assert path.name == "hand_landmarker.task"


def test_resolve_resource_path_finds_bundled_hcanbus_dll():
    path = resolve_resource_path("resources/canfd/win-x64/HCanbus.dll")

    assert path.exists()
    assert path.name == "HCanbus.dll"
