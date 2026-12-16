from __future__ import annotations

import tarfile

import pytest

from xbotics_o20 import config, native_libs, process_lock


def test_default_user_config_falls_back_to_bundled_defaults(tmp_path, monkeypatch) -> None:
    user_config = tmp_path / "config.json"
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", user_config)

    loaded = config.load_app_config(user_config)

    assert loaded.o20.backend == "mock"
    assert loaded.camera.detection_fps == 30.0
    assert not user_config.exists()


def test_invalid_user_config_is_backed_up_before_safe_fallback(tmp_path, monkeypatch) -> None:
    user_config = tmp_path / "config.json"
    user_config.write_text("{invalid", encoding="utf-8")
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", user_config)

    loaded = config.load_app_config(user_config)

    assert loaded.o20.backend == "mock"
    assert not user_config.exists()
    assert len(list(tmp_path.glob("config.json.invalid-*"))) == 1


def test_action_library_is_seeded_outside_the_read_only_resources(tmp_path) -> None:
    source = config.resolve_resource_path("runtime/action_library/actions.json")

    target = config.resolve_action_library_path(
        "runtime/action_library/actions.json",
        data_root=tmp_path,
    )

    assert target == (tmp_path / "action_library" / "actions.json").resolve()
    assert target.read_bytes() == source.read_bytes()
    assert target != source


def test_atomic_write_leaves_no_temporary_file(tmp_path) -> None:
    target = tmp_path / "nested" / "settings.json"

    config.atomic_write_text(target, '{"ok": true}\n')

    assert target.read_text(encoding="utf-8") == '{"ok": true}\n'
    assert list(target.parent.glob(".*.tmp")) == []


def test_process_lock_uses_user_data_root(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(process_lock, "USER_DATA_ROOT", tmp_path)

    lock = process_lock.CanfdProcessLock(2)

    assert lock.path == tmp_path / "locks" / "canfd-2.lock"


def test_process_lock_blocks_second_holder_until_released(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(process_lock, "USER_DATA_ROOT", tmp_path)
    first = process_lock.CanfdProcessLock(0)
    second = process_lock.CanfdProcessLock(0)

    assert first.acquire() is True
    try:
        assert second.acquire() is False
        with pytest.raises(RuntimeError, match="正被其他 xbotics_o20 进程占用"):
            with process_lock.CanfdProcessLock(0):
                pass
    finally:
        first.release()

    assert second.acquire() is True
    second.release()
    with process_lock.CanfdProcessLock(0) as held:
        assert held.path.exists()


def test_native_archive_rejects_symbolic_links(tmp_path) -> None:
    archive = tmp_path / "unsafe.tar"
    with tarfile.open(archive, "w") as package:
        link = tarfile.TarInfo("libcanbus.so")
        link.type = tarfile.SYMTYPE
        link.linkname = "../../outside"
        package.addfile(link)

    with pytest.raises(RuntimeError, match="不安全路径"):
        native_libs._safe_extract_archive(archive, tmp_path / "extract")
