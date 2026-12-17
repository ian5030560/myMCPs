"""The ffmpeg operations only the audio server uses, run with the real bundled ffmpeg."""

import pytest

from mymcps.audio import ffmpeg_ops

pytestmark = pytest.mark.ffmpeg


async def test_audio_is_taken_from_a_range_of_a_recording(ffmpeg, tone):
    audio = await ffmpeg_ops.extract_audio(ffmpeg, tone, start=1, end=3)
    info = await ffmpeg.probe(audio)
    assert 1.5 < info.duration < 2.5 and not info.has_video


async def test_silences_are_found_with_their_times(ffmpeg, long_audio):
    silences = await ffmpeg_ops.detect_silences(ffmpeg, long_audio)
    assert [(round(a), round(b)) for a, b in silences] == [(8, 9), (17, 18)]


async def test_a_recording_is_cut_where_asked_without_a_gap(ffmpeg, long_audio):
    parts = await ffmpeg_ops.split_at(ffmpeg, long_audio, [8.5, 17.5])
    durations = [(await ffmpeg.probe(part)).duration for part in parts]
    assert len(parts) == 3
    assert durations[0] == pytest.approx(8.5, abs=0.2)
    assert sum(durations) == pytest.approx(25, abs=0.3)
