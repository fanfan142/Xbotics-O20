from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 没有 tomllib
    tomllib = None  # type: ignore[assignment]


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUN_CONSOLE = PROJECT_ROOT / "run_console.py"


def _load_launcher(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("portable_run_console", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _venv_python(root: Path) -> Path:
    if os.name == "nt":
        return root / ".venv" / "Scripts" / "python.exe"
    return root / ".venv" / "bin" / "python"


def _portable_clone(
    tmp_path: Path, *, name: str = "clone", create_venv: bool = True
) -> tuple[Path, Path, Path, ModuleType]:
    repo = tmp_path / name
    repo.mkdir()
    runner = repo / "run_console.py"
    runner.write_text(RUN_CONSOLE.read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "requirements.txt").write_text(
        (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    venv_python = _venv_python(repo)
    if create_venv:
        venv_python.parent.mkdir(parents=True)
        venv_python.touch()
    return repo, runner, venv_python, _load_launcher(runner)


def _stub_desktop_console(monkeypatch, exit_code: int) -> list[tuple[object, ...]]:
    calls: list[tuple[object, ...]] = []
    package = ModuleType("xbotics_o20")
    package.__path__ = []  # type: ignore[attr-defined]
    desktop_console = ModuleType("xbotics_o20.desktop_console")

    def desktop_main(*args) -> int:
        calls.append(args)
        return exit_code

    desktop_console.main = desktop_main  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "xbotics_o20", package)
    monkeypatch.setitem(sys.modules, "xbotics_o20.desktop_console", desktop_console)
    return calls


def test_first_run_bootstraps_repo_venv_from_any_working_directory(
    tmp_path: Path, monkeypatch
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    repo, runner, venv_python, launcher = _portable_clone(
        tmp_path, name="portable clone", create_venv=False
    )
    host_python = tmp_path / "host" / "python.exe"
    monkeypatch.setattr(launcher.sys, "executable", str(host_python))
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path / "host"))

    calls: list[tuple[list[str], dict[str, object]]] = []
    dependency_checks = iter((1, 0))

    def fake_run(command, **kwargs):
        normalized = [str(item) for item in command]
        calls.append((normalized, kwargs))
        if normalized[1:3] == ["-m", "venv"]:
            venv_python.parent.mkdir(parents=True)
            venv_python.touch()
            return subprocess.CompletedProcess(normalized, 0)
        if normalized[1:3] == ["-c", launcher._VENV_RUNTIME_CHECK]:
            return subprocess.CompletedProcess(normalized, 0)
        if normalized[1:3] == ["-c", launcher._DEPENDENCY_CHECK]:
            return subprocess.CompletedProcess(normalized, next(dependency_checks))
        return subprocess.CompletedProcess(normalized, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher.main() == 0
    assert calls[0][0] == [str(host_python), "-m", "venv", str(repo / ".venv")]
    assert calls[1][0][0:3] == [str(venv_python), "-c", launcher._VENV_RUNTIME_CHECK]
    assert calls[2][0][0:3] == [str(venv_python), "-c", launcher._DEPENDENCY_CHECK]
    assert calls[3][0] == [
        str(venv_python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "-r",
        str(repo / "requirements.txt"),
    ]
    assert calls[4][0][0:3] == [str(venv_python), "-c", launcher._DEPENDENCY_CHECK]
    assert calls[5][0][0:4] == [str(venv_python), "-m", "pip", "check"]
    assert calls[6][0] == [str(venv_python), str(runner)]
    assert all(call_kwargs["cwd"] == str(repo) for _, call_kwargs in calls)


def test_dependency_manifests_share_one_conflict_free_set() -> None:
    if tomllib is None:
        pytest.skip("tomllib 需要 Python 3.11+，Python 3.10 下跳过 pyproject 元数据比对")
    requirements = [
        line.strip()
        for line in (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)

    assert project["project"]["dependencies"] == requirements
    assert project["project"]["requires-python"] == ">=3.10,<3.14"
    assert not any(item.lower().startswith("opencv-python") for item in requirements)
    assert "opencv-contrib-python>=4.12,<5" in requirements
    camera_requirements = [
        line.strip()
        for line in (PROJECT_ROOT / "requirements-camera.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert camera_requirements == ["-r requirements.txt"]


def test_windows_launcher_is_location_relative_and_never_activates_a_venv() -> None:
    raw = (PROJECT_ROOT / "run.bat").read_bytes()
    batch = raw.decode("utf-8")

    assert '"%~dp0run_console.py"' in batch
    assert "3.13 3.12 3.11 3.10" in batch
    assert "activate" not in batch.lower()
    assert "enabledelayedexpansion" not in batch.lower()
    # cmd.exe 会错误解析 LF-only 的批处理文件（实测会报“'ensions' 不是内部或外部命令”）
    assert b"\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")
    # 仓库 blob 以 LF 存储，必须靠 .gitattributes 保证任何平台检出后都是 CRLF
    attributes = (PROJECT_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.bat text eol=crlf" in attributes


def test_bootstrap_lock_serializes_concurrent_launchers(tmp_path: Path) -> None:
    repo, runner, _venv_python, _launcher = _portable_clone(tmp_path)
    log_path = tmp_path / "lock-order.log"

    def append_line(tag: str, indent: str = "") -> str:
        return (
            f"{indent}with open({str(log_path)!r}, 'a', encoding='utf-8') as stream:\n"
            f"{indent}    stream.write({tag!r} + '\\n')\n"
            f"{indent}    stream.flush()\n"
        )

    def probe(tag: str, *, wait_for: str | None = None) -> subprocess.Popen[str]:
        lines = [
            "import importlib.util, time",
            f"spec = importlib.util.spec_from_file_location('launcher_probe', {str(runner)!r})",
            "module = importlib.util.module_from_spec(spec)",
            "spec.loader.exec_module(module)",
            append_line(f"{tag}-request"),
            "with module._bootstrap_lock():",
            append_line(f"{tag}-in", "    "),
        ]
        if wait_for is not None:
            # 持有锁直到另一个进程已发出请求，确保两者确实发生竞争，而不是串行错开。
            lines.extend(
                [
                    "    deadline = time.monotonic() + 10.0",
                    f"    while {wait_for!r} not in open({str(log_path)!r}, 'r', encoding='utf-8').read():",
                    "        if time.monotonic() > deadline:",
                    "            raise SystemExit(3)",
                    "        time.sleep(0.01)",
                    "    time.sleep(0.2)",
                ]
            )
        else:
            lines.append("    time.sleep(0.05)")
        lines.append(append_line(f"{tag}-out", "    "))
        return subprocess.Popen(
            [sys.executable, "-c", "\n".join(lines)],
            cwd=str(tmp_path),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    first = probe("A", wait_for="B-request")
    second = None
    try:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if log_path.exists() and "A-in" in log_path.read_text(encoding="utf-8"):
                break
            time.sleep(0.05)
        else:
            pytest.fail("第一个启动器未能在 10 秒内获取启动锁")
        second = probe("B")
        out_a, err_a = first.communicate(timeout=30)
        out_b, err_b = second.communicate(timeout=30)
    finally:
        for process in (first, second):
            if process is not None and process.poll() is None:
                process.kill()
    assert first.returncode == 0, err_a
    assert second is not None and second.returncode == 0, err_b
    assert "等待其完成" in out_b
    assert log_path.read_text(encoding="utf-8").splitlines() == [
        "A-request",
        "A-in",
        "B-request",
        "A-out",
        "B-in",
        "B-out",
    ]
    assert (repo / ".xbotics_o20_bootstrap.lock").exists()


def test_bootstrap_lock_releases_when_body_raises(tmp_path: Path) -> None:
    _repo, _runner, _venv_python, launcher = _portable_clone(tmp_path)

    with pytest.raises(RuntimeError, match="boom"):
        with launcher._bootstrap_lock():
            raise RuntimeError("boom")

    with launcher._bootstrap_lock():
        pass


def test_complete_repo_venv_skips_creation_and_install(tmp_path: Path, monkeypatch) -> None:
    repo, runner, venv_python, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path / "host"))

    calls: list[list[str]] = []
    lock_state = {"held": False}

    class TrackingLock:
        def __enter__(self):
            lock_state["held"] = True

        def __exit__(self, *_args):
            lock_state["held"] = False

    monkeypatch.setattr(launcher, "_bootstrap_lock", TrackingLock)

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        calls.append(normalized)
        if normalized == [str(venv_python), str(runner)]:
            assert lock_state["held"] is False
            return subprocess.CompletedProcess(normalized, 17)
        if normalized[1:4] == ["-m", "pip", "check"]:
            return subprocess.CompletedProcess(normalized, 0)
        return subprocess.CompletedProcess(
            normalized, 0 if normalized[1] == "-c" else 17
        )

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher.main() == 17
    assert len(calls) == 4
    assert calls[0][0:3] == [str(venv_python), "-c", launcher._VENV_RUNTIME_CHECK]
    assert calls[1][0:3] == [str(venv_python), "-c", launcher._DEPENDENCY_CHECK]
    assert calls[2][0:4] == [str(venv_python), "-m", "pip", "check"]
    assert calls[3] == [str(venv_python), str(runner)]
    assert all("install" not in command and "uninstall" not in command for command in calls)
    assert all("venv" not in command[1:] for command in calls)


def test_conflicting_opencv_distributions_are_repaired_inside_repo_venv(
    tmp_path: Path, monkeypatch
) -> None:
    repo, _runner, venv_python, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path / "host"))

    calls: list[list[str]] = []
    dependency_checks = iter((2, 0))

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        calls.append(normalized)
        if normalized[1:3] == ["-c", launcher._VENV_RUNTIME_CHECK]:
            return subprocess.CompletedProcess(normalized, 0)
        if normalized[1:3] == ["-c", launcher._DEPENDENCY_CHECK]:
            return subprocess.CompletedProcess(normalized, next(dependency_checks))
        return subprocess.CompletedProcess(normalized, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher.main() == 0
    uninstall = next(command for command in calls if "uninstall" in command)
    install = next(command for command in calls if "install" in command)
    assert uninstall[0] == install[0] == str(venv_python)
    assert "opencv-python" in uninstall
    assert "opencv-contrib-python" in uninstall
    assert str(repo / "requirements.txt") in install


def test_install_failure_is_short_and_does_not_launch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _repo, runner, venv_python, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path / "host"))
    calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        calls.append(normalized)
        if normalized[1:3] == ["-c", launcher._VENV_RUNTIME_CHECK]:
            return subprocess.CompletedProcess(normalized, 0)
        return subprocess.CompletedProcess(
            normalized,
            1 if normalized[1:3] == ["-c", launcher._DEPENDENCY_CHECK] or normalized[1] == "-m" else 0,
        )

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher.main() == 1
    assert "启动失败：依赖安装失败，请检查网络连接后重试。" in capsys.readouterr().err
    assert [str(venv_python), str(runner)] not in calls


def test_repo_venv_calls_desktop_main_without_a_config_argument(
    tmp_path: Path, monkeypatch
) -> None:
    repo, _runner, venv_python, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(repo / ".venv"))
    process_calls: list[list[str]] = []

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        process_calls.append(normalized)
        return subprocess.CompletedProcess(normalized, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    calls = _stub_desktop_console(monkeypatch, 23)

    assert launcher.main() == 23
    assert calls == [()]
    assert len(process_calls) == 3
    assert process_calls[0][0:3] == [str(venv_python), "-c", launcher._VENV_RUNTIME_CHECK]
    assert process_calls[1][0:3] == [str(venv_python), "-c", launcher._DEPENDENCY_CHECK]
    assert process_calls[2][0:4] == [str(venv_python), "-m", "pip", "check"]


def test_empty_activated_repo_venv_installs_before_opening_ui(
    tmp_path: Path, monkeypatch
) -> None:
    repo, _runner, _venv_python_path, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(repo / ".venv"))
    process_calls: list[list[str]] = []
    dependency_checks = iter((1, 0))

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        process_calls.append(normalized)
        if normalized[1:3] == ["-c", launcher._VENV_RUNTIME_CHECK]:
            return subprocess.CompletedProcess(normalized, 0)
        if normalized[1:3] == ["-c", launcher._DEPENDENCY_CHECK]:
            return subprocess.CompletedProcess(normalized, next(dependency_checks))
        return subprocess.CompletedProcess(normalized, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    desktop_calls = _stub_desktop_console(monkeypatch, 29)

    assert launcher.main() == 29
    assert any(command[1:4] == ["-m", "pip", "install"] for command in process_calls)
    assert desktop_calls == [()]


def test_invalid_existing_repo_venv_is_rebuilt(tmp_path: Path, monkeypatch) -> None:
    repo, runner, venv_python, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path / "host"))
    calls: list[list[str]] = []
    runtime_checks = iter((1, 0))

    def fake_run(command, **_kwargs):
        normalized = [str(item) for item in command]
        calls.append(normalized)
        if normalized[1:3] == ["-c", launcher._VENV_RUNTIME_CHECK]:
            return subprocess.CompletedProcess(normalized, next(runtime_checks))
        if normalized[1:3] == ["-c", launcher._DEPENDENCY_CHECK]:
            return subprocess.CompletedProcess(normalized, 0)
        if normalized[1:3] == ["-m", "venv"]:
            return subprocess.CompletedProcess(normalized, 0)
        if normalized == [str(venv_python), str(runner)]:
            return subprocess.CompletedProcess(normalized, 31)
        return subprocess.CompletedProcess(normalized, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)

    assert launcher.main() == 31
    rebuild = next(command for command in calls if command[1:3] == ["-m", "venv"])
    assert rebuild == [
        launcher.sys.executable,
        "-m",
        "venv",
        str(repo / ".venv"),
    ]
    install = next(command for command in calls if command[1:4] == ["-m", "pip", "install"])
    assert "--force-reinstall" in install


def test_unsupported_python_implementation_fails_before_bootstrap(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    _repo, _runner, _venv_python_path, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher.platform, "python_implementation", lambda: "PyPy")
    calls: list[list[str]] = []
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda command, **_kwargs: calls.append([str(item) for item in command]),
    )

    assert launcher.main() == 1
    assert calls == []
    assert "64 位 CPython" in capsys.readouterr().err


def test_supported_python_rejects_unsupported_version_bits_platform_and_arch(
    tmp_path: Path, monkeypatch
) -> None:
    _repo, _runner, _venv_python_path, launcher = _portable_clone(tmp_path)
    assert launcher._supported_python() is True

    with monkeypatch.context() as patch:
        patch.setattr(launcher.sys, "version_info", (3, 9, 0))
        assert launcher._supported_python() is False
    with monkeypatch.context() as patch:
        patch.setattr(launcher.sys, "version_info", (3, 14, 0))
        assert launcher._supported_python() is False
    with monkeypatch.context() as patch:
        patch.setattr(launcher.struct, "calcsize", lambda _format: 4)
        assert launcher._supported_python() is False
    with monkeypatch.context() as patch:
        patch.setattr(launcher.sys, "platform", "darwin")
        assert launcher._supported_python() is False
    with monkeypatch.context() as patch:
        patch.setattr(launcher.platform, "machine", lambda: "aarch64")
        assert launcher._supported_python() is False
    assert launcher._supported_python() is True


def test_linked_venv_is_never_modified(tmp_path: Path, monkeypatch, capsys) -> None:
    _repo, _runner, _venv_python_path, launcher = _portable_clone(tmp_path)
    monkeypatch.setattr(launcher, "_venv_is_usable", lambda: True)
    monkeypatch.setattr(launcher, "_venv_dir_is_link", lambda: True)
    calls: list[list[str]] = []
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda command, **_kwargs: calls.append([str(item) for item in command]),
    )

    assert launcher.main() == 1
    assert calls == []
    assert "拒绝自动修改" in capsys.readouterr().err
