<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="PhenoCam-GRiTS"></p>
<p align="center">
  <em>Track vegetation across seasons and years with a fixed camera.</em><br>
  <em>Count days with usable data, trace peaks to photos and export time series by region.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a> · <a href="https://github.com/ottoKae/GRiTS_Data_Cubes_Agent">GRiTS Agent</a></p>
<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/CLI-timeline-042566" alt="CLI time series"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/export-CSV%20%2B%20JSON-117971" alt="CSV and JSON export"></a>
</p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS Noncommercial Software License 1.0"></a>
  <a href="#data-access"><img src="https://img.shields.io/badge/PhenoCam-Network-236DA9" alt="PhenoCam Network"></a>
  <a href="#data-access"><img src="https://img.shields.io/badge/ORNL%20DAAC-v3.0-624BA3" alt="ORNL DAAC v3.0"></a>
</p>
<p align="center"><a href="#look-rock">Look Rock</a> · <a href="#quick-start">Quick start</a> · <a href="#photo-check">Photo check</a> · <a href="#data-access">Access</a> · <a href="#review-and-export">Export</a></p>

---

## Look Rock

**Across 23 calendar years, how many days have usable data?** At [Look Rock](https://phenocam.nau.edu/webcam/sites/smokylook/) (`smokylook`) in Great Smoky Mountains National Park, **6,994 of 8,005 days (87.37%)** had a usable greenness measurement between 14 February 2000 and 13 January 2022. Look Rock had the longest station span in the [PhenoCam Network ROI catalogue](https://phenocam.nau.edu/api/roilists/?limit=25000) checked on 27 December 2026.

[![Look Rock, 2000–2022. The annual panels show 190 usable days in 2009 and 361 in 2020. The full GCC time series highlights 2020. Six orange points mark the dates of the midday photographs below.](assets/smokylook-timeline.png)](assets/smokylook-timeline.png)

*Static preview of the local GUI. The public release includes the CLI and Python library. [PhenoCam Network](https://phenocam.nau.edu/webcam/sites/smokylook/) and the [National Park Service Air Resources Program](https://www.nps.gov/AirWebCams/GRSM) supplied the data and photos ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Photos resized and curves redrawn.*

**Read the gaps first.** A 171-day gap across 2008 and 2009 left only 190 usable days in 2009. The shaded band marks 2020, with 361 usable days. The six photos show the canopy greening rapidly from April to May and turning orange in October. Each date counts once, even when several regions of interest (ROIs) overlap.

[How we chose the station, counted days and matched six photos →](docs/LOOK_ROCK.md)

## Quick start

Use [uv](https://docs.astral.sh/uv/) with Python 3.11 or later. No account is required. The six daily tables covering 2000–2022 total about 5 MB. You can add photos later.

```sh
git clone https://github.com/ottoKae/PhenoCam-GRiTS.git
cd PhenoCam-GRiTS
uv run --locked phenocam-grits plan --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31 --products gcc_1day
```

Check `file_count`, `known_size_bytes`, `unknown_size_count` and warnings. Replace `TABLE_PLAN` with the returned `plan_id`. Keep the same data root throughout.

```sh
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31
```

Open the `directory` printed by `timeline`. Each run creates its own folder under `exports/network/smokylook/timeline/`.

| File | What you can check |
|---|---|
| `coverage.csv` | Distinct site days per year and month, plus dates with overlapping ROIs |
| `daily.csv` | One row per source date and ROI, including quality flags, daily GCC and the midday photo reference |
| `run.json` | Source, dates, counts, available quality flags and SHA-256 per input table |

The default store is `~/phenocam-grits-data`. Set `PHENOCAM_DATA_ROOT` or put `--data-root PATH` before the subcommand. Repeat a plan to reuse verified files. Incomplete files restart from the beginning. A new Network plan refreshes mutable tables and ROI assets.

## Photo check

Fetch just the six midday photos shown above, 52 days apart, and the ROI files for the deciduous forest (`DB_3000`). Replace `PHOTO_PLAN` with the new `plan_id`. Then export the full 2020 curve from the daily tables you already have.

```sh
uv run --locked phenocam-grits plan --source network --site smokylook --roi DB_3000 --start-date 2020-02-10 --end-date 2020-10-27 --products roi images --image-mode midday --image-step-days 52
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked phenocam-grits process --source network --site smokylook --roi DB_3000 --start-date 2020-01-01 --end-date 2020-12-31
```

`process` exported 366 rows, including **361 usable days**. Look up 24 May in `greenness.csv`. The daily 90th percentile of the green chromatic coordinate (GCC) was **0.43385** across 12 selected images. The single photo named in `midday_filename` has a published midday GCC of **0.42707**. These values come from the Network table. The photos and mask differ in aspect ratio, so we use the photos for visual checks only.

## Shangqiu example

To **recompute GCC from pixels**, try [Shangqiu’s six matched photos and masks](docs/SHANGQIU.md). This crop site has 988 usable dates across 2018–2026. The [six-day comparison](assets/shangqiu.svg) also shows why a midday value can differ from the daily P90.

## Data access

| Source | Coverage | Access and transfer |
|---|---|---|
| [PhenoCam Network](https://phenocam.nau.edu/api/cameras/) | Live products, dates vary by camera | Public access. Full GCC tables are filtered locally. Select midday photos or all frames in a short window. |
| ORNL DAAC v3.0 | 2000–2023 archive, [phenology](https://doi.org/10.3334/ORNLDAAC/2389) and [imagery](https://doi.org/10.3334/ORNLDAAC/2364) | Public NASA CMR discovery. Protected downloads require [Earthdata Login](https://daac.ornl.gov/sign_in.shtml). Images transfer by whole month, then the CLI extracts the requested dates. |
| ORNL DAAC v2.0 | Legacy 2000–2018 archive | Access to [phenology](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1674) and [images](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1689) is restricted. Keep existing files and manifests. A catalogue match does not guarantee a download. |

**Release candidate.** Network and authenticated v3 retrievals passed the [documented trials](docs/VALIDATION.md). Fresh v2 retrieval remains unverified. Sources have separate stores. For an authenticated v3 monthly archive, use your own Earthdata account and replace `V3_PLAN_ID` with the Point Reyes plan ID.

```sh
uv run --locked --extra earthdata phenocam-grits login
uv run --locked phenocam-grits plan --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30 --products gcc_1day roi images
uv run --locked --extra earthdata phenocam-grits download V3_PLAN_ID
uv run --locked phenocam-grits process --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30
```

If Network returns HTTP 503 or 429, allow time for recovery. `local-sites` and `timeline` work offline after installation. A cached catalogue carries its original timestamp. You can query ORNL directly by site ID. If a DOI page is unavailable, use the ORNL [phenology](https://data.ornldaac.earthdata.nasa.gov/public/global_vegetation/PhenoCam_V3/comp/PhenoCam_V3.pdf) or [imagery](https://data.ornldaac.earthdata.nasa.gov/public/global_vegetation/Phenocam_Images_V3/comp/Phenocam_Images_V3.pdf) guide.

## Review and export

For crop sites such as Shangqiu, record the last standing crop and the first visible post-harvest bare ground for the same field and season. Verify the crop for that season. Leave incomplete cases pending.

| Field | Meaning |
|---|---|
| `last_unharvested`, `first_harvested` | The two evidence dates in camera-local standard time |
| `reference_date` | First observed bare ground under the first-bare protocol |
| `harvest_date` | Actual operation date, left blank without independent evidence |
| `label_role` | First-bare labels are reserved for independent validation (`validation_only`) |

Use [your own review and label files](docs/DEVELOPMENT.md#photo-reviews) after downloading and inspecting the relevant days. The audit below checks a six-day interval.

```sh
uv run --locked phenocam-grits review review.json
uv run --locked phenocam-grits audit --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --season-id season_1
uv run --locked phenocam-grits annotate label.json
uv run --locked phenocam-grits export-labels --source network --site shangqiu --roi AG_1000 --year 2018
```

The default CSV omits reviewer IDs, notes, local paths and nested evidence. Check the remaining site IDs and image names before sharing. `--private` includes the full record for local review. A camera ROI still needs independent field alignment before comparison with satellite pixels.

## Documentation and credits

**[GRiTS Noncommercial Software License 1.0](LICENSE)**　Starting with `0.1.0rc4`, project-owned code is free for noncommercial research, teaching and personal projects. **Commercial use and paid delivery are prohibited**, including paid client work by universities, internal business use and paid APIs. Earlier versions and third-party materials retain their original terms.

- **Use the data** · [Look Rock timeline](docs/LOOK_ROCK.md) · [Shangqiu walkthrough](docs/SHANGQIU.md) · [CLI guide in Chinese](docs/USAGE_ZH.md)
- **Interpret the results** · [Validation and limits](docs/VALIDATION.md) · [Photo review protocol in Chinese](docs/HARVEST_PROTOCOL_ZH.md)
- **Maintain the software** · [Development and tests](docs/DEVELOPMENT.md) · [Privacy and security](SECURITY.md) · [Changes](CHANGELOG.md)

Follow the [PhenoCam attribution policy](https://phenocam.nau.edu/webcam/fairuse_statement/) for data and photographs. The [review protocol](https://doi.org/10.1016/j.rse.2026.115649) informs the first-bare criterion.
