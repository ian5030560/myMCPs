"""The staged bundle folder: what `python bundle/build.py <server>` leaves for `mcpb pack`.

The seam is the folder's content, not how the build gets there. Nothing here needs the network,
uv or node."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[2]


def _load_build():
    spec = importlib.util.spec_from_file_location("bundle_build", ROOT / "bundle" / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = _load_build()


@pytest.fixture()
def staged(server, tmp_path) -> Path:
    return build.stage(server, tmp_path / "stage")


def package_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"]["version"]


def test_manifest_version_is_the_package_version(staged, server):
    manifest = json.loads((staged / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["version"] == package_version()
    assert manifest["name"] == f"mymcps-{server}"


def test_contains_source_and_project_files(staged, server):
    assert (staged / "src" / "mymcps" / server / "server.py").is_file()
    assert (staged / "pyproject.toml").is_file()
    assert (staged / "LICENSE").is_file()
    assert (staged / "README.md").is_file()


def pins(requirements: str) -> dict[str, str]:
    found = {}
    for line in requirements.splitlines():
        match = re.match(r"^([A-Za-z0-9._-]+)==([^\s;]+)", line)
        if match:
            found[match.group(1).lower()] = match.group(2)
    return found


def test_every_constraint_comes_from_requirements(staged):
    project = tomllib.loads((staged / "pyproject.toml").read_text(encoding="utf-8"))
    constraints = project["tool"]["uv"]["constraint-dependencies"]
    expected = pins((ROOT / "requirements.txt").read_text(encoding="utf-8"))
    expected.update(build.BUNDLE_PIN_OVERRIDES)     # the only deliberate differences
    got = {c.split("==")[0].lower(): c.split("==")[1].split(";")[0].strip() for c in constraints}
    assert got == expected
    assert got["litellm"] == "1.104.0"


def test_environment_markers_are_kept(staged):
    project = tomllib.loads((staged / "pyproject.toml").read_text(encoding="utf-8"))
    constraints = project["tool"]["uv"]["constraint-dependencies"]
    assert any(c.startswith("tomli==") and "python_version" in c for c in constraints)


FORBIDDEN_NAMES = {".env", "config.toml", ".venv", "__pycache__", "tests", ".git", "dist",
                   ".pytest_cache", ".ruff_cache", ".uv-cache", "uv.lock"}


def test_nothing_private_or_local_is_included(staged):
    names = {p.name for p in staged.rglob("*")}
    assert not names & FORBIDDEN_NAMES
    assert not [p for p in staged.rglob("*") if p.suffix == ".pyc" or p.suffix == ".env"]
    assert not [p for p in staged.rglob("*.egg-info")]


def snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*"))
            if p.is_file()}


def test_two_runs_give_the_same_folder(server, tmp_path):
    first = build.stage(server, tmp_path / "a")
    second = build.stage(server, tmp_path / "b")
    assert snapshot(first) == snapshot(second)


def test_stage_replaces_an_existing_folder(server, tmp_path):
    folder = tmp_path / "stage"
    folder.mkdir()
    (folder / "stale.txt").write_text("old")
    build.stage(server, folder)
    assert not (folder / "stale.txt").exists()


def test_unknown_server_is_refused(tmp_path):
    with pytest.raises(build.BuildError, match="no-such-server"):
        build.stage("no-such-server", tmp_path / "stage")


@pytest.mark.parametrize("target", [ROOT, ROOT.parent, ROOT / "src", ROOT / "src" / "mymcps"])
def test_never_replaces_the_repository_or_what_contains_it(server, target):
    with pytest.raises(build.BuildError, match="repository"):
        build.stage(server, target)


def test_the_overrides_are_few_and_each_has_a_reason():
    assert build.BUNDLE_PIN_OVERRIDES == {"cryptography": "48.0.1"}


def test_the_overrides_apply_to_the_bundle_only(staged):
    project = tomllib.loads((staged / "pyproject.toml").read_text(encoding="utf-8"))
    assert "cryptography==48.0.1" in project["tool"]["uv"]["constraint-dependencies"]
    assert "cryptography==50" not in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert pins((ROOT / "requirements.txt").read_text(encoding="utf-8"))["cryptography"] != "48.0.1"
