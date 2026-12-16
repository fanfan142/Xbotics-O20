from __future__ import annotations

import re
from pathlib import Path

from xbotics_o20 import __version__
from xbotics_o20.actions import validate_action_library


PROJECT_ROOT = Path(__file__).resolve().parents[1]
README = PROJECT_ROOT / "README.md"


def _pyproject_version() -> str:
    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover - Python 3.10 没有 tomllib
        text = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
        assert match is not None, "pyproject.toml 缺少 version"
        return match.group(1)
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


def test_package_version_matches_pyproject_and_readme_changelog() -> None:
    readme = README.read_text(encoding="utf-8")
    changelog_versions = re.findall(r"^### v(\d+\.\d+\.\d+)", readme, flags=re.MULTILINE)

    assert _pyproject_version() == __version__
    assert changelog_versions, "README.md 应包含更新日志"
    assert changelog_versions[0] == __version__


def test_readme_local_images_exist() -> None:
    readme = README.read_text(encoding="utf-8")
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)

    assert images, "README.md 应包含界面预览图"
    for image in images:
        assert not image.startswith(("http://", "https://")), f"预览图应使用仓库内资源：{image}"
        assert (PROJECT_ROOT / image).is_file(), f"README.md 引用的图片不存在：{image}"


def test_readme_action_example_is_a_valid_library(tmp_path: Path) -> None:
    readme = README.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", readme, flags=re.DOTALL)

    assert len(blocks) == 1, "README.md 应包含一个动作库 JSON 示例"
    example = tmp_path / "actions.json"
    example.write_text(blocks[0], encoding="utf-8")

    assert validate_action_library(example, required_names=("example_wave",)) == []


def test_pyproject_data_files_cover_all_shipped_resources() -> None:
    pyproject = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    declared = set(re.findall(r'"((?:assets|resources|runtime)/[^"]+)"', pyproject))
    shipped = {
        path.relative_to(PROJECT_ROOT).as_posix()
        for folder in ("assets", "resources")
        for path in (PROJECT_ROOT / folder).rglob("*")
        if path.is_file()
    } | {"runtime/config.json", "runtime/action_library/actions.json"}

    assert declared == shipped
