<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="PhenoCam-GRiTS"></p>
<p align="center">
  <em>Follow a field camera across seasons and years.</em><br>
  <em>Count days with usable data, trace peaks to photos and export time series by region.</em>
</p>
<p align="center"><strong>English</strong> | <a href="README.zh-CN.md">简体中文</a></p>
<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/CLI-timeline-042566" alt="CLI time series"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/export-CSV%20%2B%20JSON-117971" alt="CSV and JSON export"></a>
</p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-555555" alt="MIT license"></a>
  <a href="#data-access"><img src="https://img.shields.io/badge/PhenoCam-Network-236DA9" alt="PhenoCam Network"></a>
  <a href="#data-access"><img src="https://img.shields.io/badge/ORNL%20DAAC-v3.0-624BA3" alt="ORNL DAAC v3.0"></a>
</p>
<p align="center"><a href="#shangqiu-example">Shangqiu</a> · <a href="#quick-start">Quick start</a> · <a href="#data-access">Access</a> · <a href="#photo-check">Photo check</a> · <a href="#review-and-export">Export</a></p>

---

## Shangqiu example

**How many days have usable greenness data?** From January 2018 through 25 December 2026, five regions of interest (ROIs) at Shangqiu yielded **1,346 usable daily records on 988 distinct dates**. Multiple regions contributed on 358 dates. The gap from 2022 to 2025 stays visible.

[![Shangqiu, 2018–2026. Annual green chromatic coordinate profiles and monthly coverage above a 2018 curve with six field photographs, sampled every 60 days.](assets/shangqiu-timeline.png)](assets/shangqiu-timeline.png)

*Local GUI preview only. The public release includes the command line and Python library. [Photos and data](https://phenocam.nau.edu/webcam/sites/shangqiu/) from PhenoCam Network and Nanjing University (ESSI), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Thumbnails resized and series redrawn.*

**Similar greenness, different views.** On 5 April and 3 August 2018, the daily 90th percentile of the green chromatic coordinate (GCC) was 0.43412 and 0.43140. Compare the even green cover in the April photo with the visible rows and stems in August. The export keeps the ROI, date and exact midday filename together so you can inspect the difference.

[Reproduce the nine-year coverage table and six photo checks →](docs/SHANGQIU.md)

## Quick start

Use [uv](https://docs.astral.sh/uv/) with Python 3.11 or later. This Network example requires no account. Start with daily tables and ROI files, then fetch only the photos you want to check.

```sh
git clone https://github.com/ottoKae/PhenoCam-GRiTS.git
cd PhenoCam-GRiTS
uv run --locked phenocam-grits plan --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25 --products gcc_1day roi
```

Check `file_count`, `known_size_bytes`, `unknown_size_count` and warnings. Replace `TABLE_PLAN` with the returned `plan_id`. Keep the same data root throughout.

```sh
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25
```

Open the `directory` printed by `timeline`. Each run creates its own folder under `exports/network/shangqiu/timeline/`.

| File | What you can check |
|---|---|
| `coverage.csv` | Distinct site days per year and month, plus dates with overlapping ROIs |
| `daily.csv` | One row per source date and ROI, including quality flags, daily GCC and the midday photo reference |
| `run.json` | Source, date range, counts and SHA-256 of every input table |

The default store is `~/phenocam-grits-data`. Set `PHENOCAM_DATA_ROOT` or put `--data-root PATH` before the subcommand. Repeat a plan to reuse verified files. Incomplete files restart from the beginning. A new Network plan refreshes mutable tables and ROI assets.

## Photo check

Fetch the six highlighted photos at 60-day intervals. Substitute the new plan ID for `PHOTO_PLAN`. The script reads local files and selects the active ROI mask at each photo's timestamp.

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --roi AG_1000 --start-date 2018-02-04 --end-date 2018-12-01 --products images --image-mode midday --image-step-days 60
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked python examples/shangqiu.py
```

On 2 October, the daily P90 across 40 photos was **0.37639**. The official midday value was **0.37263**. Recomputing GCC from the exact midday photo gave **0.37262**. Across the six dates, the largest absolute difference from the midday records was **0.00003973**. See the [six-day comparison](assets/shangqiu.svg) for a closer look at daily and midday values.

To export the full 2018 curve and candidate changes for one ROI, run

```sh
uv run --locked phenocam-grits process --source network --site shangqiu --roi AG_1000 --start-date 2018-01-01 --end-date 2018-12-31
```

`process` writes `greenness.csv`, `candidates.json` and `run.json`. A drop in greenness can guide photo selection. The six widely spaced photos alone cannot establish a harvest date.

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

Record the last standing crop and the first visible post-harvest bare ground for the same field and season. Verify the crop for that season. Leave incomplete cases pending.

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

[Validation](docs/VALIDATION.md) · [Development and testing](docs/DEVELOPMENT.md) · [Usage in Chinese](docs/USAGE_ZH.md) · [Review protocol in Chinese](docs/HARVEST_PROTOCOL_ZH.md) · [Security](SECURITY.md) · [Changes](CHANGELOG.md)

The [MIT license](LICENSE) covers project code. Follow the [PhenoCam attribution policy](https://phenocam.nau.edu/webcam/fairuse_statement/) for data and photographs. The [review protocol](https://doi.org/10.1016/j.rse.2026.115649) informs the first-bare criterion.
