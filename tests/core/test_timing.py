import pytest

from mymcps.core.errors import InputError
from mymcps.core.timing import parse_seconds, parse_timestamp


@pytest.mark.parametrize("value,expected", [
    (5, 5.0), ("12.5", 12.5), ("01:30", 90.0), ("1:01:01.5", 3661.5), ("00:00:02", 2.0)])
def test_parse_timestamp(value, expected):
    assert parse_timestamp(value) == expected


@pytest.mark.parametrize("bad", ["abc", "1:2:3:4", "a:b"])
def test_parse_timestamp_invalid(bad):
    with pytest.raises(ValueError, match="Invalid timestamp"):
        parse_timestamp(bad)


def test_an_argument_that_is_not_given_stays_none():
    assert parse_seconds(None, "start") is None


def test_a_bad_argument_names_the_argument():
    with pytest.raises(InputError, match="`end`: Invalid timestamp: 'abc'"):
        parse_seconds("abc", "end")


def test_a_negative_argument_is_refused():
    with pytest.raises(InputError, match="`start` cannot be negative"):
        parse_seconds(-1, "start")
