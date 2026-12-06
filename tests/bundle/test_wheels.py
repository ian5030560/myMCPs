"""The prebuilt-wheel check: every package the lock installs on a supported platform must come
as a wheel there, because building from source on a user's machine is slow or fails.

The seam is `build.check_wheels(lock, server)`, which reads a lock file and returns what is
missing. Locks here are small, hand-written ones; no network or uv."""

from __future__ import annotations

from .test_build import build

ANY = "py3-none-any"


def wheel(name: str, tag: str, version: str = "1.0") -> str:
    stem = name.replace("-", "_")        # wheel file names use underscores
    return (f'    {{ url = "https://files.example/{stem}-{version}-{tag}.whl", '
            'hash = "sha256:00" },\n')


def package(name, wheels=(), version="1.0", dependencies=(), sdist=False, optional=None) -> str:
    text = f'[[package]]\nname = "{name}"\nversion = "{version}"\n'
    if sdist:
        text += f'sdist = {{ url = "https://files.example/{name}-{version}.tar.gz" }}\n'
    if dependencies:
        text += "dependencies = [\n" + "".join(f"    {d},\n" for d in dependencies) + "]\n"
    if wheels:
        text += "wheels = [\n" + "".join(wheel(name, t, version) for t in wheels) + "]\n"
    if optional:
        text += "\n[package.optional-dependencies]\n"
        for extra, deps in optional.items():
            text += f"{extra} = [\n" + "".join(f"    {d},\n" for d in deps) + "]\n"
    return text + "\n"


def make_lock(tmp_path, *packages: str, root_dependencies=(), root_optional=None):
    root = package("mymcps", dependencies=root_dependencies, optional=root_optional)
    path = tmp_path / "uv.lock"
    path.write_text("version = 1\n\n" + root + "".join(packages), encoding="utf-8")
    return path


def dep(name: str, marker: str | None = None) -> str:
    return f'{{ name = "{name}"' + (f', marker = "{marker}"' if marker else "") + " }"


def test_pure_python_wheels_pass_everywhere(tmp_path):
    lock = make_lock(tmp_path, package("anyio", [ANY]), root_dependencies=[dep("anyio")])
    assert build.check_wheels(lock, "image") == []


def test_platform_wheels_for_each_target_pass(tmp_path):
    tags = ["cp310-cp310-win_amd64", "cp310-cp310-macosx_11_0_arm64",
            "cp310-cp310-macosx_10_9_x86_64"]
    lock = make_lock(tmp_path, package("pydantic-core", tags),
                     root_dependencies=[dep("pydantic-core")])
    assert build.check_wheels(lock, "image") == []


def test_abi3_and_universal2_wheels_count(tmp_path):
    tags = ["cp39-abi3-win_amd64", "cp39-abi3-macosx_11_0_universal2"]
    lock = make_lock(tmp_path, package("cryptography", tags),
                     root_dependencies=[dep("cryptography")])
    assert build.check_wheels(lock, "image") == []


def test_a_source_only_package_is_reported_for_every_platform(tmp_path):
    lock = make_lock(tmp_path, package("oldlib", sdist=True, version="2.5"),
                     root_dependencies=[dep("oldlib")])
    problems = build.check_wheels(lock, "image")
    assert len(problems) == 3
    assert all("oldlib" in p and "2.5" in p for p in problems)
    assert {"Windows x64", "macOS arm64", "macOS x64"} == {
        name for p in problems for name in build.PLATFORMS if name in p}


def test_a_missing_platform_is_named(tmp_path):
    lock = make_lock(tmp_path, package("fastlib", ["cp310-cp310-win_amd64"], sdist=True),
                     root_dependencies=[dep("fastlib")])
    problems = build.check_wheels(lock, "image")
    assert len(problems) == 2
    assert not any("Windows" in p for p in problems)
    assert all("macOS" in p and "fastlib" in p for p in problems)


def test_wheels_for_another_python_do_not_count(tmp_path):
    lock = make_lock(tmp_path, package("lib", ["cp312-cp312-win_amd64",
                                                "cp312-cp312-macosx_11_0_arm64",
                                                "cp312-cp312-macosx_10_9_x86_64"]),
                     root_dependencies=[dep("lib")])
    assert len(build.check_wheels(lock, "image")) == 3


def test_a_package_another_platform_installs_is_not_required_here(tmp_path):
    lock = make_lock(
        tmp_path,
        package("pywin32", ["cp310-cp310-win_amd64"]),
        package("colorama", [ANY]),
        root_dependencies=[dep("pywin32", "sys_platform == 'win32'"),
                           dep("colorama", "sys_platform == 'win32'")])
    assert build.check_wheels(lock, "image") == []


def test_it_follows_dependencies_of_dependencies(tmp_path):
    lock = make_lock(tmp_path,
                     package("top", [ANY], dependencies=[dep("deep")]),
                     package("deep", sdist=True),
                     root_dependencies=[dep("top")])
    assert any("deep" in p for p in build.check_wheels(lock, "image"))


def test_the_servers_own_extra_is_checked_and_other_extras_are_not(tmp_path):
    lock = make_lock(tmp_path,
                     package("imageio-ffmpeg", sdist=True),
                     package("needed", sdist=True),
                     package("dev-tool", sdist=True),
                     root_optional={"image": [dep("needed")], "dev": [dep("dev-tool")]})
    names = " ".join(build.check_wheels(lock, "image"))
    assert "needed" in names
    assert "dev-tool" not in names and "imageio-ffmpeg" not in names


def test_a_lock_without_the_project_is_refused(tmp_path):
    path = tmp_path / "uv.lock"
    path.write_text("version = 1\n\n" + package("anyio", [ANY]), encoding="utf-8")
    import pytest
    with pytest.raises(build.BuildError, match="mymcps"):
        build.check_wheels(path, "image")
