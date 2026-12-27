"""Read-only station-year screening for manual crop harvest interpretation.

The network's site metadata describes a camera, often across rotations. Its crop
names are search hints, never the crop identity of an individual year or ROI.
Likewise first/last dates bound a potential observation interval but say nothing
about missing days. These candidates do not reconstruct a paper's sample list.
"""
from __future__ import annotations

import csv
from datetime import date
import io
import re
from typing import Iterable

from .client import NETWORK_SOURCE, _roi, _site


CROP_LABELS = {
    "canola": "油菜", "chickpea": "鹰嘴豆", "maize": "玉米", "cotton": "棉花",
    "dry_bean": "干豆", "peanut": "花生", "rice": "水稻", "sorghum": "高粱",
    "soybean": "大豆", "spring_wheat": "春小麦", "winter_wheat": "冬小麦",
    "wheat": "小麦（类型未明）",
}

# English token boundaries avoid e.g. corn matching Cornus or wheatgrass.
_CROP_PATTERNS = {
    "canola": r"\b(?:canola|rapeseed|oilseed\s+rape|brassica\s+napus)\b|油菜",
    "chickpea": r"\b(?:chickpeas?|garbanzo\s+beans?|cicer\s+arietinum)\b|鹰嘴豆",
    "maize": r"\b(?:maize|corn|zea\s+mays)\b|玉米",
    "cotton": r"\b(?:cotton|gossypium(?:\s+\w+)?)\b|棉花",
    "dry_bean": r"\b(?:dry\s+beans?|common\s+beans?|phaseolus\s+vulgaris)\b|干豆|菜豆",
    "peanut": r"\b(?:peanuts?|groundnuts?|arachis\s+hypogaea)\b|花生",
    "rice": r"\b(?:(?:paddy\s+)?rice|oryza\s+sativa)\b|水稻",
    "sorghum": r"\b(?:sorghum(?:\s+bicolor)?)\b|高粱",
    "soybean": r"\b(?:soy\s?beans?|soya\s?beans?|glycine\s+max)\b|大豆|黄豆",
    "spring_wheat": r"\bspring[\s_-]+wheat\b|春小麦",
    "winter_wheat": r"\bwinter[\s_-]+wheat\b|冬小麦",
    "wheat": r"\bwheat\b|\btriticum\b(?:\s+\w+)?|小麦",
}
_AGRICULTURE = re.compile(r"(?:^|[\s,;|/])AG(?:$|[\s,;|/])|agricultur|cropland", re.I)
_COVERAGE_NOTE = (
    "Site first/last metadata bounds only; daily images, gaps, ROI validity, "
    "annual crop and harvest events require review."
)
_CSV_FIELDS = [
    "candidate_id", "sample_id", "site", "year", "roi", "season", "lat", "lon",
    "metadata_crops", "annual_crop_status", "status", "overlap_start", "overlap_end",
    "coverage_status", "coverage_note", "source", "metadata_source", "site_url",
    "priority_crop", "vegetation_type", "secondary_vegetation_type", "dominant_species",
]


def _year(value: int | str) -> int:
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{4}", str(value)):
        raise ValueError("Year must be a four-digit integer between 1900 and 2100")
    number = int(value)
    if not 1900 <= number <= 2100:
        raise ValueError("Year must be between 1900 and 2100")
    return number


def _metadata_date(value) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def _text(value) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(_text(item) for item in value)
    return "" if value is None else str(value)


def metadata_crop_hints(site: dict) -> list[str]:
    """Recognize names, preserving unspecified wheat separately from subtypes."""
    text = " ; ".join(_text(site.get(field)) for field in ("dominant_species", "description"))
    matches = {crop for crop, pattern in _CROP_PATTERNS.items() if re.search(pattern, text, re.I)}
    # A subtype necessarily contains 'wheat'. Do not emit an extra unspecified
    # label unless generic wheat or Triticum occurs elsewhere in the metadata.
    without_subtypes = text
    for crop in ("spring_wheat", "winter_wheat"):
        without_subtypes = re.sub(_CROP_PATTERNS[crop], " ", without_subtypes, flags=re.I)
    if "wheat" in matches and not re.search(_CROP_PATTERNS["wheat"], without_subtypes, re.I):
        matches.remove("wheat")
    return [crop for crop in CROP_LABELS if crop in matches]


def _crop_filters(crop_filter: str | Iterable[str] | None) -> set[str]:
    if crop_filter is None or crop_filter == "":
        return set()
    terms = re.split(r"[,;/|，；、]+", crop_filter) if isinstance(crop_filter, str) else crop_filter
    filters = set()
    for term in terms:
        value = str(term).strip().lower()
        if not value:
            continue
        if value == "all":
            return set()
        if value in CROP_LABELS:
            filters.add(value)
            continue
        # Only accept a whole alias. A typo must not silently disable a filter.
        found = {crop for crop, pattern in _CROP_PATTERNS.items() if re.fullmatch(pattern, value, re.I)}
        if not found:
            raise ValueError(f"Unknown crop filter: {term}")
        filters.update(found)
    return filters


def sample_identity(site: str, roi: str, year: int, season: str) -> str:
    """Stable key for a reviewed ROI/season; distinguish multiple harvests/year.

    ``season`` is a user assigned persistent identifier (e.g. ``winter-wheat``
    or ``season-2``), not a crop name inferred from catalogue metadata.
    """
    site, roi, year = _site(site), _roi(roi), _year(year)
    if not isinstance(season, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", season):
        raise ValueError("Season must be a stable identifier such as season-1")
    return f"{site}:{roi}:{year}:{season}"


def build_site_year_candidates(
    sites: Iterable[dict], start_year: int = 2018, end_year: int = 2023,
    crop_filter: str | Iterable[str] | None = None,
) -> list[dict]:
    """Expand agricultural camera metadata into inclusive station-year candidates.

    Input is normalized ``PhenoCamClient.list_sites()`` metadata. Both primary
    and secondary AG types qualify. Records with missing/invalid date bounds,
    reversed bounds or no requested overlap are omitted because overlap cannot
    be established. No image availability or annual crop identity is implied.
    Crops filter *metadata hints* with OR semantics; generic wheat includes all
    wheat subtypes but a winter-wheat filter cannot establish unspecified wheat.
    """
    start_year, end_year = _year(start_year), _year(end_year)
    if start_year > end_year:
        raise ValueError("Start year must not be later than end year")
    filters = _crop_filters(crop_filter)
    if "wheat" in filters:
        filters.update({"spring_wheat", "winter_wheat"})
    candidates = {}
    for record in sites:
        vegetation = " ".join(_text(record.get(field)) for field in
                              ("vegetation_type", "secondary_vegetation_type"))
        if not _AGRICULTURE.search(vegetation):
            continue
        first, last = _metadata_date(record.get("date_first")), _metadata_date(record.get("date_last"))
        if first is None or last is None or first > last:
            continue
        crops = metadata_crop_hints(record)
        if filters and not filters.intersection(crops):
            continue
        site = _site(record["site"])
        for year in range(max(start_year, first.year), min(end_year, last.year) + 1):
            key = f"candidate:{site}:{year}"
            candidates[key] = {
                "candidate_id": key, "sample_id": key, "site": site, "year": year,
                "roi": None, "season": None,
                "lat": record.get("latitude"), "lon": record.get("longitude"),
                "metadata_crops": crops.copy(), "annual_crop_status": "unverified",
                "status": "candidate_unreviewed", "selection_level": "site_year",
                "overlap_start": max(first, date(year, 1, 1)).isoformat(),
                "overlap_end": min(last, date(year, 12, 31)).isoformat(),
                "coverage_status": "metadata_bounds_only", "coverage_note": _COVERAGE_NOTE,
                "source": "network", "metadata_source": record.get("source") or NETWORK_SOURCE,
                "site_url": record.get("site_url", ""),
                "priority_crop": bool({"maize", "wheat", "spring_wheat", "winter_wheat"}.intersection(crops)),
                "vegetation_type": record.get("vegetation_type", ""),
                "secondary_vegetation_type": record.get("secondary_vegetation_type", ""),
                "dominant_species": _text(record.get("dominant_species")),
            }
    return sorted(candidates.values(), key=lambda row: (row["site"], row["year"]))


def candidate_rows_to_csv(rows: Iterable[dict]) -> str:
    """Export candidates with uncertainty fields preserved; never export labels."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        values = {**row, "metadata_crops": ";".join(row.get("metadata_crops", []))}
        # Metadata and site descriptions are untrusted spreadsheet text.
        for field, value in values.items():
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                values[field] = "'" + value
        writer.writerow(values)
    return output.getvalue()
