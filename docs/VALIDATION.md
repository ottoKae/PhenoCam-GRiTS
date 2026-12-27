# What was verified

[English](../README.md) · [简体中文](../README.zh-CN.md) · [Offline test commands](DEVELOPMENT.md)

The live trials below were run on 2026-12-27 (UTC+8). Findings are specific to the listed camera, date window, source version and local files. Coverage and photo agreement do not establish a harvest date or continuous upstream availability.

## Longest Network record by station span

[Look Rock](LOOK_ROCK.md) ranked first by station span in the Network ROI catalogue. We checked the daily tables for six candidate stations. At Look Rock, 18,599 usable ROI-days cover 6,994 distinct dates from 2000-02-14 to 2022-01-13. The longest gap is 171 days. Six sampled photos matched the published midday filenames. The source mask and photos differ in aspect ratio, so this trial checks coverage and photo identity only.

## Multi-year Network trial

The [Shangqiu case](SHANGQIU.md) was repeated using an installed CLI wheel and a fresh store. The daily and ROI plan retrieved 22 files (660,127 bytes). A separate six-photo plan retrieved 2,684,675 bytes. On replay all 28 files were reused and both jobs transferred zero new bytes. All SHA-256 values matched a second independent retrieval.

The five daily tables yielded 2,136 rows, 1,346 usable ROI-days, 988 site dates and 358 dates with multiple usable ROIs. The 2018 `AG_1000` export contained 342 rows, including 318 usable days. Matching the six official midday filenames and selecting their two time-specific masks gave a maximum absolute difference of 0.00003973 against `midday_gcc`. These six photos sampled every 60 days differ from the six **consecutive** dates in the earlier trial below.

### How to read the quality flags

The [ORNL DAAC v3 guide](https://data.ornldaac.earthdata.nasa.gov/public/global_vegetation/PhenoCam_V3/comp/PhenoCam_V3.pdf) describes the daily statistics, mask convention and interpolation indicators. Check the actual fields in each source and version. A zero under `inputs[].qc_values` means no values of that flag were available in the requested rows. An explicit zero in `daily.csv` is a supplied value. The Shangqiu Network tables had 790 rows with zero selected images and missing daily GCC. Neither snow nor outlier flags were populated. The other 1,346 ROI-days qualified under the available checks.

A second calculation read the original CSV rows directly, grouped dates by site and used masked RGB channel sums for the exact midday frames. It reproduced all 988 dates, the monthly coverage and the 6 Shangqiu and 15 Point Reyes photo comparisons. Both calculations use the same camera inputs. Agreement checks the implementation and cannot establish field accuracy.

## Earlier live retrievals

| Source and ROI | Inclusive local dates | Products | Files and bytes | Daily rows | Matching photos |
|---|---|---|---:|---:|---:|
| Network · `shangqiu` · `AG_1000` | 2018-09-30 to 2018-10-05 | Daily GCC, ROI, midday images | 12 / 3,634,882 | 6 | 6 |
| ORNL v3 · `shangqiu` · `AG_1000` | 2018-09-30 to 2018-10-05 | Daily GCC, ROI | 6 / 195,079 | 6 | Images not requested |
| ORNL v3 · `pointreyes` · `SH_1000` | 2006-06-01 to 2006-06-30 | Daily GCC, ROI, monthly image archive | 24 / 2,071,919 | 30 | 15 |

Byte totals count the original files in each plan, including required metadata. They exclude cache files, processing outputs and JPEGs extracted from an archive. Repeating each plan downloaded **0 additional bytes**. The 30 archived files across both v3 trials matched the sizes and SHA-256 values published through NASA CMR. The Network files were checked against locally computed receipts.

To repeat the first trial, create and execute this plan in a separate store.

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --products gcc_1day roi images --image-mode midday
uv run --locked phenocam-grits download PLAN_ID
uv run --locked phenocam-grits process --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05
```

See [data access](../README.md#data-access) for the third trial. To repeat the second, run

```sh
uv run --locked phenocam-grits plan --source ornl_v3 --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --products gcc_1day roi
```

Download the returned plan with the Earthdata option, then run `process` for the same source and dates. Compare `files`, `reused_files`, `downloaded_bytes` and `run.json`. The live product can change. The monthly archive test uses a shrub site and cannot validate agricultural labels.

## Checking the photos

For each daily row with a local image, match the exact `midday_filename`. Select the ROI mask effective at the photo's local timestamp using the ROI definition table. Check equal image and mask dimensions and use the black pixels of the binary mask. Compute the green channel mean divided by the sum of all three channel means. Compare that value with `midday_gcc`. The daily `gcc_90` summarizes multiple observations and serves a different purpose.

| Site | Active mask | Pixels | Largest absolute GCC difference |
|---|---|---:|---:|
| Shangqiu, Network | `shangqiu_AG_1000_02.tif` | 289,883 | 0.00006197 |
| Point Reyes, v3 | `pointreyes_SH_1000_03.tif` | 24,158 | 0.00000458 |

The two series in the [Shangqiu plot](../assets/shangqiu.svg) are redrawn from the [PhenoCam Network site](https://phenocam.nau.edu/webcam/sites/shangqiu/) daily table. The table's SHA-256 at verification was `7cddba6b80c42e42f82f444459859d0ace247e410aab4d75e0f4933271a78913`. The README previews contain resized thumbnails. Original photographs are downloaded separately. Follow the [Network's attribution guidance](https://phenocam.nau.edu/webcam/fairuse_statement/) when reusing data or publishing results.

## Access limits and synthetic tests

- **Network.** Live requests encountered HTTP 503 and later HTTP 429. A later query returned 1,096 stations and the six-day plan completed. The count is a snapshot. During an outage the CLI can read local files and identify a cached station list. An ORNL site ID can be queried independently.
- **ORNL v3.0.** Both the [phenology](https://doi.org/10.3334/ORNLDAAC/2389) and [imagery](https://doi.org/10.3334/ORNLDAAC/2364) examples used Earthdata authentication. An extracted nearest-noon frame is only comparable with the daily midday value when the filenames match.
- **ORNL v2.0.** The [phenology](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1674) and [imagery](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1689) pages reported restricted access. The authenticated sample requests returned HTTP 404. No successful fresh v2 transfer is claimed. A v3 query uses separate products and a separate folder.
- **Offline fixtures.** The tests cover three ROIs overlapping on a single day, an empty year, unavailable observations, input hash changes, the review and audit commands, evidence confirmation and reduced CSV exports. Synthetic labels remain test fixtures.
