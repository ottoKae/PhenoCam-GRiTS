"""Scientific boundary checks for metadata-only station-year screening."""
import csv
import io

import pytest

from phenocam_grits.samples import (
    build_site_year_candidates, candidate_rows_to_csv, metadata_crop_hints, sample_identity,
)


def farm(**overrides):
    return {"site": "farm", "latitude": 35.1, "longitude": 115.6,
            "vegetation_type": "AG", "secondary_vegetation_type": "",
            "dominant_species": "Zea mays, Triticum aestivum",
            "date_first": "2017-05-01", "date_last": "2024-04-02", **overrides}


def test_default_global_year_window_is_metadata_only_and_not_a_paper_replication():
    rows = build_site_year_candidates([farm()])
    assert [row["year"] for row in rows] == list(range(2018, 2024))
    for row in rows:
        assert row["annual_crop_status"] == "unverified"
        assert row["status"] == "candidate_unreviewed"
        assert row["coverage_status"] == "metadata_bounds_only"
        assert row["metadata_crops"] == ["maize", "wheat"]
        assert row["roi"] is None and row["season"] is None
        assert "harvest_date" not in row and "crop" not in row
        assert "gaps" in row["coverage_note"]


def test_partial_boundary_years_clipped_without_claiming_daily_observations():
    rows = build_site_year_candidates([farm(date_first="2018-06-12T12:00:00Z", date_last="2020-03-07")])
    assert [(row["overlap_start"], row["overlap_end"]) for row in rows] == [
        ("2018-06-12", "2018-12-31"), ("2019-01-01", "2019-12-31"),
        ("2020-01-01", "2020-03-07"),
    ]
    assert all("observed_days" not in row and "image_count" not in row for row in rows)


def test_secondary_ag_qualifies_and_nonag_crop_mentions_do_not():
    rows = build_site_year_candidates([
        farm(site="secondary", vegetation_type="DB", secondary_vegetation_type="AG"),
        farm(site="forest", vegetation_type="DB", secondary_vegetation_type="EN"),
        farm(site="substring", vegetation_type="MAGIC"),
    ], 2018, 2018)
    assert [row["site"] for row in rows] == ["secondary"]


@pytest.mark.parametrize("first,last", [(None, "2023-01-01"), ("2018-01-01", None),
    ("invalid", "2023-01-01"), ("2020-01-01", "2018-01-01"),
    ("2024-01-01", "2024-12-31"), ("2000-01-01", "2017-12-31")])
def test_missing_invalid_or_nonoverlapping_coverage_never_fabricates_years(first, last):
    assert build_site_year_candidates([farm(date_first=first, date_last=last)]) == []


@pytest.mark.parametrize("first,last", [(2023, 2018), (True, 2023), (2018.5, 2023),
    (1899, 2023), (2018, 2101), ("2018.0", 2023)])
def test_invalid_requested_years_raise(first, last):
    with pytest.raises(ValueError, match="[Yy]ear"):
        build_site_year_candidates([], first, last)


@pytest.mark.parametrize("query", ["corn", "maize", "Zea mays", "玉米", "小麦/玉米", ["玉米", "wheat"]])
def test_multilingual_maize_or_wheat_filter(query):
    rows = build_site_year_candidates([farm()], 2018, 2018, crop_filter=query)
    assert len(rows) == 1 and rows[0]["annual_crop_status"] == "unverified"


def test_wheat_type_is_never_inferred_from_genus_or_country():
    assert metadata_crop_hints(farm()) == ["maize", "wheat"]
    assert metadata_crop_hints(farm(dominant_species="冬小麦 / spring wheat")) == ["spring_wheat", "winter_wheat"]
    assert build_site_year_candidates([farm()], crop_filter="winter wheat") == []
    assert build_site_year_candidates([farm()], crop_filter="春小麦") == []
    rows = build_site_year_candidates([farm(dominant_species="Winter wheat")], 2018, 2018, "小麦")
    assert rows[0]["metadata_crops"] == ["winter_wheat"]


def test_scientific_crop_names_and_all_eleven_crop_categories():
    text = ("Brassica napus; Cicer arietinum; Zea mays; Gossypium hirsutum; "
            "Phaseolus vulgaris; Arachis hypogaea; Oryza sativa; Sorghum bicolor; "
            "Glycine max; spring wheat; winter wheat")
    assert len(metadata_crop_hints(farm(dominant_species=text))) == 11
    assert metadata_crop_hints(farm(dominant_species="Cornus florida and wheatgrass")) == []


def test_unknown_filter_raises_instead_of_returning_all_agriculture():
    with pytest.raises(ValueError, match="Unknown crop"):
        build_site_year_candidates([farm()], crop_filter="maze")


def test_no_crop_metadata_still_yields_unfiltered_unreviewed_candidate():
    rows = build_site_year_candidates([farm(dominant_species="")], 2018, 2018)
    assert rows[0]["metadata_crops"] == [] and not rows[0]["priority_crop"]
    assert build_site_year_candidates([farm(dominant_species="")], crop_filter="maize") == []


@pytest.mark.parametrize("query", ["all", " ALL ", ["all"]])
def test_all_crop_filter_keeps_unknown_crop_ag_sites_and_still_excludes_nonag(query):
    rows = build_site_year_candidates([
        farm(site="maize"), farm(site="unknown", dominant_species=""),
        farm(site="forest", vegetation_type="DB", dominant_species=""),
    ], 2018, 2018, crop_filter=query)
    assert [row["site"] for row in rows] == ["maize", "unknown"]
    assert rows[1]["metadata_crops"] == [] and rows[1]["annual_crop_status"] == "unverified"


def test_candidates_do_not_merge_different_seasons_into_confirmed_samples():
    rows = build_site_year_candidates([farm(), farm()], 2018, 2018)
    assert len(rows) == 1 and rows[0]["sample_id"] == "candidate:farm:2018"
    assert sample_identity("farm", "AG_1000", 2018, "season-1") != sample_identity("farm", "AG_1000", 2018, "season-2")
    assert sample_identity("farm", "AG_1000", 2018, "season-1") != sample_identity("farm", "AG_2000", 2018, "season-1")
    with pytest.raises(ValueError, match="Season"):
        sample_identity("farm", "AG_1000", 2018, "")


def test_csv_preserves_candidate_status_and_does_not_turn_metadata_into_crop_label():
    rows = build_site_year_candidates([farm(dominant_species="=Zea mays")], 2018, 2018)
    parsed = list(csv.DictReader(io.StringIO(candidate_rows_to_csv(rows))))
    assert parsed[0]["metadata_crops"] == "maize"
    assert parsed[0]["annual_crop_status"] == "unverified"
    assert parsed[0]["dominant_species"].startswith("'=")
    assert "crop" not in parsed[0] and "harvest_date" not in parsed[0]
