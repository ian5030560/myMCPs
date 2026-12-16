"""What a bundle's manifest promises the client, checked for every server that has a bundle.

The seam is the staged folder's manifest. Expected values come from the repository's own
declarations (the server's name, the vendors' standard key variables), not from a second
hand-written table, so a new bundle is judged by the same rules without editing this file.

Keys are not asked for in the form: the configuration file is required anyway (models are
chosen there) and holds the keys, so the form has one field and the key variables never
reach the server."""

from __future__ import annotations

import json
import re
import sys

from mymcps.core.vendors import STANDARD_KEY_VARS

from .test_build import ROOT, build

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib

PLACEHOLDER = re.compile(r"\$\{user_config\.([a-z_]+)\}")


def manifest_of(staged) -> dict:
    return json.loads((staged / "manifest.json").read_text(encoding="utf-8"))


def staged_manifest(server, tmp_path) -> dict:
    return manifest_of(build.stage(server, tmp_path / "stage"))


def test_it_starts_the_servers_own_module_with_the_frozen_lock_and_its_own_extra(server, tmp_path):
    config = staged_manifest(server, tmp_path)["server"]["mcp_config"]
    args = config["args"]
    assert config["command"] == "uv"
    assert "--frozen" in args
    assert args[args.index("--extra") + 1] == server
    assert args[-3:] == ["python", "-m", f"mymcps.{server}.server"]


def test_the_extra_and_the_server_are_declared_by_the_project(server):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert server in project["optional-dependencies"]
    assert server in project["entry-points"]["mymcps.servers"]
    assert project["scripts"][f"mymcps-{server}"] == f"mymcps.{server}.server:main"


def test_the_python_version_is_explicit(server, tmp_path):
    args = staged_manifest(server, tmp_path)["server"]["mcp_config"]["args"]
    assert re.fullmatch(r"3\.\d+", args[args.index("--python") + 1])


def test_every_form_field_is_optional_and_empty_by_default(server, tmp_path):
    fields = staged_manifest(server, tmp_path)["user_config"]
    assert fields
    for name, field in fields.items():
        assert field["required"] is False, name
        assert field["default"] == "", name


def test_the_form_asks_for_no_key_and_passes_no_vendor_key_variable(server, tmp_path):
    manifest = staged_manifest(server, tmp_path)
    env = manifest["server"]["mcp_config"]["env"]
    assert not set(env) & set(STANDARD_KEY_VARS.values())
    assert not [n for n, f in manifest["user_config"].items() if f.get("sensitive")]


def test_only_declared_variables_are_passed_and_each_form_field_is_used(server, tmp_path):
    manifest = staged_manifest(server, tmp_path)
    env = manifest["server"]["mcp_config"]["env"]
    assert set(env) <= {"MYMCPS_CONFIG", "UV_CACHE_DIR"}
    used = {f for value in env.values() for f in PLACEHOLDER.findall(value)}
    assert used == set(manifest["user_config"])


def test_the_configuration_file_is_a_file_picker_passed_as_the_one_config_variable(
        server, tmp_path):
    manifest = staged_manifest(server, tmp_path)
    (field,) = PLACEHOLDER.findall(manifest["server"]["mcp_config"]["env"]["MYMCPS_CONFIG"])
    assert manifest["user_config"][field]["type"] == "file"
