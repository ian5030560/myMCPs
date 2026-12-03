"""AppContext: builds and holds the services a server needs (dependency injection point)."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

from .config import Settings, SettingsLoader
from .ffmpeg import FFmpeg
from .inputs import InputResolver
from .jobs import DEFAULT_WINDOW, JobManager
from .llm import LLMClient
from .models import ModelRegistry
from .outputs import OutputManager
from .spec import ServerSpec


class AppContext:
    def __init__(self, server: ServerSpec, settings: Settings, llm: LLMClient,
                 models: ModelRegistry, inputs: InputResolver, outputs: OutputManager,
                 ffmpeg: FFmpeg | None = None):
        self.server = server
        self.settings = settings
        self.llm = llm
        self.models = models
        self.inputs = inputs
        self.outputs = outputs
        if ffmpeg is not None:
            self.__dict__["ffmpeg"] = ffmpeg  # pre-seed the cached_property (tests)

    @classmethod
    def create(cls, server: ServerSpec, config_path: str | Path | None = None,
               project_path: str | Path | None = None) -> AppContext:
        settings = SettingsLoader(server, config_path, project_path=project_path).load()
        llm = LLMClient()
        inputs = InputResolver(settings)
        return cls(
            server=server,
            settings=settings,
            llm=llm,
            models=ModelRegistry(settings, llm, server),
            inputs=inputs,
            outputs=OutputManager(settings, server.name),
        )

    @cached_property
    def jobs(self) -> JobManager:
        """Created on first use; only servers with long model calls start jobs."""
        minutes = self.settings.section(self.server.name).option("duplicate_window_minutes")
        window = minutes * 60 if minutes else DEFAULT_WINDOW
        return JobManager(self.outputs.base_directory, window=window)

    @cached_property
    def ffmpeg(self) -> FFmpeg:
        """Created on first use so the image server does not need imageio-ffmpeg."""
        return FFmpeg.bundled(extra=self.server.name)
