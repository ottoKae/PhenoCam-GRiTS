"""Append-only, evidence-bearing visual harvest annotations and CSV export."""

from __future__ import annotations

import csv
import json
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from .downloads import image_timestamp, safe_name
from .reviews import METHOD, PAPER_DOI
from .samples import sample_identity


_STATUSES = {"confirmed", "uncertain", "not_harvest"}
_CONFIDENCES = {"high", "medium", "low", "uncertain"}
_CSV_FIELDS = ["id", "created_at", "site", "roi", "crop", "year", "status", "confidence",
               "season_id", "sample_id", "reference_method", "reference_date", "reference_doy", "label_role",
               "reviewer", "crop_identity_confirmed", "field_roi_id",
               "last_unharvested", "first_harvested", "harvest_date", "interval_days", "notes",
               "before_image", "after_image", "time_basis", "provenance"]


_SHARE_FIELDS = [
    "id", "source", "site", "roi", "crop", "year", "status", "confidence",
    "reference_method", "reference_date", "reference_doy", "label_role",
    "crop_identity_confirmed", "last_unharvested", "first_harvested", "harvest_date",
    "interval_days", "before_image", "after_image", "time_basis",
]


def share_row(record):
    # Do not serialize arbitrary extra fields, free text, nested evidence or signed URLs.
    result = {}
    for key in _SHARE_FIELDS:
        value = record.get(key)
        if key in ("before_image", "after_image"):
            name = str(value or "").split("?", 1)[0].replace("\\", "/").rsplit("/", 1)[-1]
            value = name if image_timestamp(name) else None
        if isinstance(value, str) and re.fullmatch(r"\w[\w .-]{0,199}", value):
            result[key] = value
        elif isinstance(value, (int, bool)):
            result[key] = value
    return result


def _parse_date(value: Any, field: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be a local date in YYYY-MM-DD format") from exc


def validate_annotation(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate local-date evidence; an exact date is never inferred from GCC.

    Confirmed means a reviewer supplied before/after images and a bounded
    interval. ``harvest_date`` remains optional, even for confirmed records.
    Year denotes the year of first harvested evidence (cross-year intervals
    are allowed). An exact date must be in [last_unharvested, first_harvested].
    Same-day observations are allowed because image times can differ.
    """
    result = dict(record)
    for field in ("site", "roi", "crop"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        result[field] = value.strip()
    try:
        raw_year = record.get("year")
        if isinstance(raw_year, bool) or str(raw_year) != str(int(raw_year)):
            raise ValueError("year must be an integer")
        result["year"] = int(raw_year)
        date(result["year"], 1, 1)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError("year must be a valid calendar year") from exc
    result["confidence"] = record.get("confidence", "uncertain")
    result["status"] = record.get("status") or ("uncertain" if result["confidence"] == "uncertain" else "confirmed")
    if result["confidence"] not in _CONFIDENCES:
        raise ValueError("confidence must be high, medium, low or uncertain")
    if result["status"] not in _STATUSES:
        raise ValueError("status must be confirmed, uncertain or not_harvest")
    if result["status"] == "confirmed" and result["confidence"] == "uncertain":
        raise ValueError("A confirmed annotation needs high, medium or low confidence")
    for field in ("last_unharvested", "first_harvested", "harvest_date"):
        result[field] = _parse_date(record.get(field), field)
    before, after, exact = (result[field] for field in ("last_unharvested", "first_harvested", "harvest_date"))
    if before and after and before > after:
        raise ValueError("last_unharvested must not be after first_harvested")
    for field in ("first_harvested", "harvest_date"):
        if result[field] and date.fromisoformat(result[field]).year != result["year"]:
            raise ValueError(f"{field} must be in the annotation year")
    if exact and (not before or not after or not before <= exact <= after):
        raise ValueError("harvest_date requires both bounds and must lie inside the evidence interval")
    for field in ("before_image", "after_image", "notes"):
        value = record.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"{field} must be text")
        result[field] = value.strip()
    if result["status"] == "confirmed":
        if not before or not after or not result["before_image"] or not result["after_image"]:
            raise ValueError("Confirmed harvest requires both observation dates and before/after image evidence")
        if result["before_image"] == result["after_image"]:
            raise ValueError("Before and after evidence must identify different images")
    if result["status"] == "not_harvest" and exact:
        raise ValueError("A not_harvest record cannot have a harvest_date")
    method = record.get("reference_method", "visual_interval")
    if method not in {"visual_interval", METHOD}:
        raise ValueError("Unknown harvest reference method")
    result["reference_method"] = method
    if method == METHOD:
        result["reference_date"] = _parse_date(record.get("reference_date"), "reference_date")
        if result["reference_date"] and result["reference_date"] != after:
            raise ValueError("首次裸地参考日期必须等于首次收后证据的当地日期")
        if result["status"] == "not_harvest" and result["reference_date"]:
            raise ValueError("非收获记录不能填写收获参考日期")
        reviewer = record.get("reviewer")
        if reviewer is not None and not isinstance(reviewer, str):
            raise ValueError("判读者必须为文本")
        result["reviewer"] = (reviewer or "").strip()
        result["season_id"] = safe_name(record.get("season_id") or "season_1")
        result["crop_identity_confirmed"] = record.get("crop_identity_confirmed") is True
        if result["status"] == "confirmed":
            if not result["reference_date"] or not result["reviewer"] or not result["crop_identity_confirmed"]:
                raise ValueError("确认参考日期需要参考日期、判读者和已核实的本季作物身份")
        result["reference_doy"] = date.fromisoformat(result["reference_date"]).timetuple().tm_yday if result["reference_date"] else None
        result["sample_id"] = sample_identity(result["site"], result["roi"], result["year"], result["season_id"])
        result["label_role"] = "validation_only"
        result["reference_paper_doi"] = PAPER_DOI
        result["protocol_basis"] = "Xu and Zhu (2026) first-bare criterion with local daily evidence checks"
        result["field_roi_id"] = str(record.get("field_roi_id") or "").strip()
        result["spatial_alignment_status"] = "not_verified_by_this_tool"
        result["reference_interpretation"] = "first observed post-harvest bare-patch date; not a claim of exact physical event time"
    result["interval_days"] = (date.fromisoformat(after) - date.fromisoformat(before)).days if before and after else None
    result["time_basis"] = "camera_local_standard_time"
    result["provenance"] = record.get("provenance") or {}
    if not isinstance(result["provenance"], dict):
        raise ValueError("provenance must be an object")
    try:
        json.dumps(result, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Annotation must contain JSON-safe finite values") from exc
    return result


class AnnotationStore:
    """One uniquely named JSON file per revision; previous labels are retained."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, record: Mapping[str, Any]) -> dict[str, Any]:
        result = validate_annotation(record)
        # User-supplied IDs cannot cause traversal or overwrite an old decision.
        previous_id = result.pop("id", None)
        if previous_id:
            result["supersedes"] = str(previous_id)
        result["id"] = uuid4().hex
        result["created_at"] = datetime.now(timezone.utc).isoformat()
        result["schema_version"] = 2
        destination = self.root / f"{result['id']}.json"
        with destination.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        return result

    def list(self, site: str | None = None, roi: str | None = None, year: int | None = None) -> list[dict[str, Any]]:
        records = []
        for path in sorted(self.root.glob("*.json")):
            with path.open(encoding="utf-8") as handle:
                record = json.load(handle)
            if site is not None and record.get("site") != site:
                continue
            if roi is not None and record.get("roi") != roi:
                continue
            if year is not None and record.get("year") != int(year):
                continue
            records.append(record)
        return sorted(records, key=lambda record: (record.get("created_at", ""), record["id"]))

    def export_csv(self, path: str | Path | None = None, *, share: bool = False,
                   site=None, roi=None, year=None, source=None) -> Path:
        """The Python API preserves full local exports. The CLI defaults to the reduced record."""
        if path is None:
            folder = self.root / "exports"
            folder.mkdir(parents=True, exist_ok=True)
            mode = "share" if share else "private"
            destination = folder / f"harvest_{mode}_{uuid4().hex[:12]}.csv"
        else:
            destination = Path(path)
            destination.parent.mkdir(parents=True, exist_ok=True)
        records = self.list(site=site, roi=roi, year=year)
        if source:
            records = [r for r in records if r.get("source", "network") == source]
        extras = sorted({key for record in records for key in record} - set(_CSV_FIELDS))
        # Exclusive creation prevents a user-selected filename overwriting data.
        with destination.open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=_SHARE_FIELDS if share else _CSV_FIELDS + extras)
            writer.writeheader()
            for record in records:
                if share:
                    writer.writerow(share_row(record))
                    continue
                writer.writerow({key: json.dumps(value, ensure_ascii=False, allow_nan=False)
                                 if isinstance(value, (dict, list)) else value
                                 for key, value in record.items()})
            handle.flush()
            os.fsync(handle.fileno())
        return destination
