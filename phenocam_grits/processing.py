"""Transparent exploratory processing of PhenoCam RGB time series.

Dates remain camera-local dates. No timezone conversion or interpolation is
performed. GCC declines are review candidates, never automatic harvest labels.
Official field definitions: https://daac.ornl.gov/VEGETATION/guides/PhenoCam_V2.html
"""

from __future__ import annotations

import csv
import hashlib
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Mapping


GCC_COLUMNS = ("gcc_90", "gcc_mean", "gcc_75", "gcc_50", "gcc")
_MISSING = {"", "na", "nan", "null", "none", "n/a", "-9999", "-9999.0"}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result != -9999 else None


def _scalar(value: str | None) -> str | float | int | None:
    if value is None or value.strip().lower() in _MISSING:
        return None
    value = value.strip()
    try:
        result = float(value)
    except ValueError:
        return value
    if not math.isfinite(result):
        return None
    return int(result) if result.is_integer() else result


def _date(value: Any, field: str = "date") -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        # Only the documented local calendar date is read, never UTC-converted.
        return date.fromisoformat(str(value).strip()[:10])
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}; expected YYYY-MM-DD") from exc


def _row_date(row: Mapping[str, Any]) -> date:
    if row.get("date"):
        return _date(row["date"])
    if row.get("year") is not None and row.get("doy") is not None:
        try:
            year, doy = int(row["year"]), int(row["doy"])
            result = date(year, 1, 1) + timedelta(days=doy - 1)
            if doy < 1 or result.year != year:
                raise ValueError("day of year outside calendar year")
            return result
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError("Invalid year/doy in CSV") from exc
    raise ValueError("CSV needs a date column or both year and doy columns")


def _ratios(row: Mapping[str, Any]) -> dict[str, float | None]:
    r, g, b = (_number(row.get(f"{channel}_mean")) for channel in "rgb")
    empty = {"gcc_ratio_of_means": None, "rcc_ratio_of_means": None,
             "exg_dn": None, "exg_normalized": None}
    if any(value is None or value < 0 for value in (r, g, b)):
        return empty
    total = r + g + b
    if total <= 0:
        return empty
    return {"gcc_ratio_of_means": g / total, "rcc_ratio_of_means": r / total,
            "exg_dn": 2 * g - r - b, "exg_normalized": (2 * g - r - b) / total}


def _quality_flags(row: Mapping[str, Any], column: str) -> list[str]:
    flags: list[str] = []
    for name in (f"outlierflag_{column}", "snow_flag", "snowflag", "int_flag"):
        value = _number(row.get(name))
        if value is not None and value > 0:
            flags.append(name)
    count = _number(row.get("image_count"))
    if count is not None and count <= 0:
        flags.append("no_images")
    elevation = _number(row.get("solar_elev"))
    if elevation is not None and elevation <= 0:
        flags.append("sun_at_or_below_horizon")
    return flags


def _smooth(rows: list[dict[str, Any]], window_days: int, max_gap_days: int) -> None:
    """Centered daily median, split at missing gaps; do not fill invalid rows."""
    by_day: dict[date, list[float]] = defaultdict(list)
    for row in rows:
        value = row["gcc_for_analysis"]
        if value is not None:
            by_day[_date(row["date"])].append(value)
    days = sorted(by_day)
    smoothed: dict[date, float] = {}
    segments: list[list[date]] = []
    for day in days:
        if not segments or (day - segments[-1][-1]).days > max_gap_days:
            segments.append([])
        segments[-1].append(day)
    half = timedelta(days=window_days / 2)
    for segment in segments:
        ordinals = [datetime.combine(day, datetime.min.time()) for day in segment]
        values = [median(by_day[day]) for day in segment]
        for index, day in enumerate(segment):
            moment = ordinals[index]
            lo, hi = bisect_left(ordinals, moment - half), bisect_right(ordinals, moment + half)
            smoothed[day] = float(median(values[lo:hi]))
    for row in rows:
        row["gcc_smooth"] = smoothed.get(_date(row["date"])) if row["gcc_for_analysis"] is not None else None


def load_series(
    path: str | Path,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    smooth_window_days: int = 7,
    *,
    max_gap_days: int = 3,
    gcc_column: str | None = None,
    unique_dates: bool = False,
) -> list[dict[str, Any]]:
    """Read official daily/3-day/roistats CSVs with ``#`` preambles.

    Original and QC columns survive. ``gcc`` is the selected raw observation;
    ``gcc_for_analysis`` excludes source-flagged outliers, snow, interpolation
    gaps, image_count=0, and nighttime roistats. ``gcc_smooth`` is our centered
    median of daily medians (not the official spline), with no gap filling.
    Prefer gcc_90, then gcc_mean. A missing selected observation stays missing.
    Use unique_dates for daily tables. Per-frame statistics may repeat dates.
    ``gcc_ratio_of_means`` is distinct from a mean of per-pixel ratios.
    """
    if smooth_window_days < 1 or max_gap_days < 1:
        raise ValueError("Smoothing window and maximum gap must be positive")
    lower = _date(start_date, "start_date") if start_date else None
    upper = _date(end_date, "end_date") if end_date else None
    if lower and upper and lower > upper:
        raise ValueError("start_date must not be after end_date")
    rows: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(line for line in handle if line.strip() and not line.lstrip().startswith("#"))
        if not reader.fieldnames:
            raise ValueError("CSV is empty or has no data header")
        reader.fieldnames = [name.strip().lower() for name in reader.fieldnames]
        if gcc_column is not None and gcc_column not in reader.fieldnames:
            raise ValueError(f"GCC column {gcc_column!r} is not present")
        selected = gcc_column or next((name for name in GCC_COLUMNS if name in reader.fieldnames), None)
        if selected is None and not {"r_mean", "g_mean", "b_mean"}.issubset(reader.fieldnames):
            raise ValueError("CSV has no supported GCC or r_mean/g_mean/b_mean columns")
        for line_number, raw in enumerate(reader, start=2):
            if None in raw:
                raise ValueError(f"CSV row {line_number} has more values than its header")
            row = {key: _scalar(value) for key, value in raw.items()}
            day = _row_date(row)
            if (lower and day < lower) or (upper and day > upper):
                continue
            # Retain the exact original GCC when a summary chooses gcc_90.
            if "gcc" in row:
                row["source_gcc"] = row["gcc"]
            row.update(_ratios(row))
            source = selected or "gcc_ratio_of_means"
            value = _number(row.get(source))
            flags = _quality_flags(row, source)
            if value is not None and not 0 <= value <= 1:
                flags.append("gcc_outside_unit_interval")
            row.update(date=day.isoformat(), gcc=value, source_gcc_column=source,
                       quality_flags=flags, qc_usable=value is not None and not flags,
                       gcc_for_analysis=value if not flags else None,
                       time_basis="camera_local_standard_time")
            rows.append(row)
    rows.sort(key=lambda row: (row["date"], str(row.get("local_std_time") or "")))
    if unique_dates:
        for previous, current in pairwise(rows):
            if current["date"] == previous["date"]:
                raise ValueError(f"Duplicate daily record in {Path(path).name} on {current['date']}")
    _smooth(rows, smooth_window_days, max_gap_days)
    return rows


def detect_candidates(
    series: Iterable[Mapping[str, Any]],
    min_drop: float = 0.03,
    window_days: int = 7,
    *,
    max_gap_days: int = 3,
    min_observations: int = 2,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Rank declines between adjacent before/after window medians for review.

    Defaults are editable exploration settings, not calibrated harvest criteria.
    Both windows require observations; gaps longer than max_gap_days are not
    bridged. Nearby hits are suppressed. Decline causes may include senescence,
    shadows, weather, mowing, grazing or harvest; only images can adjudicate.
    """
    if not math.isfinite(min_drop) or min_drop <= 0:
        raise ValueError("min_drop must be a positive finite number")
    if min(window_days, max_gap_days, min_observations, limit) < 1:
        raise ValueError("Window, gap, observations and limit must be positive")
    by_day: dict[date, list[float]] = defaultdict(list)
    for row in series:
        value = _number(row.get("gcc_for_analysis", row.get("gcc")))
        if value is None or not 0 <= value <= 1 or row.get("quality_flags") or row.get("qc_usable") is False:
            continue
        by_day[_date(row["date"])].append(value)
    days = sorted(by_day)
    ordinals = [day.toordinal() for day in days]
    daily = [float(median(by_day[day])) for day in days]
    candidates = []
    for index, day in enumerate(days):
        start = bisect_left(ordinals, day.toordinal() - window_days)
        stop = bisect_left(ordinals, day.toordinal() + window_days)
        before, after = daily[start:index], daily[index:stop]
        if min(len(before), len(after)) < min_observations:
            continue
        window_dates = days[start:stop]
        if any((right - left).days > max_gap_days for left, right in zip(window_dates, window_dates[1:])):
            continue
        before_median, after_median = median(before), median(after)
        drop = before_median - after_median
        if drop < min_drop:
            continue
        candidates.append({
            "date": day.isoformat(), "drop": float(drop),
            "window_start": days[start].isoformat(), "window_end": days[stop - 1].isoformat(),
            "before_gcc": before_median, "after_gcc": after_median,
            "before_observations": len(before), "after_observations": len(after),
            "window_days": window_days, "min_drop": min_drop,
            "status": "review_candidate", "is_harvest": None, "automatically_confirmed": False,
            "reason": "GCC window median declined; inspect paired images. Senescence, weather, shadows, mowing and grazing can also cause a decline.",
        })
    ranked: list[dict[str, Any]] = []
    for candidate in sorted(candidates, key=lambda item: (-item["drop"], item["date"])):
        day = _date(candidate["date"])
        if any(abs((day - _date(chosen["date"])).days) < window_days for chosen in ranked):
            continue
        candidate["rank"] = len(ranked) + 1
        ranked.append(candidate)
        if len(ranked) >= limit:
            break
    return ranked


def compute_roi_stats(
    image_path: str | Path,
    mask_path: str | Path,
    *,
    mask_convention: str = "zero_included",
) -> dict[str, Any]:
    """Compute RGB statistics within an explicit same-size binary ROI mask.

    Official PhenoCam masks use BLACK (0) for the included ROI and WHITE (255)
    for excluded pixels (Richardson et al., 2018, doi:10.1038/sdata.2018.28).
    That convention is the default. Custom masks may explicitly select
    ``mask_convention="nonzero_included"``; it is never guessed from area.
    A multichannel mask must be grayscale, preventing accidental use of an
    ROI overlay. Both mean pixel GCC and ratio of channel means are reported.
    No exposure correction, daylight filtering or PhenoCam spline is applied.
    The caller must select the mask valid for this image date/camera geometry.
    """
    import numpy as np
    from PIL import Image

    if mask_convention not in {"zero_included", "nonzero_included"}:
        raise ValueError("mask_convention must be zero_included (PhenoCam) or nonzero_included (custom)")
    image_path, mask_path = Path(image_path), Path(mask_path)
    with Image.open(image_path) as source:
        image = np.asarray(source.convert("RGB"), dtype=np.float64)
    with Image.open(mask_path) as source:
        mask_raw = np.asarray(source.convert("RGB"))
    if image.shape[:2] != mask_raw.shape[:2]:
        raise ValueError("ROI mask and image dimensions must match exactly")
    if not np.all(mask_raw[..., 0] == mask_raw[..., 1]) or not np.all(mask_raw[..., 1] == mask_raw[..., 2]):
        raise ValueError("ROI mask must be grayscale/binary, not a colored overlay")
    levels = np.unique(mask_raw[..., 0])
    if mask_convention == "zero_included":
        if not set(levels).issubset({0, 255}):
            raise ValueError("Official PhenoCam masks require black (0) included and white (255) excluded pixels")
        included = mask_raw[..., 0] == 0
    else:
        if len(levels) > 2 or (len(levels) == 2 and levels[0] != 0):
            raise ValueError("Custom ROI mask must be binary: zero excluded and one nonzero value included")
        included = mask_raw[..., 0] > 0
    pixels = image[included]
    if not len(pixels):
        raise ValueError("ROI mask is empty")
    means = pixels.mean(axis=0)
    channel_sum = pixels.sum(axis=1)
    valid = channel_sum > 0
    result: dict[str, Any] = {f"{channel}_mean": float(means[index]) for index, channel in enumerate("rgb")}
    result.update(_ratios(result))
    result.update(
        gcc_pixel_mean=float(np.mean(pixels[valid, 1] / channel_sum[valid])) if valid.any() else None,
        rcc_pixel_mean=float(np.mean(pixels[valid, 0] / channel_sum[valid])) if valid.any() else None,
        roi_pixel_count=int(len(pixels)), nonblack_pixel_count=int(valid.sum()),
        image_path=str(image_path.resolve()), mask_path=str(mask_path.resolve()),
        image_sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
        mask_sha256=hashlib.sha256(mask_path.read_bytes()).hexdigest(),
        mask_convention=mask_convention,
        mask_included_value=0 if mask_convention == "zero_included" else "nonzero",
        mask_excluded_value=255 if mask_convention == "zero_included" else 0,
        method=f"binary_mask:{mask_convention}; RGB DN means; pixel ratios exclude all-zero pixels",
        exg_definition="exg_dn=2G-R-B; exg_normalized=(2G-R-B)/(R+G+B), using ROI channel means",
    )
    return result
