"""Stage the files of one server's MCP Bundle (.mcpb) into a folder.

    python bundle/build.py image [--out build/bundle-image]

The folder holds the source tree, the project file with every dependency pinned exactly as in
requirements.txt (ADR 0003), a LICENSE, a README and the manifest. Packing it into a .mcpb file
is a separate step. Nothing is read from outside the repository, so the same commit always gives
the same folder.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUNDLE_DIR = Path(__file__).resolve().parent

# Copied from the repository root, by name: anything not listed (config.toml, .env, caches,
# virtual environments, tests, earlier builds) cannot get in by accident.
ROOT_FILES = ("LICENSE", "README.md")
SKIPPED_IN_SOURCE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info")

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage the files of one server's .mcpb bundle.")
    parser.add_argument("server", help="server name, e.g. image")
    parser.add_argument("--out", type=Path,
                        help="folder to build in (default build/bundle-<server>)")
    args = parser.parse_args(argv)
    try:
        folder = stage(args.server, args.out or ROOT / "build" / f"bundle-{args.server}")
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Staged {args.server} bundle {read_project_version()} in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
