"""The purpose check runs after the handshake, in the background (ADR 0008).

Reading LiteLLM's model table imports all of litellm, which took about 30 s on a first start;
the handshake must not wait for it, and the warnings must still appear.
"""

import logging
import threading

from mcp import Client

from mymcps.image.server import ImageServer

WRONG_AND_UNKNOWN = {"image": {"gen_model": "gpt-4o", "edit_model": "openai/my-local"}}


class SlowTable(dict):
    """A model table whose every read waits until the test opens it: a slow litellm import."""

    def __init__(self, table):
        super().__init__(table)
        self.open = threading.Event()
        self.reads = 0

    def get(self, key, default=None):
        self.reads += 1
        assert self.open.wait(timeout=10), "the model table was never opened"
        return super().get(key, default)


async def test_the_handshake_does_not_wait_for_the_purpose_check(make_ctx, fake_litellm, caplog):
    table = fake_litellm.model_cost = SlowTable(fake_litellm.model_cost)
    server = ImageServer(make_ctx(sections=WRONG_AND_UNKNOWN))
    try:
        with caplog.at_level(logging.WARNING, logger="mymcps.core.server"):
            async with Client(server.mcp) as client:
                assert "list_models" in {t.name for t in (await client.list_tools()).tools}
                assert "gen_model" not in caplog.text          # the check is still waiting
                table.open.set()
                server.purpose_check.join(timeout=10)
                assert not server.purpose_check.is_alive()
    finally:
        table.open.set()
    assert "gen_model" in caplog.text and "gpt-4o" in caplog.text
    assert "edit_model" not in caplog.text          # unknown models are never warned about


def test_main_does_not_read_the_model_table_before_serving(
        make_ctx, fake_litellm, tmp_path, monkeypatch, capsys):
    config = tmp_path / "c.toml"
    config.write_text("[image]\ngen_model = 'gpt-4o'\n", encoding="utf-8")
    table = fake_litellm.model_cost = SlowTable(fake_litellm.model_cost)
    table.open.set()
    started = []
    monkeypatch.setattr(ImageServer, "run", lambda self, **kw: started.append(True))
    monkeypatch.setattr("mymcps.core.context.LLMClient", lambda: make_ctx().llm)
    ImageServer.main(["--config", str(config)])
    assert started == [True]
    assert table.reads == 0
    assert capsys.readouterr().out == ""

