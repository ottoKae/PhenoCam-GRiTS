"""Compare daily GCC coverage without collapsing different camera regions."""

from collections import Counter
import csv
from datetime import date
from pathlib import Path
from uuid import uuid4

from .downloads import atomic_json, safe_name, sha256, utc_now
from .processing import load_series


QC_FIELDS = ("outlierflag_gcc_90", "snow_flag", "int_flag")


def station_timeline(app, params, *, include_smooth=False):
    """Read local daily tables only. Count a site date once across overlapping ROIs."""
    site, source, start, end, roi = app.parameters(params)
    tables = {}
    for entry in app.manifest(source, site)["files"].values():
        if entry.get("kind") != "gcc_1day" or (roi and entry.get("roi_id") != roi):
            continue
        key = safe_name(entry.get("roi_id") or "")
        if key in tables:
            raise ValueError(f"Multiple daily tables for {key}. Check the local manifest.")
        tables[key] = entry
    if not tables:
        raise ValueError("No matching local daily table. Download gcc_1day for this site and ROI first.")

    inputs, records = [], []
    days = Counter()
    yearly = {year: {"year": year, "table_rows": 0, "usable_roi_days": 0, "site_days": 0,
                     "overlap_days": 0} for year in range(int(start[:4]), int(end[:4]) + 1)}
    for year, summary in yearly.items():
        for month in range(1, 13):
            selected = start[:7] <= f"{year:04d}-{month:02d}" <= end[:7]
            summary[f"m{month:02d}"] = 0 if selected else None
    for key, entry in sorted(tables.items()):
        path = Path(entry["path"])
        if not path.is_file() or sha256(path) != entry.get("sha256"):
            raise ValueError(f"Missing or modified daily table: {entry['filename']}")
        rows = load_series(path, start_date=start, end_date=end, gcc_column="gcc_90", unique_dates=True)
        qc_values = dict.fromkeys(QC_FIELDS, 0)
        for row in rows:
            day = row["date"]
            year = yearly[date.fromisoformat(day).year]
            year["table_rows"] += 1
            if row["qc_usable"]:
                days[day] += 1
                year["usable_roi_days"] += 1
            flags = row["quality_flags"]
            if row["gcc"] is None:
                flags = [*flags, "missing_gcc_90"]
            qc = {name: row.get(name) for name in QC_FIELDS}
            if qc["snow_flag"] is None:
                qc["snow_flag"] = row.get("snowflag")
            for name, value in qc.items():
                if value is not None:
                    qc_values[name] += 1
            record = {
                "date": day, "roi": key, "gcc_90": row["gcc"], "qc_usable": row["qc_usable"],
                "quality_flags": "|".join(flags), "midday_gcc": row.get("midday_gcc"),
                "midday_filename": row.get("midday_filename"), "image_count": row.get("image_count"), **qc,
            }
            if include_smooth:
                record["gcc_smooth"] = row["gcc_smooth"]
            records.append(record)
        inputs.append({"roi": key, "filename": entry["filename"], "sha256": entry["sha256"],
                       "rows": len(rows), "usable_roi_days": sum(r["qc_usable"] for r in rows),
                       "qc_values": qc_values})
    for day, count in days.items():
        year = yearly[int(day[:4])]
        year["site_days"] += 1
        year["overlap_days"] += int(count > 1)
        year["m" + day[5:7]] += 1

    return {
        "site": site, "source": source, "roi": roi or None, "start_date": start, "end_date": end,
        "time_basis": "camera_local_standard_time", "inputs": inputs, "yearly": list(yearly.values()),
        "table_rows": len(records), "usable_roi_days": sum(days.values()), "site_days": len(days),
        "overlap_days": sum(n > 1 for n in days.values()), "status": "ok" if days else "empty",
        "daily": sorted(records, key=lambda row: (row["date"], row["roi"])),
    }


def export_timeline(app, params):
    result = station_timeline(app, params)
    rows = result.pop("daily")
    directory = (app.root / "exports" / result["source"] / result["site"] / "timeline"
                 / f"{result['start_date']}_{result['end_date']}" / uuid4().hex[:12])
    if directory.resolve() != directory:
        raise ValueError("Timeline output cannot be redirected")
    directory.mkdir(parents=True, exist_ok=False)
    fields = ["date", "roi", "gcc_90", "qc_usable", "quality_flags", "midday_gcc", "midday_filename", "image_count", *QC_FIELDS]
    for name, columns, values in [("daily.csv", fields, rows),
                                  ("coverage.csv", list(result["yearly"][0]), result["yearly"])]:
        with (directory / name).open("x", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(values)
    result["created_at"] = utc_now()
    atomic_json(directory / "run.json", result)
    return {**result, "directory": str(directory)}
