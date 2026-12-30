"""First-bare reference-date workflow with real local, hashed JPEG evidence."""
import json
from pathlib import Path

import pytest
from PIL import Image

from phenocam_grits.cli import main
from phenocam_grits.downloads import atomic_json, sha256
from phenocam_grits.pipeline import Pipeline
from phenocam_grits.reviews import METHOD, PAPER_DOI


class OfflineClient:
    def __getattr__(self, name):
        raise AssertionError(f"Protocol tests must never call an upstream API: {name}")


@pytest.fixture
def pipeline(tmp_path):
    instance = Pipeline(tmp_path / "data", client=OfflineClient())
    yield instance
    instance.executor.shutdown(wait=True)


def image_name(day, hour="120000"):
    return f"farm_2018_09_{day:02d}_{hour}.jpg"


def images(pipeline, days=(1, 2, 3), source="network"):
    folder = pipeline.root / source / "farm"
    folder.mkdir(parents=True, exist_ok=True)
    entries = {}
    for day in days:
        name = image_name(day)
        path = folder / name
        Image.new("RGB", (4, 4), (20 * day, 90, 40)).save(path)
        entries[name] = {
            "filename": name, "path": str(path), "sha256": sha256(path), "source": source,
            "url": f"https://phenocam.nau.edu/data/archive/farm/2018/09/{name}",
        }
    atomic_json(folder / "manifest.json", {"files": entries, "images": {}})
    return entries


def review(pipeline, day, state, **overrides):
    payload = {"site": "farm", "roi": "AG_1000", "source": "network", "season_id": "season_1",
               "filename": image_name(day), "state": state, "reviewer": "observer-a", **overrides}
    return pipeline.save_review(payload)["review"]


def label(**overrides):
    return {"site": "farm", "source": "network", "roi": "AG_1000", "crop": "maize", "year": 2018,
            "season_id": "season_1", "last_unharvested": "2018-09-01", "first_harvested": "2018-09-03",
            "before_image": image_name(1), "after_image": image_name(3), "status": "confirmed",
            "confidence": "medium", "reference_method": METHOD, "reference_date": "2018-09-03",
            "crop_identity_confirmed": True, "reviewer": "observer-a", **overrides}


def completed_reviews(pipeline, middle_state="standing_crop"):
    images(pipeline)
    return [review(pipeline, 1, "standing_crop"), review(pipeline, 2, middle_state),
            review(pipeline, 3, "post_harvest_bare")]


def test_confirmed_first_bare_reference_preserves_daily_reviews_without_inventing_exact_event(pipeline):
    reviews = completed_reviews(pipeline)
    saved = pipeline.save_label(label())
    assert saved["reference_date"] == "2018-09-03" and saved["reference_doy"] == 246
    assert saved["harvest_date"] is None
    assert saved["interval_days"] == 2
    assert saved["label_role"] == "validation_only"
    assert saved["reference_paper_doi"] == PAPER_DOI
    assert saved["sample_id"] == "farm:AG_1000:2018:season_1"
    assert saved["reference_quality"] == "daily_evidence_complete"
    assert saved["reference_quality_issues"] == []
    assert set(saved["provenance"]["review_ids"]) == {row["id"] for row in reviews}
    audit = saved["provenance"]["daily_review_audit"]
    assert audit["reviewed_days"] == 3 and audit["first_bare_date"] == "2018-09-03"
    assert audit["scope"] == "downloaded_images_only"
    assert saved["spatial_alignment_status"] == "not_verified_by_this_tool"


@pytest.mark.parametrize("middle_case,expected", [
    ("not_downloaded", "未下载"), ("unreviewed", "未判读"), ("unclear", "不可判读"),
])
def test_daily_gaps_or_unusable_days_cannot_be_confirmed(pipeline, middle_case, expected):
    images(pipeline, (1, 3) if middle_case == "not_downloaded" else (1, 2, 3))
    review(pipeline, 1, "standing_crop")
    review(pipeline, 3, "post_harvest_bare")
    if middle_case == "unclear":
        review(pipeline, 2, "unclear")
    with pytest.raises(ValueError, match=expected):
        pipeline.save_label(label())
    assert pipeline.annotations.list() == []


def test_earlier_bare_observation_prevents_later_date_being_called_first(pipeline):
    completed_reviews(pipeline, middle_state="post_harvest_bare")
    with pytest.raises(ValueError, match="更早证据"):
        pipeline.save_label(label())
    saved = pipeline.save_label(label(first_harvested="2018-09-02", reference_date="2018-09-02", after_image=image_name(2)))
    assert saved["reference_date"] == "2018-09-02"


def test_actual_middle_file_change_invalidates_continuity_even_if_manifest_is_unchanged(pipeline):
    completed_reviews(pipeline)
    path = pipeline.root / "network" / "farm" / image_name(2)
    Image.new("RGB", (4, 4), (250, 10, 10)).save(path)
    with pytest.raises(ValueError, match="影像已变更"):
        pipeline.save_label(label())
    assert pipeline.annotations.list() == []


@pytest.mark.parametrize("changes", [
    {"roi": "AG_2000"}, {"season_id": "season_2"}, {"source": "ornl_v2"},
])
def test_reviews_from_another_roi_season_or_source_cannot_confirm_label(pipeline, changes):
    completed_reviews(pipeline)
    if changes.get("source"):
        images(pipeline, source=changes["source"])
    with pytest.raises(ValueError, match="边界影像"):
        pipeline.save_label(label(**changes))


@pytest.mark.parametrize("changes", [
    {"crop_identity_confirmed": False}, {"crop_identity_confirmed": "true"},
    {"reviewer": " "}, {"reference_date": None},
])
def test_confirmation_requires_human_reviewer_annual_identity_and_reference_date(pipeline, changes):
    completed_reviews(pipeline)
    with pytest.raises(ValueError, match="判读者和已核实"):
        pipeline.save_label(label(**changes))


@pytest.mark.parametrize("reviewer", [True, {"name": "unverified"}])
def test_first_bare_reviewer_must_be_text(pipeline, reviewer):
    completed_reviews(pipeline)
    with pytest.raises(ValueError, match="判读者必须为文本"):
        pipeline.save_label(label(reviewer=reviewer))
    assert pipeline.annotations.list() == []


@pytest.mark.parametrize("reference_date", ["2018-09-02", "2018-09-04", "2019-09-03"])
def test_reference_date_must_equal_first_postharvest_image_local_date(pipeline, reference_date):
    completed_reviews(pipeline)
    with pytest.raises(ValueError, match="首次收后证据"):
        pipeline.save_label(label(reference_date=reference_date))


@pytest.mark.parametrize("boundary,state", [(1, "harvest_in_progress"), (3, "standing_crop")])
def test_boundary_states_must_show_standing_crop_then_postharvest_bare(pipeline, boundary, state):
    completed_reviews(pipeline)
    review(pipeline, boundary, state)
    with pytest.raises(ValueError, match="边界影像"):
        pipeline.save_label(label())


def test_same_clock_tick_preserves_last_review_across_reload(pipeline, monkeypatch):
    from types import SimpleNamespace
    from uuid import UUID

    from phenocam_grits import reviews

    day = "2018-09-03"
    files = images(pipeline, (3,))
    # A coarse system clock can return the same UTC time for successive saves.
    monkeypatch.setattr(reviews, "utc_now", lambda: day + "T12:00:00+00:00")
    ids = iter([UUID(int=2), UUID(int=1)])
    monkeypatch.setattr(reviews, "uuid", SimpleNamespace(uuid4=lambda: next(ids)))
    earlier = review(pipeline, 3, "post_harvest_bare")
    later = review(pipeline, 3, "standing_crop")

    store = reviews.ReviewStore(pipeline.reviews.root)
    scope = {"site": "farm", "roi": "AG_1000"}
    assert store.list(**scope) == [later]
    assert store.list(**scope, latest=False) == [earlier, later]
    audit = reviews.audit_reviews(list(files.values()), [later, earlier], day, day)
    assert audit["valid_review_ids"] == [later["id"]]

    # Historical reviews lack a tie-breaker and keep their previous UUID order.
    for entry in (earlier, later):
        del entry["save_tick_ns"]
    audit = reviews.audit_reviews(list(files.values()), [earlier, later], day, day)
    assert audit["valid_review_ids"] == [earlier["id"]]
def test_uncertain_proposal_keeps_quality_issues_without_promoting_it_to_truth(pipeline):
    images(pipeline, (1, 3))
    review(pipeline, 1, "standing_crop")
    review(pipeline, 3, "post_harvest_bare")
    saved = pipeline.save_label(label(status="uncertain", confidence="uncertain", crop_identity_confirmed=False))
    assert saved["status"] == "uncertain" and saved["reference_quality"] == "needs_review"
    assert any("未下载" in issue for issue in saved["reference_quality_issues"])
    assert saved["provenance"]["daily_review_audit"]["missing_days"] == ["2018-09-02"]
    assert saved["crop_identity_confirmed"] is False and saved["harvest_date"] is None


def test_saving_a_review_checks_actual_jpeg_hash(pipeline):
    entries = images(pipeline)
    Image.new("RGB", (4, 4), (255, 255, 255)).save(entries[image_name(1)]["path"])
    with pytest.raises(ValueError, match="校验记录"):
        review(pipeline, 1, "standing_crop")
    assert pipeline.reviews.list(site="farm", roi="AG_1000") == []


def test_protocol_and_legacy_labels_remain_append_only(pipeline):
    completed_reviews(pipeline)
    legacy = pipeline.save_label(label(reference_method="visual_interval"))
    legacy_path = pipeline.annotations.root / f"{legacy['id']}.json"
    old_bytes = legacy_path.read_bytes()
    first = pipeline.save_label(label())
    first_path = pipeline.annotations.root / f"{first['id']}.json"
    first_bytes = first_path.read_bytes()
    revised = pipeline.save_label({**first, "notes": "Second reviewer checked the evidence."})
    assert revised["id"] != first["id"] and revised["supersedes"] == first["id"]
    assert legacy_path.read_bytes() == old_bytes and first_path.read_bytes() == first_bytes
    assert len(pipeline.annotations.list()) == 3
    assert json.loads(old_bytes)["reference_method"] == "visual_interval"


def test_orphan_earlier_bare_review_does_not_override_available_daily_evidence(pipeline):
    completed_reviews(pipeline)
    folder = pipeline.root / "network" / "farm"
    name = image_name(2, "090000")
    path = folder / name
    Image.new("RGB", (4, 4), (120, 110, 60)).save(path)
    manifest_path = folder / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][name] = {"filename": name, "path": str(path), "sha256": sha256(path), "source": "network"}
    atomic_json(manifest_path, manifest)
    orphan = review(pipeline, 2, "post_harvest_bare", filename=name)
    path.unlink()  # This test owns this exact disposable JPEG; no production files.
    saved = pipeline.save_label(label())
    assert saved["reference_date"] == "2018-09-03"
    assert saved["reference_quality"] == "daily_evidence_complete"
    assert orphan["id"] not in saved["provenance"]["review_ids"]


def test_cli_review_and_audit_check_current_image_bytes(pipeline, tmp_path, capsys):
    files = images(pipeline, days=(1, 2))
    record = {"site": "farm", "roi": "AG_1000", "source": "network", "season_id": "season_1",
              "filename": image_name(1), "state": "standing_crop", "reviewer": "observer-a"}
    path = tmp_path / "review.json"
    path.write_text(json.dumps(record), encoding="utf-8-sig")
    root = ["--data-root", str(pipeline.root)]
    main(root + ["review", str(path)])
    saved = json.loads(capsys.readouterr().out)["review"]
    assert "reviewer" not in saved and "notes" not in saved and "image_url" not in saved
    args = root + ["audit", "--site", "farm", "--roi", "AG_1000", "--start-date", "2018-09-01",
                   "--end-date", "2018-09-03"]
    main(args)
    report = json.loads(capsys.readouterr().out)
    assert "reviews" not in report
    audit = report["review_audit"]
    assert audit["valid_review_ids"] == [saved["id"]]
    assert audit["missing_days"] == ["2018-09-03"]
    assert audit["unreviewed_days"] == ["2018-09-02"]
    Image.new("RGB", (4, 4), (20, 80, 30)).save(files[image_name(1)]["path"])
    main(args)
    audit = json.loads(capsys.readouterr().out)["review_audit"]
    assert audit["valid_review_ids"] == []
    assert audit["stale_review_images"] == [image_name(1)]
