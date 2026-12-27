"""Scientific behavior checks using small, explicit synthetic fixtures."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from phenocam_grits.processing import compute_roi_stats, detect_candidates, load_series


def test_official_header_and_qc_preserved_missing_stays_missing(tmp_path):
    source = tmp_path / "site_AG_1000_1day.csv"
    source.write_text(
        "# Site: site\n# UTC offset: -6\n# Dataset version: 2.0\n"
        "date,gcc_90,gcc_mean,outlierflag_gcc_90,int_flag,image_count,midday_filename\n"
        "2018-09-01,0.49,0.44,0,0,14,site_2018_09_01_120000.jpg\n"
        "2018-09-02,0.75,0.45,1,0,15,site_2018_09_02_120000.jpg\n"
        "2018-09-03,NA,0.46,0,1,0,NA\n"
        "2018-09-04,0.43,0.41,0,0,11,site_2018_09_04_120000.jpg\n",
        encoding="utf-8",
    )
    rows = load_series(source)
    assert rows[0]["source_gcc_column"] == "gcc_90"
    assert rows[0]["gcc_mean"] == 0.44
    assert rows[1]["gcc"] == 0.75
    assert rows[1]["outlierflag_gcc_90"] == 1
    assert rows[1]["gcc_for_analysis"] is None
    assert rows[1]["gcc_smooth"] is None
    assert rows[2]["gcc"] is None  # Do not silently substitute gcc_mean.
    assert rows[2]["gcc_smooth"] is None
    assert rows[0]["gcc_smooth"] == pytest.approx(0.46)
    assert rows[0]["time_basis"] == "camera_local_standard_time"
    json.dumps(rows, allow_nan=False)


def test_smoothing_does_not_bridge_long_gap(tmp_path):
    source = tmp_path / "gap.csv"
    source.write_text("date,gcc_90\n2018-01-01,0.50\n2018-01-02,0.52\n2018-02-01,0.30\n", encoding="utf-8")
    rows = load_series(source, smooth_window_days=91)
    assert rows[0]["gcc_smooth"] == 0.51
    assert rows[2]["gcc_smooth"] == 0.30
    assert len(rows) == 3


def test_roistats_local_date_and_ratio_of_means_are_distinct(tmp_path):
    source = tmp_path / "roistats.csv"
    source.write_text(
        "# camera-local dates\ndate,local_std_time,gcc,r_mean,g_mean,b_mean,solar_elev,mask_index\n"
        "2018-09-01,23:30:00,0.45,30,60,10,20,1\n"
        "2018-09-01,02:30:00,0.40,20,50,30,-10,1\n", encoding="utf-8")
    rows = load_series(source)
    assert rows[0]["local_std_time"] == "02:30:00"
    assert rows[0]["date"] == "2018-09-01"
    assert rows[0]["gcc_for_analysis"] is None
    assert rows[1]["gcc"] == 0.45
    assert rows[1]["gcc_ratio_of_means"] == 0.60
    assert rows[1]["rcc_ratio_of_means"] == 0.30
    assert rows[1]["exg_dn"] == 80
    assert rows[1]["exg_normalized"] == 0.80
    assert rows[1]["mask_index"] == 1


def test_rgb_fallback_zero_denominator_and_nonfinite_are_json_safe(tmp_path):
    source = tmp_path / "rgb.csv"
    source.write_text("year,doy,r_mean,g_mean,b_mean\n2020,60,1,2,1\n2020,61,0,0,0\n2020,62,inf,2,1\n", encoding="utf-8")
    rows = load_series(source)
    assert rows[0]["date"] == "2020-02-29"
    assert rows[0]["gcc"] == 0.5
    assert rows[0]["source_gcc_column"] == "gcc_ratio_of_means"
    assert rows[1]["gcc"] is None
    assert rows[2]["r_mean"] is None
    json.dumps(rows, allow_nan=False)


def test_date_filter_is_inclusive_and_rejects_reversed_range(tmp_path):
    source = tmp_path / "dates.csv"
    source.write_text("date,gcc_mean\n2018-09-01,0.4\n2018-09-02,0.5\n2018-09-03,0.6\n", encoding="utf-8")
    assert len(load_series(source, "2018-09-02", "2018-09-03")) == 2
    with pytest.raises(ValueError, match="start_date"):
        load_series(source, "2018-09-03", "2018-09-02")


@pytest.mark.parametrize("contents", ["# no data\n", "date,temperature\n2018-09-01,20\n", "year,doy,gcc\n2019,366,0.4\n"])
def test_unusable_csv_rejected(tmp_path, contents):
    source = tmp_path / "invalid.csv"
    source.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        load_series(source)


def _decline():
    first = date(2018, 9, 1)
    return [{"date": (first + timedelta(days=index)).isoformat(),
             "gcc": 0.5 if index < 10 else 0.3} for index in range(20)]


def test_decline_candidates_are_exploratory_and_have_observation_windows():
    candidates = detect_candidates(_decline(), window_days=4)
    assert candidates
    top = candidates[0]
    assert top["drop"] == pytest.approx(0.2)
    assert top["status"] == "review_candidate"
    assert top["is_harvest"] is None
    assert top["automatically_confirmed"] is False
    assert top["before_observations"] >= 2
    assert top["after_observations"] >= 2
    assert "Senescence" in top["reason"]


def test_candidates_do_not_bridge_missing_observations_or_use_qc_failures():
    rows = _decline()
    for row in rows[10:]:
        row["gcc_for_analysis"] = None
    assert detect_candidates(rows) == []
    rows = _decline()
    assert detect_candidates(rows[:8] + rows[13:], window_days=10) == []


def test_explicit_roi_mask_limits_pixels_and_records_definitions(tmp_path):
    import numpy as np
    from PIL import Image

    image_path, mask_path = tmp_path / "image.png", tmp_path / "mask.png"
    # Two very different included brightness levels distinguish mean of ratios
    # from ratio of means. PhenoCam includes BLACK (0), excludes WHITE (255).
    # Third pixel is excluded from the ROI despite its much higher greenness.
    Image.fromarray(np.array([[[10, 20, 10], [100, 50, 50], [0, 255, 0]]], dtype=np.uint8)).save(image_path)
    Image.fromarray(np.array([[0, 0, 255]], dtype=np.uint8)).save(mask_path)
    stats = compute_roi_stats(image_path, mask_path)
    assert stats["roi_pixel_count"] == 2
    assert stats["g_mean"] == 35
    assert stats["gcc_ratio_of_means"] == pytest.approx(70 / 240)
    assert stats["gcc_pixel_mean"] == pytest.approx((0.5 + 0.25) / 2)
    assert stats["mask_convention"] == "zero_included"
    assert stats["mask_included_value"] == 0
    assert stats["mask_excluded_value"] == 255
    assert len(stats["mask_sha256"]) == 64
    json.dumps(stats, allow_nan=False)


def test_roi_overlay_and_empty_or_misaligned_masks_rejected(tmp_path):
    import numpy as np
    from PIL import Image

    image_path, mask_path = tmp_path / "image.png", tmp_path / "mask.png"
    Image.fromarray(np.full((2, 2, 3), 50, dtype=np.uint8)).save(image_path)
    for mask in (np.full((2, 2), 255, dtype=np.uint8), np.ones((3, 2), dtype=np.uint8),
                 np.full((2, 2, 3), [255, 0, 0], dtype=np.uint8)):
        Image.fromarray(mask).save(mask_path)
        with pytest.raises(ValueError):
            compute_roi_stats(image_path, mask_path)


def test_custom_nonzero_mask_convention_must_be_explicit(tmp_path):
    import numpy as np
    from PIL import Image

    image_path, mask_path = tmp_path / "image.png", tmp_path / "custom_mask.png"
    Image.fromarray(np.array([[[10, 80, 10], [80, 10, 10]]], dtype=np.uint8)).save(image_path)
    Image.fromarray(np.array([[1, 0]], dtype=np.uint8)).save(mask_path)
    with pytest.raises(ValueError, match="PhenoCam"):
        compute_roi_stats(image_path, mask_path)
    stats = compute_roi_stats(image_path, mask_path, mask_convention="nonzero_included")
    assert stats["roi_pixel_count"] == 1
    assert stats["gcc_ratio_of_means"] == 0.8
    assert stats["mask_convention"] == "nonzero_included"
    assert stats["mask_included_value"] == "nonzero"
    with pytest.raises(ValueError, match="mask_convention"):
        compute_roi_stats(image_path, mask_path, mask_convention="auto")


def test_official_black_mask_includes_all_pixels_when_explicitly_full_frame(tmp_path):
    import numpy as np
    from PIL import Image

    image_path, mask_path = tmp_path / "image.png", tmp_path / "mask.png"
    Image.fromarray(np.full((2, 2, 3), 50, dtype=np.uint8)).save(image_path)
    Image.fromarray(np.zeros((2, 2), dtype=np.uint8)).save(mask_path)
    stats = compute_roi_stats(image_path, mask_path)
    assert stats["roi_pixel_count"] == 4
    assert stats["gcc_ratio_of_means"] == pytest.approx(1 / 3)


def test_live_shangqiu_mask_reproduces_official_midday_when_pilot_available():
    """Optional real-data acceptance: no downloads, skips outside pilot checkout.

    The selected image date lies in mask 02's published validity interval.
    Small RGB differences tolerate JPEG decoder variation; an inverted mask
    selects sky/background and differs by tens of DN, so cannot pass.
    """
    import csv

    root = Path(__file__).resolve().parents[1] / "data" / "network" / "shangqiu" / "raw"
    image = root / "shangqiu_2018_09_15_115706.jpg"
    mask = root / "shangqiu_AG_1000_02.tif"
    summary = root / "shangqiu_AG_1000_1day.csv"
    if not all(path.is_file() for path in (image, mask, summary)):
        pytest.skip("Optional real Shangqiu pilot files are not present")
    with summary.open(encoding="utf-8-sig") as handle:
        rows = csv.DictReader(line for line in handle if not line.startswith("#"))
        official = next(row for row in rows if row["midday_filename"] == image.name)
    stats = compute_roi_stats(image, mask)
    assert stats["mask_convention"] == "zero_included"
    assert stats["roi_pixel_count"] == 289883
    for channel in "rgb":
        assert stats[f"{channel}_mean"] == pytest.approx(float(official[f"midday_{channel}"]), abs=0.02)
    assert stats["gcc_ratio_of_means"] == pytest.approx(float(official["midday_gcc"]), abs=0.0001)
