import re

import pytest
from mcp import Client
from PIL import Image

from conftest import VIDEO_MODELS
from mymcps.video.sheets import grid_shape, sheets_of

pytestmark = pytest.mark.ffmpeg


async def call(server, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool("extract_frames", args)


def kinds(result):
    return [block.type for block in result.content]


def head(result):
    return result.content[0].text


def sheet_files(tmp_path):
    return sorted((tmp_path / "out").glob("sheet-*.jpg"))


def frame_files(tmp_path):
    return sorted((tmp_path / "out").glob("frame-*.jpg"))


@pytest.fixture
def long_clip(make_clip):
    return make_clip("long.mp4", 40, rate=2)


async def test_sixteen_frames_make_one_sheet_and_the_frames_are_still_saved(
        bare_server, long_clip, tmp_path):
    result = await call(bare_server, source=str(long_clip), count=16, grid=True)
    assert not result.is_error
    assert kinds(result).count("image") == 1
    assert len(sheet_files(tmp_path)) == 1 and len(frame_files(tmp_path)) == 16
    assert len(re.findall(r"^\[\d\d:\d\d:\d\d\] .+frame-.+\.jpg$", head(result), re.M)) == 16
    assert str(sheet_files(tmp_path)[0]) in head(result)


async def test_seventeen_frames_make_two_sheets(bare_server, long_clip, tmp_path):
    result = await call(bare_server, source=str(long_clip), count=17, grid=True)
    assert kinds(result).count("image") == 2 and len(sheet_files(tmp_path)) == 2


async def test_one_frame_is_a_sheet_of_one_cell(bare_server, long_clip, tmp_path):
    await call(bare_server, source=str(long_clip), times=[3], grid=True)
    with Image.open(sheet_files(tmp_path)[0]) as sheet, \
            Image.open(frame_files(tmp_path)[0]) as frame:
        assert sheet.size == frame.size


async def test_a_full_sheet_is_four_by_four_cells(bare_server, make_clip, tmp_path):
    big = make_clip("wide.mp4", 20, rate=1, size="320x240")
    await call(bare_server, source=str(big), count=16, grid=True)
    with Image.open(sheet_files(tmp_path)[0]) as sheet:
        assert sheet.size == (4 * 320, 4 * 240)


async def test_a_short_last_sheet_has_only_the_rows_it_needs(bare_server, make_clip, tmp_path):
    big = make_clip("wide.mp4", 20, rate=1, size="320x240")
    await call(bare_server, source=str(big), count=18, grid=True)
    last = sheet_files(tmp_path)[-1]
    with Image.open(last) as sheet, Image.open(sheet_files(tmp_path)[0]) as first:
        sizes = sorted([sheet.size, first.size])
    assert sizes == [(2 * 320, 240), (4 * 320, 4 * 240)]


async def test_every_cell_carries_a_label_box(bare_server, make_clip, tmp_path):
    big = make_clip("wide.mp4", 10, rate=1, size="320x240")
    await call(bare_server, source=str(big), count=4, grid=True)
    with Image.open(sheet_files(tmp_path)[0]).convert("RGB") as sheet:
        for column in range(4):
            assert sum(sheet.getpixel((column * 320 + 2, 2))) < 40       # the dark label corner


async def test_sheets_are_bounded_by_the_same_limit_as_frames(
        make_ctx, ffmpeg, long_clip, tmp_path):
    from mymcps.video.server import VideoServer
    server = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg,
                                  sections={"video": {**VIDEO_MODELS, "max_returned_frames": 2}}))
    result = await call(server, source=str(long_clip), count=40, grid=True)
    assert kinds(result).count("image") == 2 and len(sheet_files(tmp_path)) == 3
    assert "1 more sheet" in head(result)


async def test_each_sheet_is_led_by_the_times_it_covers(bare_server, long_clip):
    result = await call(bare_server, source=str(long_clip), count=17, grid=True)
    labels = [block.text for block in result.content[1:] if block.type == "text"]
    assert len(labels) == 2 and all(re.match(r"\[\d\d:\d\d:\d\d\]-\[\d\d:\d\d:\d\d\]", t)
                                    for t in labels)


async def test_without_grid_there_are_no_sheets(bare_server, long_clip, tmp_path):
    await call(bare_server, source=str(long_clip), count=16)
    assert sheet_files(tmp_path) == []


@pytest.mark.parametrize("cells, shape", [(1, (1, 1)), (2, (2, 1)), (4, (4, 1)), (5, (4, 2)),
                                          (16, (4, 4))])
def test_grid_shape(cells, shape):
    assert grid_shape(cells) == shape


@pytest.mark.parametrize("total, parts", [(0, []), (1, [(0, 1)]), (16, [(0, 16)]),
                                          (17, [(0, 16), (16, 17)]), (33, [(0, 16), (16, 32),
                                                                           (32, 33)])])
def test_sheets_of(total, parts):
    assert sheets_of(total) == parts
