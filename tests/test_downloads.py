"""Transfer integrity and archive boundary tests; all data is synthetic/local."""

import io
from pathlib import Path
import tarfile

import pytest
import requests
from PIL import Image

from phenocam_grits.downloads import Downloader, extract_images, image_timestamp, sha256


class Response:
    def __init__(self, body, url, content_length=None, content_type="text/csv"):
        self.body, self.url = body, url
        self.status_code = 200
        self.headers = {"Content-Type": content_type, "Content-Length": str(len(body) if content_length is None else content_length)}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size):
        yield self.body


def _downloader(monkeypatch, body=b"date,gcc_90\n2018-09-01,0.5\n", **response_options):
    downloader = Downloader()
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        return Response(body, url, **response_options)

    monkeypatch.setattr(downloader.session, "get", get)
    return downloader, calls


def _asset(url=None):
    return {"filename": "farm_AG_1000_1day.csv", "kind": "gcc_1day",
            "url": url or "https://phenocam.nau.edu/data/archive/farm/ROI/farm_AG_1000_1day.csv"}


@pytest.mark.parametrize("field,value", [("size_bytes", 10000), ("expected_sha256", "0" * 64)])
def test_upstream_integrity_failure_keeps_prior_file(tmp_path, monkeypatch, field, value):
    downloader, calls = _downloader(monkeypatch)
    file = tmp_path / _asset()["filename"]
    file.write_bytes(b"prior")
    old = {**_asset(), "sha256": sha256(file)}
    with pytest.raises(ValueError, match="上游"):
        downloader.fetch({**_asset(), field: value}, file, previous=old)
    assert calls == [old["url"]] and file.read_bytes() == b"prior"


def test_errors_do_not_persist_redirect_urls(tmp_path, monkeypatch):
    downloader = Downloader()

    def fail(*args, **kwargs):
        raise requests.ConnectionError("https://example.org/private-file?signature=confidential")

    monkeypatch.setattr(downloader.session, "get", fail)
    with pytest.raises(OSError, match="ConnectionError") as exc:
        downloader.fetch(_asset(), tmp_path / "data.csv")
    assert "confidential" not in str(exc.value)


def test_v2_restriction_and_missing_login_are_distinct(tmp_path, monkeypatch):
    downloader = Downloader()
    url = "https://data.ornldaac.earthdata.nasa.gov/protected/test.csv"
    asset = {**_asset(url), "source": "ornl_phenocam_v2"}
    response = Response(b"status", url)
    monkeypatch.setattr(downloader, "_session_for", lambda url: downloader.session)
    monkeypatch.setattr(downloader.session, "get", lambda *args, **kwargs: response)
    for code, error, match in [(401, PermissionError, "Earthdata"), (404, FileNotFoundError, "v2.0")]:
        response.status_code = code
        with pytest.raises(error, match=match):
            downloader.fetch(asset, tmp_path / "no.csv")
        assert not (tmp_path / "no.csv").exists()


def test_receipt_reuses_unchanged_file_but_restarts_partial_and_tampered_file(tmp_path, monkeypatch):
    downloader, calls = _downloader(monkeypatch)
    destination = tmp_path / _asset()["filename"]
    destination.with_name(destination.name + ".part").write_bytes(b"interrupted bytes")
    first = downloader.fetch(_asset(), destination)
    assert first["sha256"] == sha256(destination)
    assert first["reused"] is False
    assert not destination.with_name(destination.name + ".part").exists()
    second = downloader.fetch(_asset(), destination, first)
    assert second["reused"] is True and len(calls) == 1
    destination.write_bytes(b"changed bytes")
    third = downloader.fetch(_asset(), destination, first)
    assert third["reused"] is False and len(calls) == 2


def test_changed_asset_url_is_not_silently_reused(tmp_path, monkeypatch):
    downloader, calls = _downloader(monkeypatch)
    destination = tmp_path / _asset()["filename"]
    first = downloader.fetch(_asset(), destination)
    changed = _asset("https://phenocam.sr.unh.edu/new/farm_AG_1000_1day.csv")
    receipt = downloader.fetch(changed, destination, first)
    assert len(calls) == 2
    assert receipt["url"] == changed["url"]
    assert receipt["reused"] is False


@pytest.mark.parametrize("body,length,content_type", [
    (b"abc", 10, "text/csv"), (b"<html>login</html>", None, "application/octet-stream"),
    (b"login", None, "text/html"), (b"", None, "text/csv"),
])
def test_bad_responses_never_become_completed_files(tmp_path, monkeypatch, body, length, content_type):
    downloader, _ = _downloader(monkeypatch, body, content_length=length, content_type=content_type)
    destination = tmp_path / "data.csv"
    with pytest.raises((ValueError, OSError)):
        downloader.fetch(_asset(), destination)
    assert not destination.exists()


def _jpeg():
    buffer = io.BytesIO()
    Image.new("RGB", (3, 3), (10, 50, 20)).save(buffer, format="JPEG")
    return buffer.getvalue()


def _tar(path, names, symlink=None):
    image = _jpeg()
    with tarfile.open(path, "w:gz") as archive:
        for name in names:
            member = tarfile.TarInfo(name)
            member.size = len(image)
            archive.addfile(member, io.BytesIO(image))
        if symlink:
            member = tarfile.TarInfo(symlink)
            member.type = tarfile.SYMTYPE
            member.linkname = "../outside.jpg"
            archive.addfile(member)


def test_archive_selects_local_noon_step_and_exact_site(tmp_path):
    archive = tmp_path / "images.tar.gz"
    _tar(archive, ["nested/farm_2018_09_01_110000.jpg", "nested/farm_2018_09_01_121000.jpg",
                   "farm_2018_09_01_130000.jpg", "farm_2018_09_02_120000.jpg",
                   "farm_2018_09_03_120000.jpg", "farm_east_2018_09_03_115900.jpg",
                   "farm_2018_08_31_120000.jpg"])
    result = extract_images(archive, tmp_path / "extracted", "2018-09-01", "2018-09-03", "farm", step_days=2)
    assert [entry["filename"] for entry in result] == ["farm_2018_09_01_121000.jpg", "farm_2018_09_03_120000.jpg"]
    all_images = extract_images(archive, tmp_path / "all", "2018-09-03", "2018-09-03", "farm", mode="all")
    assert len(all_images) == 1
    assert all(Path(entry["path"]).parent == tmp_path / "all" for entry in all_images)
    assert image_timestamp("farm_2018_09_01_003000.jpg") == "2018-09-01T00:30:00"


@pytest.mark.parametrize("name", ["../outside.jpg", "/absolute.jpg", "C:/outside.jpg", "nested/../../outside.jpg"])
def test_archive_rejects_unsafe_member_paths(tmp_path, name):
    archive = tmp_path / "unsafe.tar.gz"
    _tar(archive, [name])
    with pytest.raises(ValueError):
        extract_images(archive, tmp_path / "out", "2018-09-01", "2018-09-03", "farm")
    assert not (tmp_path / "outside.jpg").exists()


def test_archive_rejects_links_and_count_limit(tmp_path):
    archive = tmp_path / "links.tar.gz"
    _tar(archive, [], symlink="farm_2018_09_01_120000.jpg")
    with pytest.raises(ValueError):
        extract_images(archive, tmp_path / "out", "2018-09-01", "2018-09-03", "farm")
    _tar(archive, ["farm_2018_09_01_120000.jpg", "farm_2018_09_02_120000.jpg"])
    with pytest.raises(ValueError):
        extract_images(archive, tmp_path / "out", "2018-09-01", "2018-09-03", "farm", max_images=1)
