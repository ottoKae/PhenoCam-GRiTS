"""Human image-state reviews and local daily evidence completeness.

No image classifier is run here. Missing local files are NOT proof that the
camera did not acquire an image. Reviews identify an image, ROI and crop season.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
from time import perf_counter_ns
import uuid

from .downloads import atomic_json, image_timestamp, safe_name, utc_now


MAX_AUDIT_SPAN_DAYS = 3660
REVIEW_STATES = {"standing_crop", "harvest_in_progress", "post_harvest_bare", "unclear"}
METHOD = "xu_zhu_2026_first_bare"
PAPER_DOI = "10.1016/j.rse.2026.115649"


def _review_order(row):
    # UUIDs carry no chronology. Use the high-resolution local timer only for tied UTC
    # timestamps, retaining the old ID fallback for records without a tick.
    return row.get("created_at", ""), row.get("save_tick_ns", 0), row.get("id", "")


class ReviewStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, record, evidence):
        result = dict(record)
        for field in ("site", "roi", "source"):
            result[field] = safe_name(result.get(field, ""))
        result["season_id"] = safe_name(result.get("season_id") or "season_1")
        if result.get("state") not in REVIEW_STATES:
            raise ValueError("请选择站立作物、收获进行中、收后裸地或不可判读")
        reviewer = result.get("reviewer")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("逐图判读需要填写判读者姓名或编号")
        result["reviewer"] = reviewer.strip()[:200]
        notes = result.get("notes", "")
        if not isinstance(notes, str):
            raise ValueError("判读备注必须为文本")
        result["notes"] = notes[:10000]
        result["filename"] = evidence["filename"]
        result["timestamp"] = image_timestamp(evidence["filename"])
        if not result["timestamp"]:
            raise ValueError("无法识别影像时间戳")
        result["date"] = result["timestamp"][:10]
        result["image_sha256"] = evidence["sha256"]
        result["image_url"] = evidence.get("url")
        result["id"] = uuid.uuid4().hex
        result["created_at"] = utc_now()
        result["save_tick_ns"] = perf_counter_ns()
        result["schema_version"] = 1
        result["origin"] = "human_visual_review"
        atomic_json(self.root / (result["id"] + ".json"), result)
        return result

    def list(self, *, site, roi, source="network", season_id="season_1", start_date=None, end_date=None, latest=True):
        records = []
        for path in self.root.glob("*.json"):
            row = json.loads(path.read_text(encoding="utf-8"))
            if any(row.get(k) != v for k, v in {"site": site, "roi": roi, "source": source, "season_id": season_id}.items()):
                continue
            if (start_date and row["date"] < start_date) or (end_date and row["date"] > end_date):
                continue
            records.append(row)
        records.sort(key=_review_order)
        if latest:
            records = list({row["filename"]: row for row in records}.values())
        return sorted(records, key=lambda row: (row["timestamp"], row["created_at"]))


def audit_reviews(images, reviews, start_date, end_date):
    first, last = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if first > last or (last - first).days > MAX_AUDIT_SPAN_DAYS:
        raise ValueError("日历审计范围必须有序且不超过 10 年")
    by_day = defaultdict(list)
    for image in images:
        stamp = image_timestamp(image["filename"])
        if stamp and start_date <= stamp[:10] <= end_date:
            by_day[stamp[:10]].append(image)
    # The caller has already selected the source/site/ROI/season.
    latest = {row["filename"]: row for row in sorted(reviews, key=_review_order)}
    days, valid_reviews, stale = [], [], []
    for offset in range((last - first).days + 1):
        day = (first + timedelta(days=offset)).isoformat()
        frames = by_day[day]
        reviewed = []
        for image in frames:
            row = latest.get(image["filename"])
            if row and row.get("image_sha256") and row.get("image_sha256") == image.get("sha256"):
                reviewed.append(row)
                valid_reviews.append(row)
            elif row:
                stale.append(image["filename"])
        states = sorted({row["state"] for row in reviewed})
        usable = any(state != "unclear" for state in states)
        status = ("not_downloaded" if not frames else "unreviewed" if not reviewed else
                  "unclear" if not usable else "partially_reviewed" if len(reviewed) < len(frames) else "reviewed")
        days.append({"date": day, "image_count": len(frames), "reviewed_count": len(reviewed),
                     "states": states, "usable": usable, "status": status})
    bare = sorted((r for r in valid_reviews if r["state"] == "post_harvest_bare"), key=lambda r: r["timestamp"])
    return {
        "days": days, "missing_days": [r["date"] for r in days if r["status"] == "not_downloaded"],
        "unreviewed_days": [r["date"] for r in days if r["status"] == "unreviewed"],
        "unclear_days": [r["date"] for r in days if r["status"] == "unclear"],
        "partially_reviewed_days": [r["date"] for r in days if r["status"] == "partially_reviewed"],
        "stale_review_images": stale,
        "valid_review_ids": [r["id"] for r in valid_reviews],
        "reviewed_days": sum(r["usable"] for r in days), "total_days": len(days),
        "first_bare_date": bare[0]["date"] if bare else None,
        "first_bare_filename": bare[0]["filename"] if bare else None,
        "scope": "downloaded_images_only",
        "notice": "缺图指本地未下载，不表示相机当日无影像；首次裸地仅指当前窗口已判读影像。日内精度仍受选图时间限制。",
    }
