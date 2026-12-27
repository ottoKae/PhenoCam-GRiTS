"""Human-review history and local daily evidence boundary regressions."""
import json

import pytest

from phenocam_grits.reviews import ReviewStore, audit_reviews


def image(day, hour="120000", digest="a" * 64):
    return {"filename": f"farm_2018_09_{day:02d}_{hour}.jpg", "sha256": digest,
            "url": f"https://phenocam.nau.edu/data/archive/farm/2018/09/farm_2018_09_{day:02d}_{hour}.jpg"}


def record(**overrides):
    return {"site": "farm", "roi": "AG_1000", "source": "network",
            "season_id": "season_1", "state": "standing_crop",
            "reviewer": "reviewer-1", "notes": "Visible crop rows.", **overrides}


def review(frame, state="standing_crop", order=1):
    stamp = frame["filename"].removeprefix("farm_").removesuffix(".jpg")
    date_text = stamp[:10].replace("_", "-")
    time_text = stamp[11:]
    return {"filename": frame["filename"], "image_sha256": frame["sha256"],
            "state": state, "date": date_text,
            "timestamp": f"{date_text}T{time_text[:2]}:{time_text[2:4]}:{time_text[4:]}",
            "created_at": f"2026-10-24T00:00:{order:02d}+00:00", "id": str(order)}


def test_review_revisions_preserve_history_and_latest_same_frame_correction(tmp_path, monkeypatch):
    clock = iter(["2026-10-24T00:00:01+00:00", "2026-10-24T00:00:02+00:00"])
    monkeypatch.setattr("phenocam_grits.reviews.utc_now", lambda: next(clock))
    store = ReviewStore(tmp_path / "reviews")
    first = store.save(record(), image(1))
    first_path = store.root / f"{first['id']}.json"
    original_bytes = first_path.read_bytes()
    second = store.save(record(id=first["id"], state="unclear", notes="Cloud obscures crop."), image(1))
    assert first["id"] != second["id"]
    assert first_path.read_bytes() == original_bytes
    assert json.loads(original_bytes)["state"] == "standing_crop"
    assert len(store.list(site="farm", roi="AG_1000", latest=False)) == 2
    latest = store.list(site="farm", roi="AG_1000")
    assert len(latest) == 1 and latest[0]["state"] == "unclear"
    assert latest[0]["origin"] == "human_visual_review"
    assert latest[0]["timestamp"] == "2018-09-01T12:00:00"


def test_reviews_are_isolated_by_roi_source_season_and_date(tmp_path):
    store = ReviewStore(tmp_path / "reviews")
    store.save(record(state="standing_crop"), image(1))
    store.save(record(roi="AG_2000", state="post_harvest_bare"), image(1))
    store.save(record(source="ornl_v2", state="unclear"), image(1))
    store.save(record(season_id="season_2", state="harvest_in_progress"), image(1))
    store.save(record(state="post_harvest_bare"), image(3))
    records = store.list(site="farm", roi="AG_1000", start_date="2018-09-01", end_date="2018-09-01")
    assert len(records) == 1 and records[0]["state"] == "standing_crop"
    assert store.list(site="farm", roi="AG_2000")[0]["state"] == "post_harvest_bare"
    assert store.list(site="farm", roi="AG_1000", source="ornl_v2")[0]["state"] == "unclear"
    assert store.list(site="farm", roi="AG_1000", season_id="season_2")[0]["state"] == "harvest_in_progress"
    assert store.list(site="other", roi="AG_1000") == []


@pytest.mark.parametrize("changes", [
    {"reviewer": " "}, {"reviewer": 123}, {"state": "harvest_predicted"},
    {"notes": []}, {"site": "../farm"}, {"roi": "AG/1000"}, {"season_id": "../season"},
])
def test_invalid_reviews_do_not_leave_saved_artifacts(tmp_path, changes):
    store = ReviewStore(tmp_path / "reviews")
    with pytest.raises(ValueError):
        store.save(record(**changes), image(1))
    assert list(store.root.glob("*.json")) == []


def test_review_needs_identifiable_camera_timestamp(tmp_path):
    store = ReviewStore(tmp_path / "reviews")
    with pytest.raises(ValueError, match="时间戳"):
        store.save(record(), {"filename": "unknown.jpg", "sha256": "a" * 64})


def test_audit_separates_local_missing_unreviewed_unclear_partial_and_complete():
    frames = [image(2), image(3), image(4), image(4, "130000"), image(5)]
    reviews = [review(frames[1], "unclear"), review(frames[2]), review(frames[4], "post_harvest_bare")]
    audit = audit_reviews(frames, reviews, "2018-09-01", "2018-09-05")
    assert [day["status"] for day in audit["days"]] == [
        "not_downloaded", "unreviewed", "unclear", "partially_reviewed", "reviewed",
    ]
    assert audit["missing_days"] == ["2018-09-01"]
    assert audit["unreviewed_days"] == ["2018-09-02"]
    assert audit["unclear_days"] == ["2018-09-03"]
    assert audit["partially_reviewed_days"] == ["2018-09-04"]
    assert audit["scope"] == "downloaded_images_only"
    assert audit["first_bare_date"] == "2018-09-05"
    assert audit["reviewed_days"] == 2  # usable dates, including a partially reviewed date
    assert "不表示相机当日无影像" in audit["notice"]


def test_changed_image_hash_invalidates_old_judgment_and_first_bare_claim():
    original = image(1)
    changed = image(1, digest="b" * 64)
    audit = audit_reviews([changed], [review(original, "post_harvest_bare")], "2018-09-01", "2018-09-01")
    assert audit["stale_review_images"] == [changed["filename"]]
    assert audit["unreviewed_days"] == ["2018-09-01"]
    assert audit["first_bare_date"] is None
    assert audit["days"][0]["states"] == []


def test_current_revision_controls_audit_instead_of_older_bare_interpretation():
    frame = image(1)
    rows = [review(frame, "unclear", order=2), review(frame, "post_harvest_bare", order=1)]
    audit = audit_reviews([frame], rows, "2018-09-01", "2018-09-01")
    assert audit["unclear_days"] == ["2018-09-01"]
    assert audit["first_bare_date"] is None


def test_first_bare_is_earliest_camera_timestamp_inside_requested_window_only():
    frames = [image(1), image(2, "140000"), image(2, "110000"), image(3)]
    rows = [review(frame, "post_harvest_bare", order=i + 1) for i, frame in enumerate(frames)]
    audit = audit_reviews(frames, rows, "2018-09-02", "2018-09-03")
    assert audit["first_bare_date"] == "2018-09-02"
    assert audit["first_bare_filename"] == image(2, "110000")["filename"]
    assert audit["total_days"] == 2
    assert "当前窗口" in audit["notice"]


def test_orphan_review_without_local_image_cannot_count_as_audited_evidence():
    audit = audit_reviews([], [review(image(1), "post_harvest_bare")], "2018-09-01", "2018-09-01")
    assert audit["missing_days"] == ["2018-09-01"]
    assert audit["reviewed_days"] == 0 and audit["first_bare_date"] is None


@pytest.mark.parametrize("start,end", [("2018-09-03", "2018-09-01"), ("2000-01-01", "2023-12-31")])
def test_audit_rejects_reverse_or_unbounded_calendar_ranges(start, end):
    with pytest.raises(ValueError):
        audit_reviews([], [], start, end)
