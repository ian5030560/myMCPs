"""A server may declare section fields of its own beside its ``<purpose>_model`` fields."""

import pytest

from mymcps.core.config import SettingsLoader
from mymcps.core.errors import ConfigError
from mymcps.core.spec import Purpose, SectionField, ServerSpec

DEMO = ServerSpec(
    "demo", purposes=(Purpose("main", "a demo job"),),
    fields=(SectionField("limit", positive=True),))


def load(tmp_path, text, server=DEMO):
    path = tmp_path / "config.toml"
    path.write_text(text)
    return SettingsLoader(server, path, known_servers={"demo"}, environ={}).load()


def test_a_declared_field_is_read_from_the_server_section(tmp_path):
    settings = load(tmp_path, "[demo]\nlimit = 7\n")
    assert settings.section("demo").option("limit", 32) == 7


def test_an_unset_field_falls_back_to_the_given_default(tmp_path):
    settings = load(tmp_path, "[demo]\nmain_model = 'a/b'\n")
    assert settings.section("demo").option("limit", 32) == 32
    assert settings.section("nothing").option("limit", 32) == 32


@pytest.mark.parametrize("value", ["0", "-3", "'many'", "1.5", "true"])
def test_a_bad_value_is_reported_with_its_file_section_and_field(tmp_path, value):
    with pytest.raises(ConfigError) as err:
        load(tmp_path, f"[demo]\nlimit = {value}\n")
    problem = err.value.problems[0]
    assert "config.toml" in problem and "[demo]" in problem and "limit" in problem
    if value != "0":            # "greater than 0" names the number 0 by itself
        # the value itself is never repeated (the tmp path may contain it, so leave it out)
        assert value.strip("'") not in problem.replace(str(tmp_path), "")


def test_a_field_another_server_declares_is_unknown_here(tmp_path):
    other = ServerSpec("demo", purposes=(Purpose("main", "a demo job"),))
    with pytest.raises(ConfigError, match="limit"):
        load(tmp_path, "[demo]\nlimit = 7\n", server=other)


def test_the_valid_fields_hint_lists_the_declared_field(tmp_path):
    with pytest.raises(ConfigError, match="limit"):
        load(tmp_path, "[demo]\nlimt = 7\n")
