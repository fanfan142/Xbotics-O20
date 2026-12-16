#!/usr/bin/env python3
from __future__ import annotations

import os
import platform
import stat
import struct
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path


ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
BOOTSTRAP_LOCK = ROOT / ".xbotics_o20_bootstrap.lock"
VENV_PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
SUPPORTED_PYTHON_MIN = (3, 10)
SUPPORTED_PYTHON_MAX = (3, 14)

_VENV_RUNTIME_CHECK = r"""
import platform
import struct
import sys
from pathlib import Path

supported = (
    (3, 10) <= sys.version_info[:2] < (3, 14)
    and struct.calcsize("P") * 8 == 64
    and platform.python_implementation() == "CPython"
    and sys.platform in {"win32", "linux"}
    and platform.machine().lower() in {"amd64", "x86_64"}
    and Path(sys.prefix).resolve() == Path(sys.argv[1]).resolve()
    and Path(sys.prefix).resolve() != Path(sys.base_prefix).resolve()
)
raise SystemExit(0 if supported else 1)
"""

_DEPENDENCY_CHECK = r"""
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

try:
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.version import Version
except ImportError:
    raise SystemExit(1)


def installed(distribution):
    try:
        return version(distribution)
    except PackageNotFoundError:
        return None


conflicts = (
    "opencv-python",
    "opencv-python-headless",
    "opencv-contrib-python-headless",
)
if any(installed(name) is not None for name in conflicts):
    raise SystemExit(2)

requirements_path = Path(sys.argv[1])
try:
    lines = requirements_path.read_text(encoding="utf-8").splitlines()
    requirements = [
        Requirement(line)
        for raw_line in lines
        if (line := raw_line.strip()) and not line.startswith("#")
    ]
except (OSError, ValueError):
    raise SystemExit(1)

for requirement in requirements:
    if requirement.marker is not None and not requirement.marker.evaluate():
        continue
    installed_version = installed(requirement.name)
    if installed_version is None or Version(installed_version) not in requirement.specifier:
        raise SystemExit(1)

try:
    import cv2
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from mediapipe.tasks.python.vision import HandLandmarker
except Exception:
    raise SystemExit(1)

if not hasattr(cv2, "aruco") or QWebEngineView is None or HandLandmarker is None:
    raise SystemExit(1)
"""


def _fail(message: str) -> int:
    print(f"启动失败：{message}", file=sys.stderr)
    return 1


def _supported_python() -> bool:
    version = sys.version_info[:2]
    return (
        SUPPORTED_PYTHON_MIN <= version < SUPPORTED_PYTHON_MAX
        and struct.calcsize("P") * 8 == 64
        and platform.python_implementation() == "CPython"
        and sys.platform in {"win32", "linux"}
        and platform.machine().lower() in {"amd64", "x86_64"}
    )


def _inside_repo_venv() -> bool:
    return Path(sys.prefix).resolve() == VENV_DIR.resolve()


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=str(ROOT), check=False)


@contextmanager
def _bootstrap_lock():
    BOOTSTRAP_LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock_file = BOOTSTRAP_LOCK.open("a+b")
    locked = False
    waiting = False
    try:
        lock_file.seek(0, os.SEEK_END)
        if lock_file.tell() == 0:
            lock_file.write(b"\0")
            lock_file.flush()
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt
        else:
            import fcntl

        while True:
            try:
                if os.name == "nt":
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if not waiting:
                    print("另一个启动器正在准备运行环境，等待其完成...")
                    waiting = True
                time.sleep(0.2)
        yield
    finally:
        try:
            if locked:
                lock_file.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        finally:
            lock_file.close()


def _dependency_status() -> int:
    result = _run([str(VENV_PYTHON), "-c", _DEPENDENCY_CHECK, str(REQUIREMENTS)])
    if result.returncode != 0:
        return result.returncode
    pip_check = _run([str(VENV_PYTHON), "-m", "pip", "check"])
    return pip_check.returncode


def _venv_is_usable() -> bool:
    if not VENV_PYTHON.is_file():
        return False
    try:
        result = _run(
            [str(VENV_PYTHON), "-c", _VENV_RUNTIME_CHECK, str(VENV_DIR)]
        )
    except OSError:
        return False
    return result.returncode == 0


def _ensure_dependencies(*, force_reinstall: bool = False) -> int:
    dependency_status = _dependency_status()
    if dependency_status == 0 and not force_reinstall:
        return 0

    if dependency_status == 2:
        print("正在清理冲突的 OpenCV 依赖...")
        result = _run(
            [
                str(VENV_PYTHON),
                "-m",
                "pip",
                "uninstall",
                "-y",
                "opencv-python",
                "opencv-python-headless",
                "opencv-contrib-python",
                "opencv-contrib-python-headless",
            ]
        )
        if result.returncode != 0:
            return _fail("无法清理 .venv 中冲突的 OpenCV 依赖。")

    print("首次启动：正在安装依赖，请保持网络连接...")
    command = [
        str(VENV_PYTHON),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
    ]
    if force_reinstall:
        command.append("--force-reinstall")
    command.extend(["-r", str(REQUIREMENTS)])
    result = _run(command)
    if result.returncode != 0:
        return _fail("依赖安装失败，请检查网络连接后重试。")
    if _dependency_status() != 0:
        return _fail("依赖安装不完整，请删除 .venv 后重试。")
    return 0


def _venv_dir_is_link() -> bool:
    if not VENV_DIR.exists():
        return False
    try:
        metadata = VENV_DIR.lstat()
    except OSError:
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    file_attributes = getattr(metadata, "st_file_attributes", 0)
    return VENV_DIR.is_symlink() or bool(reparse_flag and file_attributes & reparse_flag)


def _bootstrap() -> int:
    try:
        with _bootstrap_lock():
            venv_exists = VENV_DIR.exists()
            repaired = False
            if venv_exists and _venv_dir_is_link():
                return _fail(".venv 是符号链接或重解析目录，拒绝自动修改。")
            if not _venv_is_usable():
                message = "正在修复本地运行环境..." if venv_exists else "首次启动：正在创建本地运行环境..."
                print(message)
                command = [sys.executable, "-m", "venv"]
                command.append(str(VENV_DIR))
                result = _run(command)
                if result.returncode != 0 or not _venv_is_usable():
                    return _fail("无法创建 .venv，请检查 Python venv 组件。")
                repaired = venv_exists

            result_code = _ensure_dependencies(force_reinstall=repaired)
            if result_code != 0:
                return result_code

        if _inside_repo_venv():
            return _run_ui()

        print("正在启动 Xbotics O20 控制台...")
        return _run([str(VENV_PYTHON), str(Path(__file__).resolve())]).returncode
    except OSError as exc:
        return _fail(f"无法执行 Python：{exc}")


def _run_ui() -> int:
    src = ROOT / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))

    try:
        from xbotics_o20.desktop_console import main as desktop_main
    except ImportError as exc:
        return _fail(f"桌面依赖不可用：{exc}")
    return desktop_main()


def main() -> int:
    if not _supported_python():
        return _fail("需要 Windows 或 Linux x86_64 上的 64 位 CPython 3.10 至 3.13。")
    return _bootstrap()


if __name__ == "__main__":
    raise SystemExit(main())
