from conftest import transcription_response
from mymcps.audio.transcription import Segment, Transcription, Word, transcription_from


def test_a_transcription_comes_back_as_a_value():
    answer = transcription_response(
        " hello ", segments=[{"start": 1, "text": " a "}, {"start": None, "text": "x"}],
        words=[{"start": 0.5, "end": 1.0, "word": "hi"}, {"start": 2, "text": "yo"},
               {"start": 3, "word": " "}])
    assert transcription_from(answer) == Transcription(
        "hello", [Segment(1.0, "a")], [Word(0.5, 1.0, "hi"), Word(2.0, None, "yo")])
    assert transcription_from({"text": "plain"}) == Transcription("plain", [], [])
