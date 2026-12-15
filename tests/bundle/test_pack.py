"""Locking and packing: `python bundle/build.py <server> --pack`.

The seam is `build.pack`. uv and the mcpb tool are replaced by a recording runner, so these tests
need neither the network, uv nor node; what they check is what is run, in what order, and what
the build refuses to ship."""

from __future__ import annotations

import pytest

from .test_build import build, package_version


def lock_text(litellm: str) -> str:
    def package(name: str, version: str) -> str:
        return (f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
                f'wheels = [\n    {{ url = "https://files.example/{name}-1-py3-none-any.whl" }},\n'
                "]\n\n")

    root = ('[[package]]\nname = "mymcps"\nversion = "0.1.0"\n'
            'dependencies = [\n    { name = "anyio" },\n    { name = "litellm" },\n]\n\n')
    return "version = 1\n\n" + root + package("anyio", "4.15.1") + package("litellm", litellm)


class Runner:
    """Stands in for uv and mcpb: records each command, writes the lock, writes the bundle."""

    def __init__(self, litellm: str = "1.104.0", fail_on: str | None = None):
        self.calls: list[tuple[list[str], object]] = []
        self.litellm = litellm
        self.fail_on = fail_on

    def __call__(self, command, cwd):
        self.calls.append((list(command), cwd))
        if self.fail_on and self.fail_on in command:
            raise build.BuildError(f"{self.fail_on} failed: boom")
        if command[0] == "uv" and "lock" in command:
            (cwd / "uv.lock").write_text(lock_text(self.litellm), encoding="utf-8")
        if "pack" in command:
            from pathlib import Path
            Path(command[-1]).write_bytes(b"PK fake bundle")


def have_everything(name: str) -> str | None:
    return f"/usr/bin/{name}"


def pack(server, tmp_path, runner, which=have_everything):
    return build.pack(server, tmp_path / "stage", tmp_path / "dist", run=runner, which=which)


def test_produces_the_bundle_named_after_server_and_version(server, tmp_path):
    result = pack(server, tmp_path, Runner())
    assert result == tmp_path / "dist" / f"mymcps-{server}-{package_version()}.mcpb"
    assert result.read_bytes()


def test_the_lock_is_made_and_shipped_inside_the_bundle_folder(server, tmp_path):
    runner = Runner()
    pack(server, tmp_path, runner)
    assert (tmp_path / "stage" / "uv.lock").is_file()
    lock = next(c for c, _ in runner.calls if c[0] == "uv")
    assert lock[:2] == ["uv", "lock"]


def test_validates_then_packs_in_that_order_with_the_pinned_tool(server, tmp_path):
    runner = Runner()
    pack(server, tmp_path, runner)
    tools = [c for c, _ in runner.calls if c[0] != "uv"]
    assert [("validate" in c, "pack" in c) for c in tools] == [(True, False), (False, True)]
    assert all(f"@anthropic-ai/mcpb@{build.MCPB_VERSION}" in c for c in tools)
    assert build.MCPB_VERSION == "2.1.2"


def test_a_lock_that_resolves_another_litellm_fails_and_names_both_versions(server, tmp_path):
    runner = Runner(litellm="9.9.9")
    with pytest.raises(build.BuildError) as err:
        pack(server, tmp_path, runner)
    assert "1.104.0" in str(err.value) and "9.9.9" in str(err.value)
    assert not any("pack" in c for c, _ in runner.calls)          # nothing was packed
    assert not (tmp_path / "dist").exists() or not list((tmp_path / "dist").iterdir())


@pytest.mark.parametrize("missing, words", [("uv", "uv"), ("npx", "Node")])
def test_a_missing_tool_is_reported_before_anything_is_built(server, tmp_path, missing, words):
    runner = Runner()
    with pytest.raises(build.BuildError, match=words) as err:
        pack(server, tmp_path, runner, which=lambda n: None if n == missing else f"/bin/{n}")
    assert "install" in str(err.value).lower()
    assert runner.calls == []
    assert not (tmp_path / "stage").exists()


def test_a_failing_validation_stops_the_build_without_a_bundle(server, tmp_path):
    runner = Runner(fail_on="validate")
    with pytest.raises(build.BuildError, match="validate"):
        pack(server, tmp_path, runner)
    assert not list((tmp_path / "dist").glob("*.mcpb"))


def test_the_real_runner_survives_output_the_console_codepage_cannot_decode(tmp_path):
    import sys
    code = "import sys; sys.stdout.buffer.write('📦 packed'.encode('utf-8'))"
    build._run([sys.executable, "-c", code], tmp_path)          # must not raise


def test_the_real_runner_shows_the_tools_words_when_it_fails(tmp_path):
    import sys
    code = "import sys; sys.stderr.buffer.write('📦 no good'.encode('utf-8')); sys.exit(3)"
    with pytest.raises(build.BuildError, match="exit 3") as err:
        build._run([sys.executable, "-c", code], tmp_path)
    assert "no good" in str(err.value)


def test_a_package_that_would_be_built_from_source_stops_the_build(server, tmp_path, monkeypatch):
    monkeypatch.setattr(build, "check_wheels", lambda lock, server: [
        "oldlib 2.5 has no prebuilt wheel for macOS arm64"])
    runner = Runner()
    with pytest.raises(build.BuildError, match="oldlib 2.5") as err:
        pack(server, tmp_path, runner)
    assert "macOS arm64" in str(err.value)
    assert not any("pack" in c for c, _ in runner.calls)
