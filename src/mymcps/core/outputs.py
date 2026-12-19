"""Where results are written."""

from __future__ import annotations

import secrets
import tempfile
from datetime import datetime
from pathlib import Path

from .config import Settings
from .errors import AccessDeniedError, OutputError


class OutputManager:
    def __init__(self, settings: Settings, server_name: str):
        self._settings = settings
        self._server = server_name

    def base_directory(self) -> Path:
        """The configured output folder: the server's section, else the global value, else temp."""
        section = self._settings.section(self._server)
        chosen = section.output_dir or self._settings.output_dir
        path = Path(chosen) if chosen else Path(tempfile.gettempdir()) / "mymcps" / self._server
        return path.expanduser().resolve()

    def validate(self, subfolder: str | None) -> None:
        """Raise if ``subfolder`` is not allowed. Tools call this *before* paying for a model call,
        so a bad ``output_dir`` argument costs nothing. Creates nothing."""
        self._resolve(subfolder)

    def check_writable(self, subfolder: str | None = None) -> None:
        """Raise ``OutputError`` unless a file can be written to the folder now. Tools whose
        result is saved by a background job call this first, so the job cannot be paid for and
        then fail to save."""
        path = self._resolve(subfolder)
        try:
            path.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=path):
                pass
        except OSError as exc:
            raise OutputError(
                f"The output folder {path} cannot be written ({exc.strerror or exc}). Set "
                "`output_dir` in the config file to a folder you can write to.") from exc

    def directory(self, subfolder: str | None = None) -> Path:
        """The folder to write into; ``subfolder`` is a tool argument chosen by the agent."""
        path = self._resolve(subfolder)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _resolve(self, subfolder: str | None) -> Path:
        """The agent may only pick a subfolder *inside* the configured output folder, so the
        server never writes elsewhere. Moving results is left to the agent's own file tools."""
        base = self.base_directory()
        path = base
        if subfolder:
            wanted = Path(subfolder)
            if wanted.anchor:  # absolute, rooted ("/x"), or drive-relative ("C:x")
                raise AccessDeniedError(
                    "output_dir must be a relative path inside the output folder, "
                    f"got '{subfolder}'.")
            path = (base / wanted).resolve()
            if not path.is_relative_to(base):
                raise AccessDeniedError(
                    f"output_dir '{subfolder}' escapes the output folder; "
                    "use a plain subfolder name.")
        return path

    def save(self, data: bytes, ext: str, prefix: str = "out",
             subfolder: str | None = None) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"{prefix}-{stamp}-{secrets.token_hex(3)}.{ext.lstrip('.')}"
        path = self.directory(subfolder) / name
        path.write_bytes(data)
        return path
