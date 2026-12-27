"""Pipeline integration tests without external downloads or credentials."""

from pathlib import Path

import pytest
from PIL import Image

from phenocam_grits.downloads import atomic_json, sha256
from phenocam_grits.pipeline import Pipeline


def _asset(roi="AG_1000", kind="gcc_1day", source="network"):
    suffix = {"gcc_1day": "1day.csv", "gcc_3day": "3day.csv", "roi_mask": "01.tif"}[kind]
    filename = f"farm_{roi}_{suffix}"
    base = "https://phenocam.nau.edu/data/archive/farm/ROI/" if source == "network" else "https://data.ornldaac.earthdata.nasa.gov/ornl/"
    return {"filename": filename, "url": base + filename, "roi_id": roi, "kind": kind, "size_bytes": None}


class FakeClient:
    def __init__(self):
        self.calls = []

    def site_metadata(self, site):
        return {"sitename": site, "vegetation_type": "AG", "latitude": 30, "longitude": 110}

    def list_rois(self, site):
        return [{"roi_id": roi, "vegetation_type": "AG"} for roi in ("AG_1000", "AG_2000")]

    def list_roi_assets(self, site, roi_id=None):
        self.calls.append(("network", site, roi_id))
        return [_asset(roi, kind) for roi in ("AG_1000", "AG_2000")
                for kind in ("gcc_1day", "gcc_3day", "roi_mask") if not roi_id or roi_id == roi]

    def query_v2_granules(self, **kwargs):
        self.calls.append(("ornl_v2", kwargs))
        return {"assets": [_asset("AG_3000", source="ornl_v2")], "collections": [{"id": "frozen"}]}


@pytest.fixture
def pipeline(tmp_path):
    instance = Pipeline(tmp_path / "data", client=FakeClient())
    yield instance
    instance.executor.shutdown(wait=True)


def _params(**changes):
    params = {"site": "farm", "source": "network", "roi": "AG_1000",
              "start_date": "2018-09-01", "end_date": "2018-09-03", "products": ["gcc_1day"]}
    params.update(changes)
    return params


def test_plan_respects_requested_roi_after_other_roi_query(pipeline):
    pipeline.query(_params(roi="AG_1000"))
    plan = pipeline.plan(_params(roi="AG_2000"))
    assert len(plan["files"]) == 1
    assert plan["files"][0]["roi_id"] == "AG_2000"
    assert plan["files"][0]["kind"] == "gcc_1day"


def test_optional_network_metadata_outage_uses_actual_roi_files(pipeline, monkeypatch):
    from phenocam_grits.client import DiscoveryError

    def unavailable(*args):
        raise DiscoveryError("HTTP 429")

    monkeypatch.setattr(pipeline.client, "list_rois", unavailable)
    result = pipeline.query(_params())
    assert [row["id"] for row in result["rois"]] == ["AG_1000", "AG_2000"]
    assert any("429" in message for message in result["warnings"])
    assert pipeline.plan(_params())["file_count"] == 1
    monkeypatch.setattr(pipeline.client, "list_roi_assets", unavailable)
    with pytest.raises(DiscoveryError):
        pipeline.query(_params())
    assert pipeline.plan(_params(source="ornl_v2", roi="AG_3000"))["file_count"] == 1


def test_network_and_v2_assets_and_historical_roi_are_separate(pipeline):
    pipeline.query(_params())
    result = pipeline.query(_params(source="ornl_v2", roi=""))
    assert [roi["id"] for roi in result["rois"]] == ["AG_3000"]
    plan = pipeline.plan(_params(source="ornl_v2", roi="AG_3000"))
    assert all("ornldaac" in item["url"] for item in plan["files"])
    assert Path(plan["destination"]).parts[-2:] == ("ornl_v2", "farm")
    with pytest.raises(ValueError):
        pipeline.plan(_params(source="ornl_v2", end_date="2019-01-01"))


def test_local_series_filters_dates_and_preserves_roi_source(pipeline):
    root = pipeline.root / "network" / "farm"
    root.mkdir(parents=True)
    source = root / "farm_AG_1000_1day.csv"
    source.write_text("date,gcc_90\n2018-08-31,0.8\n2018-09-01,0.5\n2018-09-03,0.4\n2018-09-04,0.2\n", encoding="utf-8")
    other = root / "farm_AG_2000_1day.csv"
    other.write_text("date,gcc_90\n2018-09-02,0.7\n", encoding="utf-8")
    atomic_json(root / "manifest.json", {"files": {
        source.name: {**_asset(), "path": str(source)},
        other.name: {**_asset("AG_2000"), "path": str(other)},
    }, "images": {}})
    for source_name in ("network", "ornl_v2"):
        pipeline.annotations.save({"site": "farm", "roi": "AG_1000", "year": 2018,
                                   "crop": "maize", "confidence": "uncertain", "source": source_name})
    result = pipeline.local(_params())
    assert [row["date"] for row in result["series"]] == ["2018-09-01", "2018-09-03"]
    assert [row["gcc"] for row in result["series"]] == [0.5, 0.4]
    assert result["series_file"]["roi_id"] == "AG_1000"
    assert [label["source"] for label in result["labels"]] == ["network"]


def _evidence(pipeline):
    root = pipeline.root / "network" / "farm"
    root.mkdir(parents=True, exist_ok=True)
    entries = {}
    for day in (1, 3):
        name = f"farm_2018_09_{day:02d}_120000.jpg"
        path = root / name
        Image.new("RGB", (3, 3), (10, 70 + day, 20)).save(path)
        entries[name] = {"filename": name, "path": str(path), "sha256": sha256(path),
                         "url": "https://phenocam.nau.edu/data/archive/farm/2018/09/" + name}
    atomic_json(root / "manifest.json", {"files": entries, "images": {}})
    return {"site": "farm", "source": "network", "roi": "AG_1000", "crop": "maize", "year": 2018,
            "last_unharvested": "2018-09-01", "first_harvested": "2018-09-03", "confidence": "medium",
            "before_image": "farm_2018_09_01_120000.jpg", "after_image": "farm_2018_09_03_120000.jpg"}


def test_label_requires_matching_downloaded_evidence_dates_and_source(pipeline):
    record = _evidence(pipeline)
    saved = pipeline.save_label(record)
    assert saved["harvest_date"] is None
    assert saved["provenance"]["evidence"]["before_image"]["sha256"]
    for changes in ({"last_unharvested": "2018-09-02"}, {"source": "ornl_v2"},
                    {"after_image": "farm_2018_09_02_120000.jpg"}):
        with pytest.raises(ValueError):
            pipeline.save_label({**record, **changes})


def test_changed_evidence_cannot_retain_old_provenance_checksum(pipeline):
    record = _evidence(pipeline)
    path = pipeline.root / "network" / "farm" / record["after_image"]
    Image.new("RGB", (3, 3), (250, 10, 20)).save(path)
    with pytest.raises(ValueError):
        pipeline.save_label(record)

def test_catalogue_queries_and_plans_omit_raw_contact_fields(pipeline, monkeypatch):
    raw = {"contacts": ["private-contact"]}
    site = {"site": "farm", "vegetation_type": "AG", "raw": raw}
    monkeypatch.setattr(pipeline.client, "list_sites", lambda refresh: [site], raising=False)
    monkeypatch.setattr(pipeline.client, "list_rois", lambda site: [{"roi_id": "AG_1000", "raw": raw}])
    assert "raw" not in pipeline.catalog()["sites"][0]
    result = pipeline.query(_params())
    assert "raw" not in result["metadata"] and "raw" not in result["rois"][0]
    assert "raw" not in pipeline.plan(_params())["metadata"]
    assert site["raw"] == raw
    for folder in ("plans", "queries"):
        assert "private-contact" not in next((pipeline.root / folder).glob("*.json")).read_text(encoding="utf-8")
