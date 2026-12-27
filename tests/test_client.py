"""Catalogue boundary and selection regression tests; no network access."""
from datetime import date
from pathlib import Path

import pytest

from phenocam_grits.client import (
    BASE_URL, NETWORK_SOURCE, V2_SOURCE, DiscoveryError, PhenoCamClient,
    image_asset, normalize_site, ornl_asset, parse_roi_listing,
)


class FakeResponse:
    def __init__(self, payload, url="https://example.invalid", headers=None):
        self.payload, self.url = payload, url
        self.headers = headers or {}

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        return FakeResponse(self.responses.pop(0), url=url)


def rgb(day, hour="120001", site="farm"):
    return f"/data/archive/{site}/2018/09/{site}_2018_09_{day:02d}_{hour}.jpg"


def test_roi_discovery_rejects_backups_parent_and_foreign_links():
    html = """
    <a href="../">parent</a>
    <a href="farm_AG_1000_1day.csv">daily</a>
    <a href="farm_AG_1000_3day.csv">3day</a>
    <a href="farm_AG_1000_01.tif">mask</a>
    <a href="farm_AG_1000_roi.csv">mask validity</a>
    <a href="farm_AG_1000_01_overlay.png">overlay</a>
    <a href="farm_AG_1000_roistats.csv">image stats</a>
    <a href="farm_AG_1000_roistats.csv.bak">backup</a>
    <a href="farm_AG_1000_roi.csv~">backup</a>
    <a href="https://attacker.invalid/farm_AG_1000_1day.csv">foreign</a>
    <a href="../farm_AG_1000_1day.csv">outside</a>
    <a href="farm_DB_1000_1day.csv">another ROI</a>
    """
    assets = parse_roi_listing(html, "farm", "AG_1000")
    assert {a["kind"] for a in assets} == {
        "gcc_1day", "gcc_3day", "roi_mask", "roi_definition", "roi_overlay", "roistats"
    }
    assert all(a["source"] == NETWORK_SOURCE and a["roi_id"] == "AG_1000" for a in assets)
    assert all(a["url"].startswith(BASE_URL + "/data/archive/farm/ROI/") for a in assets)


@pytest.mark.parametrize("site", ["../farm", "farm/path", "https://example.org", "", "farm..evil"])
def test_site_identifier_rejects_paths(site):
    with pytest.raises(ValueError):
        PhenoCamClient(session=FakeSession([])).site_metadata(site)


def test_site_normalization_retains_crop_and_time_metadata():
    raw = {"Sitename": "shangqiu", "Lat": 34.5155, "Lon": 115.595, "utc_offset": 8,
           "date_first": "2018-01-24", "active": True,
           "sitemetadata": {"primary_veg_type": "AG", "dominant_species": "Zea mays, Triticum asetivum"}}
    site = normalize_site(raw)
    assert site["vegetation_type"] == "AG"
    assert site["raw"] is raw
    assert site["utc_offset"] == 8
    assert "Zea mays" in site["dominant_species"]


def test_pagination_and_correct_roi_filter_parameter():
    record = {"site": "farm", "roi_name": "farm_AG_1000", "roitype": "AG"}
    session = FakeSession([
        {"results": [record], "next": BASE_URL + "/api/roilists/?offset=1"},
        {"results": [{"site": "wrong", "roi_name": "wrong_DB_1000"}], "next": None},
    ])
    rois = PhenoCamClient(session=session).list_rois("farm")
    assert [r["roi_id"] for r in rois] == ["AG_1000"]
    assert session.calls[0][1]["sitename"] == "farm"
    assert session.calls[1][1] is None


def test_catalogue_upgrades_same_host_http_next_link_to_https():
    next_page = "/api/cameras/?limit=1000&offset=1000"
    session = FakeSession([
        {"results": [{"Sitename": "first"}], "next": "http://phenocam.nau.edu" + next_page},
        {"results": [{"Sitename": "last"}], "next": None},
    ])
    sites = PhenoCamClient(session=session).list_sites()
    assert [row["site"] for row in sites] == ["first", "last"]
    assert session.calls[1][:2] == (BASE_URL + next_page, None)


def test_external_pagination_is_rejected():
    client = PhenoCamClient(session=FakeSession([{"results": [], "next": "https://evil.invalid/?offset=1"}]))
    with pytest.raises(DiscoveryError, match="pagination"):
        client.list_sites()


def test_midday_filter_uses_local_date_removes_ir_and_resolves_duplicates():
    rows = [{"imgpath": rgb(1, "110001")}, {"imgpath": rgb(1)},
            {"imgpath": rgb(1).replace("farm_2018", "farm_IR_2018")},
            {"imgpath": rgb(2)}, {"imgpath": rgb(4)}, {"imgpath": rgb(4)}]
    client = PhenoCamClient(session=FakeSession([rows]))
    images = client.midday_images("farm", "2018-09-01", "2018-09-04")
    assert [a["date"] for a in images] == ["2018-09-01", "2018-09-02", "2018-09-04"]
    assert images[0]["timestamp"] == "2018-09-01T12:00:01"
    assert images[0]["time_basis"] == "camera_local"


def test_midday_sampling_does_not_fill_gaps_and_never_silently_truncates():
    rows = [{"imgpath": rgb(day)} for day in [1, 2, 4, 5]]
    client = PhenoCamClient(session=FakeSession([rows, rows]))
    images = client.midday_images("farm", "2018-09-01", "2018-09-05", step_days=2)
    assert [a["date"] for a in images] == ["2018-09-01", "2018-09-05"]
    with pytest.raises(ValueError, match="4 images"):
        client.midday_images("farm", "2018-09-01", "2018-09-05", max_images=2)


def test_daily_listing_uses_discovered_urls_and_exact_day():
    client = PhenoCamClient(session=FakeSession([{"imagelist": [rgb(1), rgb(2), rgb(2, "123001")]}]))
    images = client.daily_images("farm", date(2018, 9, 2))
    assert len(images) == 2
    assert all(a["date"] == "2018-09-02" for a in images)


@pytest.mark.parametrize("url", ["https://evil.invalid" + rgb(1), rgb(1, "250000"),
                                 rgb(1).replace("farm_2018", "farm_IR_2018")])
def test_invalid_image_entries_ignored(url):
    assert image_asset(url, "farm") is None


def test_metadata_cache_reuses_response_and_refreshes(tmp_path):
    payload = {"Sitename": "farm"}
    session = FakeSession([payload, payload])
    client = PhenoCamClient(cache_dir=tmp_path, session=session)
    client.site_metadata("farm")
    client.site_metadata("farm")
    assert len(session.calls) == 1
    client.site_metadata("farm", refresh=True)
    assert len(session.calls) == 2
    assert len(list(Path(tmp_path).glob("*.json"))) == 1


def test_ornl_archive_uses_filename_month_not_coarse_global_dates():
    row = {"granule_name": "shangqiu_2018_09.tar.gz",
           "pathname": "/global_vegetation/Phenocam_Images_V2/data/shangqiu/2018",
           "start_date": "1999-11-16", "end_date": "2018-12-31", "size": "2.5 GB"}
    asset = ornl_asset(row, "imagery")
    assert asset["time_start"] == "2018-09-01"
    assert asset["time_end"] == "2018-09-30"
    assert asset["kind"] == "image_archive"
    assert asset["source"] == V2_SOURCE
    assert asset["earthdata_login_required"]
    assert asset["size_bytes"] is None  # human-rounded sizes must not drive integrity checks


def test_v2_cmr_empty_falls_back_to_official_files_without_switching_product(monkeypatch):
    client = PhenoCamClient(session=FakeSession([]))
    monkeypatch.setattr(client, "v2_collections", lambda: [{"product": "phenology", "concept_id": "C1", "doi": "10.3334/ORNLDAAC/1674"}])
    monkeypatch.setattr(client, "_request", lambda *args: FakeResponse({"feed": {"entry": []}}, headers={"CMR-Hits": "0"}))
    rows = [
        {"granule_name": "farm_AG_1000_1day.csv", "pathname": "/global_vegetation/PhenoCam_V2/data/data_record_4", "start_date": "2014-01-01", "end_date": "2018-12-31"},
        {"granule_name": "farmother_AG_1000_1day.csv", "pathname": "/global_vegetation/PhenoCam_V2/data/data_record_4", "start_date": "2014-01-01", "end_date": "2018-12-31"},
    ]
    monkeypatch.setattr(client, "_json", lambda *args, **kwargs: {"data": rows, "recordsTotal": 2})
    result = client.query_v2_granules(site="farm", start="2018-09-01", end="2018-09-02")
    assert result["hits"] == 1
    assert result["discovery_backend"] == "ornl_file_table"
    assert result["assets"][0]["kind"] == "gcc_1day"
    assert result["assets"][0]["source"] == V2_SOURCE
    assert "farm_AG_1000" in result["assets"][0]["url"]


def test_ornl_month_filter_and_cap_are_explicit(monkeypatch):
    client = PhenoCamClient(session=FakeSession([]))
    rows = [{"granule_name": f"farm_2018_{month:02d}.tar.gz",
             "pathname": "/global_vegetation/Phenocam_Images_V2/data/farm/2018"} for month in [8, 9, 10]]
    monkeypatch.setattr(client, "_json", lambda *args, **kwargs: {"data": rows, "recordsTotal": 3})
    selected = client._ornl_v2_files("imagery", "farm", (date(2018, 9, 1), date(2018, 9, 2)), 10)
    assert selected["hits"] == 1
    assert selected["assets"][0]["filename"] == "farm_2018_09.tar.gz"
    capped = client._ornl_v2_files("imagery", "farm", None, 1)
    assert capped["truncated"] and capped["hits"] == 3


def test_partial_ornl_catalogue_never_looks_complete(monkeypatch):
    client = PhenoCamClient(session=FakeSession([]))
    monkeypatch.setattr(client, "_json", lambda *args, **kwargs: {"data": [], "recordsTotal": 5504})
    with pytest.raises(DiscoveryError, match="partial"):
        client._ornl_v2_files("phenology", "farm", None, 10)


def test_cmr_assets_have_same_product_kinds_as_ornl_and_keep_static_metadata(monkeypatch):
    client = PhenoCamClient(session=FakeSession([]))
    monkeypatch.setattr(client, "v2_collections", lambda: [{"product": "phenology", "concept_id": "C1", "doi": "10.3334/ORNLDAAC/1674"}])
    files = ["farm_AG_1000_1day.csv", "farm_AG_1000_01.tif", "farm_meta.json"]
    rows = [{"id": name, "links": [{"href": "https://data.ornldaac.earthdata.nasa.gov/protected/" + name,
                                    "rel": "http://esipfed.org/ns/fedsearch/1.1/data#"}]} for name in files]
    def request(url, params):
        assert "temporal" not in params  # static records may have no time metadata
        return FakeResponse({"feed": {"entry": rows}}, headers={"CMR-Hits": "3"})
    monkeypatch.setattr(client, "_request", request)
    result = client.query_v2_granules(site="farm", start="2018-09-01", end="2018-09-02")
    assert {a["kind"] for a in result["assets"]} == {"gcc_1day", "roi_mask", "site_metadata"}
    assert result["assets"][0]["roi_id"] == "AG_1000"
    assert result["discovery_backend"] == "cmr"


@pytest.mark.parametrize("failure", ["collections", "granules"])
def test_cmr_service_outage_still_uses_official_ornl_catalogue(monkeypatch, failure):
    client = PhenoCamClient(session=FakeSession([]))
    def unavailable(*args, **kwargs):
        raise DiscoveryError("service temporarily unavailable")
    if failure == "collections":
        monkeypatch.setattr(client, "v2_collections", unavailable)
    else:
        monkeypatch.setattr(client, "v2_collections", lambda: [{"product": "phenology", "concept_id": "C1"}])
        monkeypatch.setattr(client, "_request", unavailable)
    monkeypatch.setattr(client, "_json", lambda *args, **kwargs: {
        "recordsTotal": 1, "data": [{"granule_name": "farm_AG_1000_1day.csv",
        "pathname": "/global_vegetation/PhenoCam_V2/data/data_record_4"}]})
    result = client.query_v2_granules(site="farm")
    assert result["hits"] == 1
    assert result["assets"][0]["source"] == V2_SOURCE
    assert result["discovery_backend"] == "ornl_file_table"
    assert any("unavailable" in warning for warning in result["warnings"])

def test_failed_refresh_keeps_both_pages_of_previous_site_catalogue(tmp_path):
    next_url = BASE_URL + "/api/cameras/?offset=1"
    session = FakeSession([
        {"results": [{"Sitename": "one"}], "next": next_url},
        {"results": [{"Sitename": "two"}], "next": None},
        {"results": [{"Sitename": "new"}], "next": next_url},
    ])
    client = PhenoCamClient(cache_dir=tmp_path, session=session)
    assert [s["site"] for s in client.list_sites()] == ["one", "two"]
    original = client.cached_sites()
    def interrupted(url, params=None, timeout=None):
        if url == next_url:
            raise DiscoveryError("HTTP 503")
        return FakeResponse(session.responses.pop(0), url=url)
    session.get = interrupted
    with pytest.raises(DiscoveryError, match="503"):
        client.list_sites(refresh=True)
    assert client.cached_sites() == original
    assert client.list_sites() == original[0]


def test_all_frames_read_each_selected_month_once_and_apply_daily_limit():
    october = rgb(2).replace("2018/09", "2018/10").replace("_09_", "_10_")
    monthly = {"imagelist": [rgb(28), rgb(29), rgb(30), rgb(30), rgb(30, "143000")]}
    session = FakeSession([monthly, {"imagelist": [october]}])
    client = PhenoCamClient(session=session)
    images = client.daily_images("farm", "2018-09-28", end="2018-10-02", step_days=2, max_images=2)
    assert [r["date"] for r in images] == ["2018-09-28", "2018-09-30", "2018-09-30", "2018-10-02"]
    assert len(session.calls) == 2
    client = PhenoCamClient(session=FakeSession([monthly]))
    with pytest.raises(ValueError, match="above limit"):
        client.daily_images("farm", "2018-09-28", end="2018-09-30", max_images=1)
