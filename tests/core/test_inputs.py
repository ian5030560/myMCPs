import tempfile
from pathlib import Path

import httpx
import pytest
import respx

from mymcps.core.config import Settings
from mymcps.core.errors import DownloadError, InputNotFoundError
from mymcps.core.inputs import InputResolver


async def test_local_file(tmp_path):
    f = tmp_path / "a.m4a"
    f.write_bytes(b"123")
    async with await InputResolver(Settings()).resolve(str(f)) as inp:
        assert inp.path == f.resolve() and inp.size == 3 and inp.mime == "audio/mp4"
        assert inp.to_data_url().startswith("data:audio/mp4;base64,")
    assert f.exists()  # local files are never deleted


async def test_the_digest_is_of_the_bytes_not_of_the_path(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"same bytes")
    (tmp_path / "b.mp4").write_bytes(b"same bytes")
    (tmp_path / "c.mp4").write_bytes(b"other bytes")
    resolver = InputResolver(Settings())
    digests = [await (await resolver.resolve(str(tmp_path / n))).sha256()
               for n in ("a.mp4", "b.mp4", "c.mp4")]
    assert digests[0] == digests[1] != digests[2] and len(digests[0]) == 64


async def test_missing_file(tmp_path):
    with pytest.raises(InputNotFoundError):
        await InputResolver(Settings()).resolve(str(tmp_path / "no.mp4"))


async def test_reads_files_anywhere_without_folder_restriction(tmp_path):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    (tmp_path / "two" / "b.png").write_bytes(b"x")
    r = InputResolver(Settings())
    async with await r.resolve(str(tmp_path / "one" / ".." / "two" / "b.png")) as inp:
        assert inp.path == (tmp_path / "two" / "b.png").resolve()


@respx.mock
async def test_url_download_and_cleanup():
    respx.get("https://h.test/dir/clip.mp4").mock(
        return_value=httpx.Response(200, content=b"video-bytes"))
    async with await InputResolver(Settings()).resolve("https://h.test/dir/clip.mp4") as inp:
        path = inp.path
        assert inp.is_temp and path.suffix == ".mp4" and path.read_bytes() == b"video-bytes"
        assert inp.mime == "video/mp4"
    assert not path.exists()


@respx.mock
async def test_url_content_type_extension():
    respx.get("https://h.test/get").mock(
        return_value=httpx.Response(200, content=b"x", headers={"content-type": "audio/mpeg"}))
    inp = await InputResolver(Settings()).resolve("https://h.test/get")
    assert inp.path.suffix in (".mp3", ".mpga", ".mp2")
    inp.cleanup()


@respx.mock
async def test_url_too_large_and_http_error():
    respx.get("https://h.test/big").mock(return_value=httpx.Response(200, content=b"x" * 2_000_000))
    with pytest.raises(DownloadError, match="exceeds 1 MB"):
        await InputResolver(Settings(max_download_mb=1)).resolve("https://h.test/big")
    respx.get("https://h.test/404").mock(return_value=httpx.Response(404))
    with pytest.raises(DownloadError, match="404"):
        await InputResolver(Settings()).resolve("https://h.test/404")


@respx.mock
async def test_a_download_goes_to_the_folder_it_is_given(tmp_path):
    respx.get("https://h.test/clip.mp4").mock(return_value=httpx.Response(200, content=b"v"))
    folder = tmp_path / "downloads"            # not there yet: the resolver makes it
    async with await InputResolver(Settings(), download_dir=folder).resolve(
            "https://h.test/clip.mp4") as inp:
        assert inp.path.parent == folder and inp.path.read_bytes() == b"v"
    assert list(folder.iterdir()) == []


@respx.mock
async def test_without_a_folder_downloads_go_to_the_system_temp_folder():
    respx.get("https://h.test/clip.mp4").mock(return_value=httpx.Response(200, content=b"v"))
    async with await InputResolver(Settings()).resolve("https://h.test/clip.mp4") as inp:
        assert inp.path.parent == Path(tempfile.gettempdir())
