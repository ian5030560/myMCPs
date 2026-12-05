"""Build the MCP Bundle (.mcpb) of one server.

    python bundle/build.py image                  stage the files in build/bundle-image
    python bundle/build.py image --pack           ... then lock, validate and pack them into
                                                  dist/mymcps-image-<version>.mcpb

The staged folder holds the source tree, the project file with every dependency pinned exactly as
in requirements.txt (ADR 0003), a LICENSE, a README and the manifest. Nothing is read from outside
the repository, so the same commit always gives the same folder. Packing needs two tools on the
PATH: uv (makes the lock) and Node's npx (runs the pinned mcpb packer).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - the project's baseline is Python 3.10
    import tomli as tomllib

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(__file__).resolve().parent

# Copied from the repository root, by name: anything not listed (config.toml, .env, caches,
# virtual environments, tests, earlier builds) cannot get in by accident.
ROOT_FILES = ("LICENSE", "README.md")
SKIPPED_IN_SOURCE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info")

# The packer is pinned like every dependency: the version the prototype used.
MCPB_VERSION = "2.1.2"
MCPB = ["npx", "--yes", f"@anthropic-ai/mcpb@{MCPB_VERSION}"]
TOOLS = {
    "uv": "uv (https://docs.astral.sh/uv/getting-started/installation/)",
    "npx": "Node.js, which provides npx (https://nodejs.org/)",
}

_PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<rest>\S.*)$")


class BuildError(Exception):
    pass


def servers() -> list[str]:
    return sorted(p.parent.name for p in BUNDLE_DIR.glob("*/manifest.json"))


def read_project_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise BuildError("pyproject.toml has no version")
    return match.group(1)


def read_pins() -> list[str]:
    """Every `name==version` line of requirements.txt, with its environment marker."""
    pins = []
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        match = _PIN.match(line.strip())
        if match:
            pins.append(f"{match['name']}=={match['rest'].strip()}")
    if not any(p.startswith("litellm==") for p in pins):
        raise BuildError("requirements.txt does not pin litellm")
    return sorted(pins, key=str.lower)


def pinned_project() -> str:
    """pyproject.toml plus the pins as uv constraints, so a lock made from it resolves to the same
    versions as `pip install -c requirements.txt`."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    if "[tool.uv]" in text:
        raise BuildError("pyproject.toml already has a [tool.uv] section; merge it by hand")
    note = "# Added when the bundle is staged: the exact pins of requirements.txt (ADR 0003)."
    lines = ["", note,
             "[tool.uv]", "constraint-dependencies = ["]
    lines += [f"    {json.dumps(pin)}," for pin in read_pins()]
    lines.append("]")
    return text.rstrip("\n") + "\n" + "\n".join(lines) + "\n"


def stage(server: str, destination: Path) -> Path:
    """Build the folder for `server` at `destination` (replaced if it exists)."""
    template = BUNDLE_DIR / server / "manifest.json"
    if not template.is_file():
        known = ", ".join(servers()) or "none"
        raise BuildError(f"no bundle is defined for '{server}' (available: {known})")
    destination = Path(destination).resolve()
    if destination == ROOT or destination in ROOT.parents or ROOT / "src" in (
            destination, *destination.parents):
        raise BuildError(f"refusing to replace {destination}: it is or holds the repository")
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)

    shutil.copytree(ROOT / "src", destination / "src", ignore=SKIPPED_IN_SOURCE)
    for name in ROOT_FILES:
        shutil.copyfile(ROOT / name, destination / name)
    (destination / "pyproject.toml").write_text(pinned_project(), encoding="utf-8", newline="\n")

    manifest = json.loads(template.read_text(encoding="utf-8"))
    manifest["version"] = read_project_version()
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return destination


def _run(command: Sequence[str], cwd: Path) -> None:
    """Run one build tool, quietly; its output is shown only when it fails."""
    executable = shutil.which(command[0])      # on Windows npx is npx.cmd: find it explicitly
    result = subprocess.run([executable or command[0], *command[1:]], cwd=cwd,
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        tail = (result.stderr or result.stdout).strip()[-1500:]
        shown = " ".join(command[:4])
        raise BuildError(f"`{shown}` failed (exit {result.returncode}):\n{tail}")


def locked_version(lock: Path, package: str) -> str | None:
    packages = tomllib.loads(lock.read_text(encoding="utf-8")).get("package", [])
    return next((p["version"] for p in packages if p["name"] == package), None)


def pack(server: str, staging: Path, dist: Path, *,
         run: Callable[[Sequence[str], Path], None] = _run,
         which: Callable[[str], str | None] = shutil.which) -> Path:
    """Stage, lock, validate and pack `server`; returns the .mcpb file in `dist`."""
    for tool, how in TOOLS.items():
        if which(tool) is None:
            raise BuildError(f"{tool} is not installed or not on the PATH: install {how}")
    staging = stage(server, staging)
    run(["uv", "lock"], staging)
    # The one version that must never drift (ADR 0003): it has to be what requirements.txt pins.
    wanted = next(p.split("==")[1] for p in read_pins() if p.startswith("litellm=="))
    got = locked_version(staging / "uv.lock", "litellm")
    if got != wanted:
        raise BuildError(f"the lock resolves litellm {got}, but requirements.txt pins {wanted}")
    run([*MCPB, "validate", "manifest.json"], staging)
    dist = Path(dist)
    dist.mkdir(parents=True, exist_ok=True)
    bundle = dist / f"mymcps-{server}-{read_project_version()}.mcpb"
    bundle.unlink(missing_ok=True)
    run([*MCPB, "pack", ".", str(bundle.resolve())], staging)
    return bundle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage the files of one server's .mcpb bundle.")
    parser.add_argument("server", help="server name, e.g. image")
    parser.add_argument("--out", type=Path,
                        help="folder to build in (default build/bundle-<server>)")
    parser.add_argument("--pack", action="store_true",
                        help="also lock, validate and pack into dist/ (needs uv and Node)")
    args = parser.parse_args(argv)
    staging = args.out or ROOT / "build" / f"bundle-{args.server}"
    try:
        if args.pack:
            bundle = pack(args.server, staging, ROOT / "dist")
            print(f"Packed {bundle}")
        else:
            folder = stage(args.server, staging)
            print(f"Staged {args.server} bundle {read_project_version()} in {folder}")
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
