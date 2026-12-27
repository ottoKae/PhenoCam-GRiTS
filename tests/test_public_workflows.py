"""Check the public workflows without credentials, user data or remote services."""
import csv
import json
from pathlib import Path
import shutil

import pytest

from phenocam_grits import cli
from phenocam_grits.client import DiscoveryError, PhenoCamClient
from phenocam_grits.downloads import atomic_json, sha256
from phenocam_grits.pipeline import Pipeline


@pytest.fixture
def app(tmp_path):
    instance = Pipeline(tmp_path / "archive")
    yield instance
    instance.executor.shutdown(wait=True)


def make_table(app, version=1):
    base = app.root / "network" / "farm"
    file = base / "raw" / "farm_AG_1000_1day.csv"
    file.parent.mkdir(parents=True)
    file.write_text("date,gcc_90\n2018-09-01,0.42\n2018-09-03,0.3\n", encoding="utf-8")
    receipt = {"filename": file.name, "kind": "gcc_1day", "roi_id": "AG_1000", "source": "network",
               "path": str(file) if version == 1 else "raw/" + file.name, "sha256": sha256(file)}
    atomic_json(base / "manifest.json", {"schema_version": version, "files": {file.name: receipt}, "images": {}})
    return file


def params(**updates):
    return {"site": "farm", "roi": "AG_1000", "source": "network", "start_date": "2018-09-01",
            "end_date": "2018-09-03", **updates}


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("keep_original", [True, False])
def test_relocated_site_uses_copy_when_original_still_exists_or_is_gone(app, tmp_path, version, keep_original):
    make_table(app, version)
    target = tmp_path / "new location 田间"
    if keep_original:
        shutil.copytree(app.root, target)
    else:
        app.root.rename(target)
    moved = Pipeline(target)
    try:
        manifest = target / "network/farm/manifest.json"
        initial = manifest.read_bytes()
        data = moved.local(params())
        assert len(data["series"]) == 2
        assert Path(data["series_file"]["path"]).is_relative_to(target)
        assert moved.local_sites() == [{"source": "network", "site": "farm"}]
        assert moved.migrate("network", "farm")["verified"] == 1
        assert manifest.read_bytes() == initial
        migration = moved.migrate("network", "farm", apply=True)
        assert migration["applied"] == (version == 1)
        if version == 1:
            assert (manifest.parent / migration["backup"]).read_bytes() == initial
        assert json.loads(manifest.read_text())["schema_version"] == 2
        assert all(not Path(r["path"]).is_absolute() for r in json.loads(manifest.read_text())["files"].values())
        assert not moved.migrate("network", "farm", apply=True)["applied"]
        assert len(moved.local(params())["series"]) == 2
    finally:
        moved.executor.shutdown(wait=True)


def test_old_manifest_requires_matching_hash_after_move(app, tmp_path):
    original = make_table(app)
    other = tmp_path / "copy"
    shutil.copytree(app.root, other)
    (other / original.relative_to(app.root)).write_bytes(b"different")
    moved = Pipeline(other)
    try:
        with pytest.raises(ValueError, match="SHA-256"):
            moved.local(params())
        with pytest.raises(ValueError, match="SHA-256"):
            moved.migrate("network", "farm", apply=True)
        assert not list(other.rglob("*.bak"))
    finally:
        moved.executor.shutdown(wait=True)


@pytest.mark.parametrize("change", [{"source": "ornl_v3"}, {"path": "../other/farm_AG_1000_1day.csv"},
                                    {"filename": "other.csv"}, {"path": "images/random.csv"}])
def test_manifest_rejects_wrong_identity_or_location(app, change):
    file = make_table(app)
    f = file.parent.parent / "manifest.json"
    data = json.loads(f.read_text())
    data["files"][file.name].update(change)
    atomic_json(f, data)
    with pytest.raises(ValueError):
        app.local(params())


def test_empty_window_cannot_reuse_an_older_csv(app):
    make_table(app)
    app.local(params())
    assert not (app.root / "exports").exists()
    runs = [app.process(p)["export"] for p in (
        params(), params(start_date="2018-09-02", end_date="2018-09-02"),
        params(start_date="2018-09-03"), params())]
    assert len({x["directory"] for x in runs}) == len(runs)
    assert [r["status"] for r in runs] == ["ok", "empty", "ok", "ok"]
    for run, expected in zip(runs, (2, 0, 1, 2)):
        folder = Path(run["directory"])
        with (folder / "greenness.csv").open(encoding="utf-8-sig") as f:
            assert len(list(csv.DictReader(f))) == expected
        meta = json.loads((folder / "run.json").read_text())
        assert meta["input_sha256"] == run["input_sha256"]
        assert meta["rows"] == expected
        assert meta["start_date"] in str(folder)
    assert not (app.root / "exports/network/farm/AG_1000/greenness.csv").exists()


def test_process_rejects_unverified_csv(app):
    f = make_table(app)
    f.write_text("date,gcc_90\n2018-09-01,0.99\n")
    with pytest.raises(ValueError, match="校验"):
        app.process(params())


def test_share_export_includes_only_intended_values_and_scope(app):
    rec = {"site": "farm", "roi": "AG_1000", "source": "network", "crop": "小麦", "year": 2018,
           "reviewer": "private-id", "notes": "private-note", "other": {"secret": "local-only"},
           "before_image": "https://example.org/farm_2018_09_01_100000.jpg?private-token",
           "provenance": {"path": str(app.root)}, "field_roi_id": "private-plot"}
    app.annotations.save(rec)
    app.annotations.save({**rec, "source": "ornl_v3"})
    app.annotations.save({**rec, "site": "different"})
    result = app.annotations.export_csv(share=True, site="farm", source="network", roi="AG_1000")
    text = result.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 1 and rows[0]["crop"] == "小麦"
    assert rows[0]["before_image"] == "farm_2018_09_01_100000.jpg"
    assert not any(s in text for s in ("private", "local-only", "provenance", "reviewer", "notes", "example.org"))
    assert "private-note" in app.annotations.export_csv().read_text(encoding="utf-8-sig")


def test_cli_defaults_and_private_opt_in(app, monkeypatch, capsys):
    monkeypatch.delenv("PHENOCAM_DATA_ROOT", raising=False)
    assert Path(cli.default_data_root()) == Path.home() / "phenocam-grits-data"
    monkeypatch.setenv("PHENOCAM_DATA_ROOT", str(app.root))
    app.annotations.save({"site": "farm", "roi": "AG_1000", "crop": "unknown", "year": 2018, "notes": "local-only"})
    for args, private in [([], False), (["--private"], True)]:
        cli.main(["export-labels", *args])
        path = Path(capsys.readouterr().out.strip())
        assert path.is_relative_to(app.root)
        assert ("local-only" in path.read_text(encoding="utf-8-sig")) == private


def test_stale_station_catalog_is_labelled_with_original_date(app, monkeypatch):
    client = app.client
    url = "https://phenocam.nau.edu/api/cameras/"
    from hashlib import sha256 as digest
    cache = client.cache_dir / (digest(json.dumps([url, {"limit": 1000}], sort_keys=True).encode()).hexdigest() + ".json")
    atomic_json(cache, {"data": [{"Sitename": "farm"}], "fetched_unix": 1514764800})
    def unavailable(*args, **kwargs):
        raise DiscoveryError("HTTP 503")
    monkeypatch.setattr(client, "_request", unavailable)
    previous = cache.read_bytes()
    result = app.catalog(refresh=True)
    assert result["stale"] and result["fetched_at"].startswith("2018-01-01")
    assert result["sites"][0]["site"] == "farm" and "503" in result["warning"]
    assert cache.read_bytes() == previous
    atomic_json(cache, {"data": {"results": [{"Sitename": "farm"}], "next": url + "?page=2"}, "fetched_unix": 1})
    with pytest.raises(DiscoveryError, match="503"):
        app.catalog()


def test_unauthenticated_login_never_claims_success(monkeypatch, capsys):
    import sys
    from types import SimpleNamespace
    fake = SimpleNamespace(login=lambda **kwargs: SimpleNamespace(authenticated=False))
    monkeypatch.setitem(sys.modules, "earthaccess", fake)
    with pytest.raises(SystemExit) as ex:
        cli.main(["login"])
    assert ex.value.code == 1
    assert "未通过" in capsys.readouterr().err


def test_process_cli_summary_omits_private_records(app, capsys):
    make_table(app)
    app.annotations.save({"site": "farm", "roi": "AG_1000", "year": 2018, "crop": "wheat",
                          "reviewer": "local-reader", "notes": "private-field-note"})
    cli.main(["--data-root", str(app.root), "process", "--site", "farm", "--roi", "AG_1000",
              "--start-date", "2018-09-01", "--end-date", "2018-09-03"])
    text = capsys.readouterr().out
    report = json.loads(text)
    assert report["export"]["rows"] == 2 and report["export"]["usable_rows"] == 2
    assert not {"labels", "reviews", "files", "data_root", "series"} & report.keys()
    assert "local-reader" not in text and "private-field-note" not in text


def test_process_requires_a_download_checksum(app):
    file = make_table(app)
    path = file.parent.parent / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["files"][file.name]["sha256"]
    atomic_json(path, data)
    with pytest.raises(ValueError, match="校验"):
        app.process(params())
    assert not (app.root / "exports").exists()

def test_cli_annotate_omits_free_text_and_keeps_local_record(app, tmp_path, capsys):
    path = tmp_path / "label.json"
    path.write_text(json.dumps({"site": "farm", "roi": "AG_1000", "year": 2018, "crop": "maize",
                                "reviewer": "local-reader", "notes": "private-field-note"}), encoding="utf-8")
    cli.main(["--data-root", str(app.root), "annotate", str(path)])
    report = json.loads(capsys.readouterr().out)
    assert report["id"] == app.annotations.list()[0]["id"]
    assert not {"reviewer", "notes", "provenance"} & report.keys()
    assert app.annotations.list()[0]["notes"] == "private-field-note"
