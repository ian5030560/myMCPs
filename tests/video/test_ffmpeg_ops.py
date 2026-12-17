"""The ffmpeg operations only the video server uses, run with the real bundled ffmpeg."""

import pytest

from mymcps.video import ffmpeg_ops

pytestmark = pytest.mark.ffmpeg


async def test_frames_at_given_times(ffmpeg, clip):
    frames = await ffmpeg_ops.extract_frames(ffmpeg, clip, times=[0.5, 2.0], max_side=32)
    assert len(frames) == 2 and all(f.stat().st_size > 0 for f in frames)


async def test_frames_at_a_rate_within_a_range(ffmpeg, clip):
    frames = await ffmpeg_ops.extract_frames(ffmpeg, clip, fps=1, start=1, end=3)
    assert 1 <= len(frames) <= 3


async def test_a_smaller_copy_keeps_the_sound(ffmpeg, make_clip):
    big = make_clip("big.mp4", 2, size="320x240")
    small = await ffmpeg_ops.compress(ffmpeg, big, max_height=120)
    info = await ffmpeg.probe(small)
    assert info.height == 120 and info.has_audio
