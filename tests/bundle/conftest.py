"""Every server that has a bundle gets the same checks: the tests take `server` and run once per
folder under `bundle/`, so adding a bundle needs no new test."""

from __future__ import annotations

import pytest

from .test_build import build


@pytest.fixture(params=build.servers())
def server(request) -> str:
    return request.param
