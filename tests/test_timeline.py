"""Coverage is a count of station dates, not a count of observations across ROIs."""
import csv
import json
from pathlib import Path

import pytest

from phenocam_grits.cli import main
from phenocam_grits.downloads import atomic_json, sha256
from phenocam_grits.pipeline import Pipeline
from phenocam_grits.timeline import export_timeline, station_timeline


WINDOW = dict(site="farm", source="network", start_date="2019-12-31", end_date="2021-02-03")


def add_table(root, roi, rows, source="network", suffix="1day", kind="gcc_1day"):
    folder = root / source / "farm"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"farm_{roi}_{suffix}.csv"
    path.write_text("# daily table\ndate,gcc_90,image_count,snow_flag,midday_filename\n" + rows,
                    encoding="utf-8")
    manifest = folder / "manifest.json"
    data = (json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists()
            else {"files": {}, "images": {}, "schema_version": 2})
    data["files"][path.name] = {"filename": path.name, "path": path.name, "source": source,
                                "kind": kind, "roi_id": roi, "sha256": sha256(path)}
    atomic_json(manifest, data)
    return path


@pytest.fixture
def station(tmp_path):
    app = Pipeline(tmp_path / "store")
    add_table(app.root, "AG_1000", "2019-12-30,0.3,2,0,\n2019-12-31,0.4,2,0,farm_2019_12_31_120000.jpg\n"
              "2021-01-01,NA,0,0,\n2021-01-02,0.7,3,1,\n2021-02-03,0.5,5,0,\n2021-02-04,0.6,5,0,\n")
    add_table(app.root, "AG_2000", "2019-12-31,0.3,1,0,\n2021-01-01,0.2,4,0,\n")
    add_table(app.root, "AG_3000", "2019-12-31,0.6,2,0,\n")
    add_table(app.root, "AG_4000", "2020-01-01,0.3,1,0,\n", suffix="3day", kind="gcc_3day")
    add_table(app.root, "AG_1000", "2020-02-29,0.8,1,0,\n", source="ornl_v3")
    yield app
    app.executor.shutdown()


def test_export_three_overlapping_rois_gaps_qc_and_repeated_runs(station, capsys):
    main(["--data-root", str(station.root), "timeline", "--site", "farm",
          "--start-date", WINDOW["start_date"], "--end-date", WINDOW["end_date"]])
    data = json.loads(capsys.readouterr().out)
    out = Path(data["directory"])
    assert (data["table_rows"], data["usable_roi_days"], data["site_days"], data["overlap_days"]) == (7, 5, 3, 1)
    assert len(data["inputs"]) == 3
    report = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert report["inputs"] == data["inputs"]
    assert all(row["sha256"] == sha256(station.root / "network" / "farm" / row["filename"])
               for row in report["inputs"])
    assert "directory" not in report
    with (out / "coverage.csv").open(encoding="utf-8-sig", newline="") as f:
        first, gap, last = csv.DictReader(f)
    assert (first["m11"], first["m12"], first["overlap_days"]) == ("", "1", "1")
    assert (gap["year"], gap["site_days"], gap["m12"]) == ("2020", "0", "0")
    assert (last["m01"], last["m02"], last["m03"]) == ("1", "1", "")
    with (out / "daily.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 7
    assert [r["gcc_90"] for r in rows[:3]] == ["0.4", "0.3", "0.6"]
    assert rows[0]["midday_filename"] == "farm_2019_12_31_120000.jpg"
    assert rows[3]["gcc_90"] == "" and rows[3]["quality_flags"] == "no_images|missing_gcc_90"
    assert (rows[5]["qc_usable"], rows[5]["quality_flags"]) == ("False", "snow_flag")
    again = export_timeline(station, WINDOW)
    assert Path(again["directory"]) != out
    assert (Path(again["directory"]) / "daily.csv").read_bytes() == (out / "daily.csv").read_bytes()


def test_optional_smoothing_keeps_rois_separate_and_missing_days_empty(station):
    add_table(station.root, "DB_1000", "2019-12-31,0.1,2,0,\n2020-01-01,0.9,2,1,\n2020-01-02,0.3,2,0,\n")
    daily = station_timeline(station, WINDOW, include_smooth=True)["daily"]
    assert [r["gcc_smooth"] for r in daily if r["roi"] == "DB_1000"] == [0.2, None, 0.2]
    assert [r["gcc_smooth"] for r in daily if r["roi"] == "AG_1000"] == [0.4, None, None, 0.5]
    assert all("gcc_smooth" not in r for r in station_timeline(station, WINDOW)["daily"])


def test_filter_roi_source_and_empty_period(station):
    one = station_timeline(station, dict(WINDOW, roi="AG_1000"))
    assert one["usable_roi_days"] == one["site_days"] == 2 and one["overlap_days"] == 0
    archive = station_timeline(station, dict(WINDOW, source="ornl_v3"))
    assert archive["daily"][0]["date"] == "2020-02-29" and archive["site_days"] == 1
    empty = export_timeline(station, dict(WINDOW, start_date="2020-01-01", end_date="2020-12-31"))
    assert empty["status"] == "empty" and empty["table_rows"] == 0
    assert len((Path(empty["directory"]) / "daily.csv").read_text(encoding="utf-8-sig").splitlines()) == 1
    flagged = station_timeline(station, dict(WINDOW, start_date="2021-01-02", end_date="2021-01-02"))
    assert flagged["status"] == "empty" and flagged["table_rows"] == 1


@pytest.mark.parametrize("problem", ["tamper", "duplicate_date", "duplicate_file", "missing", "unknown_roi"])
def test_invalid_sources_stop_before_export(station, problem):
    params = WINDOW.copy()
    path = station.root / "network" / "farm" / "farm_AG_1000_1day.csv"
    if problem == "tamper":
        path.write_bytes(path.read_bytes() + b"\n")
    elif problem == "duplicate_date":
        add_table(station.root, "AG_1000", "2020-01-01,0.3,2,0,\n2020-01-01,0.4,1,0,\n")
    elif problem == "duplicate_file":
        add_table(station.root, "AG_1000", "2020-01-01,0.3,2,0,\n", suffix="other")
    elif problem == "missing":
        path.unlink()
    else:
        params["roi"] = "AG_9999"
    with pytest.raises(ValueError, match="daily"):
        export_timeline(station, params)
    assert not (station.root / "exports").exists()


def test_process_chooses_active_roi_and_refuses_ambiguous_exports(station):
    period = dict(WINDOW, start_date="2021-02-03")
    assert station.local(period)["roi"] == "AG_1000"
    period.update(start_date="2021-01-01", end_date="2021-01-01")
    run = station.process(period)["export"]
    assert run["roi"] == "AG_2000" and run["usable_rows"] == 1
    with pytest.raises(ValueError, match="--roi"):
        station.process(WINDOW)
    pinned = station.process(dict(period, roi="AG_1000"))["export"]
    assert pinned["rows"] == 1 and pinned["usable_rows"] == 0 and pinned["status"] == "empty"


def test_long_series_is_independent_of_photo_audit(station):
    window = dict(WINDOW, roi="AG_1000", start_date="2000-01-01")
    assert station.process(window)["export"]["rows"] == 5
    local = station.local(window)
    assert len(local["series"]) == 5 and local["review_audit"] is None
    assert local["warnings"]
    with pytest.raises(ValueError, match="10"):
        station.list_reviews(window)


def test_daily_qc_availability_distinguishes_zero_from_unknown(station):
    add_table(station.root, "AG_5000", "2020-02-28,0.5,2,NA,\n2020-02-29,0.6,3,0,\n")
    data = station_timeline(station, dict(WINDOW, roi="AG_5000"))
    assert data["site_days"] == 2
    assert data["inputs"][0]["qc_values"]["snow_flag"] == 1
    assert data["inputs"][0]["qc_values"]["outlierflag_gcc_90"] == 0
    assert [r["snow_flag"] for r in data["daily"]] == [None, 0]


@pytest.mark.parametrize("duplicate", ["date", "table"])
def test_process_rejects_ambiguous_daily_inputs_without_export(station, duplicate):
    suffix = "1day" if duplicate == "date" else "other"
    add_table(station.root, "AG_1000", "2019-12-31,0.4,1,0,\n" * 2, suffix=suffix)
    with pytest.raises(ValueError, match="Duplicate daily|多份"):
        station.process(dict(WINDOW, roi="AG_1000"))
    assert not (station.root / "exports").exists()


def test_browsing_rejects_changed_daily_values(station):
    path = station.root / "network" / "farm" / "farm_AG_1000_1day.csv"
    path.write_text("date,gcc_90\n2021-01-01,0.99\n", encoding="utf-8")
    with pytest.raises(ValueError, match="校验"):
        station.local(dict(WINDOW, roi="AG_1000"))
