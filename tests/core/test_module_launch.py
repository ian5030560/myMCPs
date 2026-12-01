"""The servers started the way an MCP Bundle starts them: ``python -m mymcps.<name>.server`` in a
real subprocess over stdio, with an environment the test controls completely (docs: MCP Bundle
spec, seam 1). Nothing here reads the developer's own ``~/.mymcps`` folder."""

import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

NAMES = ["image", "video", "audio"]


def launch(name: str, home: Path, **env: str) -> Client:
    """A client for ``python -m mymcps.<name>.server``. ``home`` stands in for the user's home
    folder, so the default config files are the test's own (none unless it writes them)."""
    full_env = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "USERPROFILE": str(home),    # Windows home
        "HOME": str(home),           # everywhere else
        **env,
    }
    return Client(StdioServerParameters(
        command=sys.executable, args=["-m", f"mymcps.{name}.server"], env=full_env))


def write_config(home: Path, text: str) -> None:
    folder = home / ".mymcps"
    folder.mkdir(exist_ok=True)
    (folder / "config.toml").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
async def test_each_server_starts_with_python_dash_m_and_answers_list_models(name, tmp_path):
    async with launch(name, tmp_path) as client:
        tools = await client.list_tools()
        assert "list_models" in [t.name for t in tools.tools]
        result = await client.call_tool("list_models", {})
        assert not result.is_error


async def tool_names(client: Client) -> list[str]:
    return [t.name for t in (await client.list_tools()).tools]


async def test_a_key_variable_with_a_value_adds_stability_edit(tmp_path):
    async with launch("image", tmp_path, STABILITY_API_KEY="sk-test") as client:
        assert "stability_edit" in await tool_names(client)


async def test_an_empty_key_variable_means_no_key_so_stability_edit_is_absent(tmp_path):
    # A bundle passes a blank form field as an empty string.
    async with launch("image", tmp_path, STABILITY_API_KEY="") as client:
        assert "stability_edit" not in await tool_names(client)


async def test_an_empty_config_path_variable_falls_back_to_the_default_config_file(tmp_path):
    write_config(tmp_path, '[image]\ngen_model = "openai/gpt-image-2"\n')
    async with launch("image", tmp_path, MYMCPS_CONFIG="") as client:
        result = await client.call_tool("list_models", {})
    assert not result.is_error
    (generate,) = [p for p in result.structured_content["purposes"] if p["purpose"] == "gen"]
    assert generate["model"] == "openai/gpt-image-2"


async def test_a_config_path_variable_with_a_value_names_the_config_file(tmp_path):
    named = tmp_path / "named.toml"
    named.write_text('[image]\ngen_model = "gemini/gemini-3.1-flash-image"\n', encoding="utf-8")
    write_config(tmp_path, '[image]\ngen_model = "openai/gpt-image-2"\n')
    async with launch("image", tmp_path, MYMCPS_CONFIG=str(named)) as client:
        result = await client.call_tool("list_models", {})
    (generate,) = [p for p in result.structured_content["purposes"] if p["purpose"] == "gen"]
    assert generate["model"] == "gemini/gemini-3.1-flash-image"


async def test_a_missing_model_setting_is_an_error_that_names_the_field(tmp_path):
    async with launch("image", tmp_path) as client:
        result = await client.call_tool("generate_image", {"prompt": "a cat"})
    assert result.is_error
    assert "gen_model" in result.content[0].text and "[image]" in result.content[0].text


@pytest.mark.parametrize("name", NAMES)
def test_stdout_carries_only_protocol_messages_and_logs_go_to_stderr(name, tmp_path):
    import json
    import subprocess

    env = {"SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "USERPROFILE": str(tmp_path),
           "HOME": str(tmp_path)}
    initialize = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"}}}
    run = subprocess.run([sys.executable, "-m", f"mymcps.{name}.server"], env=env,
                         input=json.dumps(initialize) + "\n", capture_output=True, text=True,
                         timeout=60)       # stdin closes after the request, so the server exits
    lines = [line for line in run.stdout.splitlines() if line.strip()]
    assert lines, run.stderr
    for line in lines:
        assert json.loads(line)["jsonrpc"] == "2.0", line
    assert f"mymcps-{name}" in run.stderr      # the startup log is on stderr
