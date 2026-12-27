"""Reproduce the six photo checks in the Shangqiu case from a local Network store."""
import argparse
from datetime import date, timedelta
from pathlib import Path

from phenocam_grits.cli import default_data_root
from phenocam_grits.downloads import sha256
from phenocam_grits.pipeline import Pipeline
from phenocam_grits.processing import compute_roi_stats
from phenocam_grits.timeline import station_timeline


def verified_path(entry):
    path = Path(entry["path"])
    if not path.is_file() or sha256(path) != entry.get("sha256"):
        raise ValueError(f"Missing or modified input: {entry['filename']}")
    return path


def check_photos(app):
    scope = dict(source="network", site="shangqiu", roi="AG_1000",
                 start_date="2018-02-04", end_date="2018-12-01")
    rows = {r["date"]: r for r in station_timeline(app, scope)["daily"]}
    local = app.local(scope)
    images = {r["filename"]: r for r in local["images"]}
    assets = {r["filename"]: r for r in local["roi_assets"]}
    definitions = [a for a in assets.values() if a["kind"] == "roi_definition"]
    if len(definitions) != 1:
        raise ValueError("Expected one ROI definition table. Download the roi product first.")
    verified_path(definitions[0])
    results = []
    for index in range(6):
        day = (date.fromisoformat(scope["start_date"]) + timedelta(days=index * 60)).isoformat()
        row = rows.get(day)
        if not row or not row["qc_usable"] or row["midday_gcc"] is None:
            raise ValueError(f"Daily or midday GCC unavailable on {day}")
        photo = images.get(row["midday_filename"])
        if not photo or photo["date"] != day:
            raise ValueError(f"Download the exact midday image for {day}: {row['midday_filename']}")
        masks = [d["maskfile"] for d in local["roi_definitions"]
                 if d["start_date"] + "T" + d["start_time"] <= photo["timestamp"]
                 <= d["end_date"] + "T" + d["end_time"]]
        if len(masks) != 1 or masks[0] not in assets or assets[masks[0]]["kind"] != "roi_mask":
            raise ValueError(f"No unique active local ROI mask on {day}")
        stats = compute_roi_stats(verified_path(photo), verified_path(assets[masks[0]]))
        gcc = stats["gcc_ratio_of_means"]
        results.append((day, row["gcc_90"], row["midday_gcc"], gcc, masks[0], stats["roi_pixel_count"]))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=default_data_root())
    app = Pipeline(parser.parse_args().data_root)
    try:
        records = check_photos(app)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    finally:
        app.executor.shutdown()
    print("date         daily_p90    midday  recomputed   pixels  mask")
    for day, daily, midday, gcc, mask, pixels in records:
        print(f"{day}   {daily:.5f}   {midday:.5f}   {gcc:.7f}   {pixels:6d}  {mask}")
    print(f"Max |recomputed - midday| = {max(abs(r[3] - r[2]) for r in records):.8f}")
