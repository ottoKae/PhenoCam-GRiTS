import csv
import json

import pytest

from phenocam_grits.annotations import AnnotationStore, validate_annotation


def _label(**changes):
    record = {
        "site": "testfarm", "roi": "AG_1000", "crop": "maize", "year": 2018,
        "last_unharvested": "2018-09-01", "first_harvested": "2018-09-03",
        "confidence": "high", "notes": "Rows disappear, cut stubble visible.",
        "before_image": "https://example.org/testfarm_2018_09_01_120000.jpg",
        "after_image": "https://example.org/testfarm_2018_09_03_120000.jpg",
        "provenance": {"dataset": "PhenoCam network", "roi_mask": "AG_1000_01.tif"},
    }
    record.update(changes)
    return record


def test_confirmed_interval_does_not_invent_exact_day():
    label = validate_annotation(_label())
    assert label["status"] == "confirmed"
    assert label["harvest_date"] is None
    assert label["interval_days"] == 2
    assert label["time_basis"] == "camera_local_standard_time"


@pytest.mark.parametrize("changes", [
    {"crop": ""}, {"roi": ""}, {"year": 2019},
    {"last_unharvested": "2018-09-04"}, {"harvest_date": "2018-09-04"},
    {"before_image": ""}, {"first_harvested": None},
    {"before_image": "same.jpg", "after_image": "same.jpg"},
    {"confidence": "sure"}, {"year": 2018.5},
])
def test_invalid_confirmed_records_rejected(changes):
    with pytest.raises(ValueError):
        validate_annotation(_label(**changes))


def test_uncertain_can_be_recorded_without_dates_or_evidence():
    label = validate_annotation({"site": "farm", "roi": "AG_1000", "crop": "unknown", "year": 2018,
                                 "confidence": "uncertain", "notes": "Image gap; crop identity not verified."})
    assert label["status"] == "uncertain"
    assert label["harvest_date"] is None
    assert label["interval_days"] is None


def test_exact_date_inside_same_day_interval_and_cross_year_intervals():
    label = validate_annotation(_label(first_harvested="2018-09-01", harvest_date="2018-09-01"))
    assert label["interval_days"] == 0
    label = validate_annotation(_label(last_unharvested="2017-12-30", first_harvested="2018-01-02"))
    assert label["interval_days"] == 3


def test_save_never_overwrites_and_export_retains_provenance(tmp_path):
    store = AnnotationStore(tmp_path / "labels")
    first = store.save(_label())
    second = store.save({**first, "harvest_date": "2018-09-02"})
    assert first["id"] != second["id"]
    assert second["supersedes"] == first["id"]
    assert len(store.list("testfarm", "AG_1000", 2018)) == 2
    assert store.list(year=2019) == []
    assert json.loads((store.root / f"{first['id']}.json").read_text(encoding="utf-8"))["harvest_date"] is None
    destination = store.export_csv()
    with destination.open(encoding="utf-8-sig", newline="") as handle:
        records = list(csv.DictReader(handle))
    assert len(records) == 2
    assert json.loads(records[0]["provenance"])["dataset"] == "PhenoCam network"
    with pytest.raises(FileExistsError):
        store.export_csv(destination)


def test_supplied_id_cannot_escape_store(tmp_path):
    store = AnnotationStore(tmp_path / "labels")
    saved = store.save(_label(id="../../outside"))
    assert len(saved["id"]) == 32
    assert saved["supersedes"] == "../../outside"
    assert not (tmp_path / "outside.json").exists()
