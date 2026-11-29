import re

import pytest
from mcp import Client
from PIL import Image

from conftest import VIDEO_MODELS
from mymcps.video.frames import pick_evenly

pytestmark = pytest.mark.ffmpeg


async def call(server, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool("extract_frames", args)


def kinds(result):
    return [block.type for block in result.content]


def texts(result):
    return [block.text for block in result.content if block.type == "text"]


def saved(tmp_path):
    return sorted((tmp_path / "out").glob("*.jpg"))


def listed(result):
    """The (time, path) lines of the listing."""
    return re.findall(r"^\[(\d\d:\d\d:\d\d)\] (.+)$", texts(result)[0], re.M)


async def test_frames_at_chosen_times_are_saved_listed_and_shown(bare_server, clip, tmp_path):
    result = await call(bare_server, source=str(clip), times=[1, "00:03"])
    assert not result.is_error
    assert [time for time, _ in listed(result)] == ["00:00:01", "00:00:03"]
    files = saved(tmp_path)
    assert len(files) == 2 and {str(f) for f in files} == {path for _, path in listed(result)}
    for path in files:
        with Image.open(path) as frame:
            assert frame.size == (64, 48)
    assert kinds(result).count("image") == 2


async def test_each_image_is_led_by_its_time(bare_server, clip):
    result = await call(bare_server, source=str(clip), times=[1, 3])
    assert kinds(result) == ["text", "text", "image", "text", "image"]
    assert texts(result)[1:] == ["[00:00:01]", "[00:00:03]"]


async def test_count_spreads_frames_evenly_over_the_video(bare_server, clip):
    result = await call(bare_server, source=str(clip), count=3)
    assert [time for time, _ in listed(result)] == ["00:00:01", "00:00:03", "00:00:05"]


async def test_count_is_eight_when_neither_times_nor_count_is_given(bare_server, clip, tmp_path):
    result = await call(bare_server, source=str(clip))
    assert len(listed(result)) == 8 and len(saved(tmp_path)) == 8


async def test_count_stays_inside_start_and_end_and_times_stay_on_the_whole_video(
        bare_server, clip):
    result = await call(bare_server, source=str(clip), count=2, start=2, end=6)
    assert [time for time, _ in listed(result)] == ["00:00:03", "00:00:05"]
    result = await call(bare_server, source=str(clip), times=[5], start=1, end=2)
    assert [time for time, _ in listed(result)] == ["00:00:05"]


async def test_times_and_count_together_are_refused(bare_server, clip, fake_litellm):
    result = await call(bare_server, source=str(clip), times=[1], count=2)
    assert result.is_error and "either" in texts(result)[0].lower()


@pytest.mark.parametrize("args", [{"count": 0}, {"count": -2}, {"times": []},
                                  {"times": [99]}, {"times": [-1]}, {"times": ["abc"]},
                                  {"start": 5, "end": 2}, {"start": 99}])
async def test_a_bad_request_fails_before_any_frame_is_taken(bare_server, clip, tmp_path, args):
    result = await call(bare_server, source=str(clip), **args)
    assert result.is_error and saved(tmp_path) == []


async def test_a_size_limit_shrinks_the_frames(bare_server, make_clip, tmp_path):
    big = make_clip("big.mp4", 3, size="320x240")
    await call(bare_server, source=str(big), times=[1], max_side=100)
    with Image.open(saved(tmp_path)[0]) as frame:
        assert max(frame.size) == 100


async def test_only_a_bounded_number_of_images_is_attached_the_rest_is_listed(
        make_ctx, ffmpeg, clip, tmp_path):
    from mymcps.video.server import VideoServer
    server = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg,
                                  sections={"video": {**VIDEO_MODELS, "max_returned_frames": 3}}))
    result = await call(server, source=str(clip), count=10)
    assert kinds(result).count("image") == 3
    assert len(listed(result)) == 10 and len(saved(tmp_path)) == 10
    assert "7 more frames were saved but not attached" in texts(result)[0]
    attached = [t for t in texts(result)[1:]]
    assert attached[0] == listed(result)[0][0].join("[]")        # the sample starts at the first
    assert attached[-1] == listed(result)[-1][0].join("[]")      # and ends at the last frame


async def test_nothing_is_said_about_unattached_frames_when_all_fit(bare_server, clip):
    result = await call(bare_server, source=str(clip), count=4)
    assert "not attached" not in texts(result)[0]


async def test_the_default_bound_is_32(bare_server, make_clip):
    long_clip = make_clip("forty.mp4", 40, rate=1)
    result = await call(bare_server, source=str(long_clip), count=40)
    assert kinds(result).count("image") == 32 and len(listed(result)) == 40


async def test_it_needs_no_model_and_calls_none(bare_server, clip, fake_litellm):
    result = await call(bare_server, source=str(clip), count=2)
    assert not result.is_error and fake_litellm.calls == []


async def test_work_files_are_removed(bare_server, clip, workdir):
    await call(bare_server, source=str(clip), count=3)
    await call(bare_server, source=str(clip), times=[99])
    assert not workdir.exists() or list(workdir.iterdir()) == []


async def test_audio_only_input_is_refused(bare_server, tone):
    result = await call(bare_server, source=str(tone), count=2)
    assert result.is_error and "no video stream" in texts(result)[0]


@pytest.mark.parametrize("total, shown, expected", [
    (10, 3, [0, 4, 9]), (10, 2, [0, 9]), (10, 1, [4]), (5, 5, [0, 1, 2, 3, 4]),
    (3, 5, [0, 1, 2])])
def test_pick_evenly_covers_the_whole_range(total, shown, expected):
    assert pick_evenly(total, shown) == expected


def test_pick_evenly_never_repeats_an_index():
    for total in range(1, 70):
        for shown in range(1, 40):
            picked = pick_evenly(total, shown)
            assert picked == sorted(set(picked)) and len(picked) == min(total, shown)


async def test_frames_sharing_a_second_are_numbered_in_time_order(bare_server, clip, tmp_path):
    # twelve frames over a few seconds: several share a rounded time
    result = await call(bare_server, source=str(clip), count=12)
    entries = listed(result)
    times = [time for time, _ in entries]
    assert len(set(times)) < len(times)                         # a time is repeated
    names = [path.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for _, path in entries]
    numbers = [int(re.match(r"frame-(\d+)-", name).group(1)) for name in names]
    assert numbers == list(range(1, 13))                        # listed order = numbered order
    assert names == sorted(names)                               # and sorting by name keeps it
