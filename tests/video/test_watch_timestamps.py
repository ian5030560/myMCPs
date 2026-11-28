import pytest
from mcp import Client

from conftest import completion_response

pytestmark = pytest.mark.ffmpeg


async def watch(server, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool("watch_video", args)


def text_of(result):
    return result.content[0].text


def question(fake_litellm):
    return fake_litellm.calls[0][1]["messages"][0]["content"][0]["text"]


async def test_timestamps_ask_the_model_to_cite_moments(server, clip, fake_litellm):
    fake_litellm.response = completion_response("It starts at [00:01].")
    await watch(server, source=str(clip), prompt="When does it start?", timestamps=True)
    asked = question(fake_litellm)
    assert asked.startswith("When does it start?") and "[hh:mm:ss]" in asked


async def test_without_timestamps_the_question_is_just_the_prompt(server, clip, fake_litellm):
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(clip), prompt="What?")
    assert question(fake_litellm) == "What?"


async def test_cited_times_are_written_as_hh_mm_ss(server, clip, fake_litellm):
    fake_litellm.response = completion_response("Starts at [00:01] and ends at [1:02:03].")
    result = await watch(server, source=str(clip), prompt="?", timestamps=True)
    assert text_of(result) == "Starts at [00:00:01] and ends at [01:02:03]."


async def test_times_are_moved_back_onto_the_whole_video_by_start(server, clip, fake_litellm):
    fake_litellm.response = completion_response("A at [00:01], B at [00:00:02].")
    result = await watch(server, source=str(clip), prompt="?", start=3, timestamps=True)
    assert text_of(result) == "A at [00:00:04], B at [00:00:05]."


async def test_a_cited_range_is_moved_at_both_ends(server, clip, fake_litellm):
    fake_litellm.response = completion_response("From [00:01-00:03] and [00:02 to 00:04].")
    result = await watch(server, source=str(clip), prompt="?", start=4, timestamps=True)
    assert text_of(result) == "From [00:00:05-00:00:07] and [00:00:06 to 00:00:08]."


async def test_the_request_insists_on_square_brackets_and_all_three_parts(
        server, clip, fake_litellm):
    fake_litellm.response = completion_response("It starts at [00:00:01].")
    await watch(server, source=str(clip), prompt="When?", timestamps=True)
    asked = question(fake_litellm)
    assert "inside square brackets as [hh:mm:ss]" in asked
    assert "all three parts" in asked and "never write a bare time" in asked


async def test_an_answer_without_marks_is_still_returned_when_start_is_not_given(
        server, clip, fake_litellm):
    fake_litellm.response = completion_response("Red: 00:00, green: 00:05.")
    result = await watch(server, source=str(clip), prompt="?", timestamps=True)
    assert not result.is_error and text_of(result) == "Red: 00:00, green: 00:05."


async def test_an_answer_without_marks_says_what_to_add_when_start_was_given(
        server, clip, fake_litellm, caplog):
    fake_litellm.response = completion_response("Red: 00:00, green: 00:05.")
    with caplog.at_level("WARNING"):
        result = await watch(server, source=str(clip), prompt="?", start=3, timestamps=True)
    message = text_of(result)
    assert not result.is_error and message.startswith("Red: 00:00, green: 00:05.")
    assert "were not moved by `start`" in message and "add 3 s (00:00:03)" in message
    assert "wrote no [hh:mm:ss] marks" in caplog.text


async def test_an_answer_is_left_exactly_as_written_when_times_were_not_asked_for(
        server, clip, fake_litellm):
    fake_litellm.response = completion_response("At [00:01] something. Chapter [1:2].")
    result = await watch(server, source=str(clip), prompt="?", start=3)
    assert text_of(result) == "At [00:01] something. Chapter [1:2]."
