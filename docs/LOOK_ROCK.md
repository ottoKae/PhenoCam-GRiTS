# Look Rock · 2000–2022

[English overview](../README.md#look-rock) · [中文首页](../README.zh-CN.md#look-rock) · [English preview](../assets/smokylook-timeline.png) · [中文预览](../assets/smokylook-timeline.zh-CN.png)

At [Look Rock, Tennessee](https://phenocam.nau.edu/webcam/sites/smokylook/) (`smokylook`), **6,994 distinct dates** have usable green chromatic coordinate (GCC) measurements. Between the first and last usable dates, 1,011 days lack a usable value. The record spans 23 calendar years, with partial years at both ends.

美国大烟山国家公园 Look Rock 站首末有效日为 **2000-02-14 至 2022-01-13**。含首尾共 8,005 天，6,994 天有可用绿度，覆盖率为 **87.37%**。这个比例以首末有效日为界，首尾两个年份都只覆盖了部分月份。

## Reproduce the timeline · 复现时序

Run from the repository with [uv](https://docs.astral.sh/uv/) and Python 3.11+. Use the same data root throughout. Check each plan and replace its placeholder with the returned `plan_id`. These Network files are public.

在仓库根目录运行，始终使用同一个数据目录。先取全站逐日表，再取落叶阔叶林区域 `DB_3000` 的 6 张正午照片和 ROI 文件。核对计划后，分别替换 `TABLE_PLAN` 和 `PHOTO_PLAN`。无需登录。

```sh
uv run --locked phenocam-grits plan --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31 --products gcc_1day
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31
```

```sh
uv run --locked phenocam-grits plan --source network --site smokylook --roi DB_3000 --start-date 2020-02-10 --end-date 2020-10-27 --products roi images --image-mode midday --image-step-days 52
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked phenocam-grits process --source network --site smokylook --roi DB_3000 --start-date 2020-01-01 --end-date 2020-12-31
```

| Plan / 计划 | Files / 文件 | Bytes / 字节 | Reused on replay / 重跑复用 |
|---|---:|---:|---:|
| Daily GCC tables / 逐日绿度表 | 6 | 5,004,233 | 6 |
| ROI definition, mask, overlay and six photos / 区域定义、掩膜、叠加图和六张照片 | 9 | 6,352,468 | 9 |

Both plans ran in a fresh store. A second run of the same plan IDs transferred zero additional file bytes. The CLI exports the data behind the screenshots. The GUI runs locally and is excluded from the public package.

上表为新目录实测。再次执行原计划时，15 份文件均通过校验，新增文件下载量为 0 字节。公开命令行可复现图中的数据和统计，截图来自本地 GUI。

## Reading the years · 逐年看覆盖

Each small panel uses the same GCC scale. The 12 squares show monthly coverage from January to December. Brighter squares mean more usable dates. The longest gap lasted 171 days, from 2008-12-30 through 2009-06-18. `coverage.csv` gives exact counts. `daily.csv` preserves one row per ROI and date, so you can trace a gap or a photo back to its source.

每个年份的小图共用绿度纵轴。下方 12 个色块从左到右对应 1–12 月，越亮表示有效日越多。下表给出逐年站点有效日。最长缺口为 **2008-12-30 至 2009-06-18，共 171 天**。2022 年只有 1 月的 6 天可用。

| Year / 年 | Days / 天 | Year / 年 | Days / 天 | Year / 年 | Days / 天 |
|---:|---:|---:|---:|---:|---:|
| 2000 | 243 | 2008 | 302 | 2016 | 347 |
| 2001 | 310 | 2009 | 190 | 2017 | 335 |
| 2002 | 337 | 2010 | 357 | 2018 | 300 |
| 2003 | 299 | 2011 | 356 | 2019 | 360 |
| 2004 | 309 | 2012 | 350 | 2020 | 361 |
| 2005 | 305 | 2013 | 325 | 2021 | 266 |
| 2006 | 306 | 2014 | 352 | 2022 | 6 |
| 2007 | 320 | 2015 | 358 |  |  |

**Count dates once.** The six [archived daily files](https://phenocam.nau.edu/data/archive/smokylook/ROI/) contain 21,332 rows. Of those, 18,599 pass the CLI checks. On 5,804 dates more than one ROI ID contributes. The six IDs include historical series. `DB_0001` and `DB_1000` share all 721 usable dates and GCC values. The timeline counts dates across files without averaging the curves. Using only the three current catalogue IDs gives 6,987 dates with the same endpoints.

**区分归档文件和当前目录。** 21,332 行中有 18,599 条可用，其中 5,804 天有多个区域编号同时记录。图中的 6 个区域编号包含历史记录，不能当成 6 块独立样地。只统计当前目录列出的 `DB_1000`、`DB_2000`、`DB_3000` 时，有 6,987 个有效日。加上 `DB_0001`、`DB_0002`、`XX_0001` 后多出 7 天，首末有效日不变。例如，`DB_0001` 和 `DB_1000` 的 721 个有效日及对应绿度完全相同。跨年分析前应核对视角和掩膜变化。

**Quality checks.** `timeline` counts a camera-local date when at least one row has `qc_usable=True`. It requires a finite `gcc_90` in [0, 1], checks image counts and solar elevation where supplied, and excludes positive snow, outlier and interpolation flags. None of the six files supplied numeric values for these three flags. Missing flags remain unknown. No gaps are filled.

**有效日口径。** 按相机当地标准时间计日。至少一个区域的 `gcc_90` 有限且在 [0, 1] 内，并通过已有质控项时计一天。6 份表中的雪、异常值、插值标记均无可用数值，缺失标记保留为空。有效日仍可能受到雾、积雪或光照影响。程序保留缺口。

## Six photos in 2020 · 从曲线回到照片

The main chart spans 2000–2022. Blue points show daily GCC P90. Green lines show centered seven-day medians calculated separately for each ROI, with breaks at missing days and ROI boundaries. The shaded band marks 2020. In that year `DB_3000` has 361 usable days out of 366. Orange dots mark its daily P90 on the six photo dates. Each JPEG matches the corresponding `midday_filename` in `greenness.csv`.

中图展示 2000–2022 年全站记录。蓝点为逐日 GCC 的 P90，绿线为各 ROI 单独计算的居中 7 天中位数。缺测日断开，不跨 ROI 连线。底纹标出 2020 年，`DB_3000` 在这一年有 361 个有效日，橙点对应六张照片拍摄日的 P90。下表中的照片数是当日参与统计的数量。正午绿度只对应一张照片。7 月 15 日两者相差 0.02488，回看照片时应使用 `midday_filename` 和 `midday_gcc` 配对。

| Date / 日期 | Images / 参与统计 | Daily P90 / 逐日 | Midday GCC / 正午 | Photo / 照片 |
|---|---:|---:|---:|---|
| 2020-02-10 | 9 | 0.32649 | 0.32640 | `smokylook_2020_02_10_120054.jpg` |
| 2020-04-02 | 11 | 0.33668 | 0.33107 | `smokylook_2020_04_02_120041.jpg` |
| 2020-05-24 | 12 | 0.43385 | 0.42707 | `smokylook_2020_05_24_120042.jpg` |
| 2020-07-15 | 11 | 0.39844 | 0.37356 | `smokylook_2020_07_15_120048.jpg` |
| 2020-09-05 | 11 | 0.38720 | 0.37638 | `smokylook_2020_09_05_120038.jpg` |
| 2020-10-27 | 9 | 0.35329 | 0.34404 | `smokylook_2020_10_27_120034.jpg` |

The six JPEGs measure 1600 × 1067 pixels. The published `DB_3000_01` mask measures 640 × 480. Their aspect ratios differ. Both GCC columns above come directly from the Network. The photos support visual inspection only.

6 张照片与掩膜的宽高比不同，本例未缩放掩膜或按像素重算绿度。需要检验像素计算时，可使用[商丘站配套照片与掩膜](SHANGQIU.md)。

## Station selection · 选站依据

On 2026-12-27 we grouped 1,659 dated entries in the [Network ROI catalogue](https://phenocam.nau.edu/api/roilists/?limit=25000) by site. Across 1,021 sites, `smokylook` had the longest span from earliest `first_date` to latest `last_date`. Its listed ROI range (2000-02-13 to 2021-09-23) differs from the archived daily values. **The figures above use the daily files.**

2026-12-27 查询到 1,663 条 ROI 目录记录，其中 1,659 条有起止日期。按站点取最早开始日和最晚结束日，Look Rock 在 1,021 个有日期的站点中跨度最长。目录仅用于筛选，最终覆盖按归档日表实算。

We also checked the [camera catalogue](https://phenocam.nau.edu/api/cameras/?limit=25000). Six of its 1,096 stations had a listed camera span of at least 6,994 days. We read all 47 daily GCC files for those six and ranked them by the span between their first and last usable dates. The next camera spanned 6,842 days. The four stations missing dates returned no daily tables.

相机上线日期可能早于绿度记录。以下对比覆盖了相机目录跨度至少达到 6,994 天的全部 6 站，合计 47 份日表。统计限定于本次 PhenoCam Network 查询，未混用 ORNL 归档，也未逐站下载全网照片。站点跨度不能保证同一视角、同一掩膜或逐日连续观测。

| Site / 站点 | Tables / 表数 | First usable / 首日 | Last usable / 末日 | Span / 跨度（天） | Usable / 有效日 |
|---|---:|---|---|---:|---:|
| `smokylook` | 6 | 2000-02-14 | 2022-01-13 | 8,005 | 6,994 |
| `howland1` | 28 | 2007-01-01 | 2026-12-24 | 7,298 | 6,717 |
| `shiningrock` | 7 | 2000-08-09 | 2020-01-17 | 7,101 | 5,613 |
| `mounthood` | 2 | 2000-11-18 | 2018-09-13 | 6,509 | 5,756 |
| `jasperridge` | 3 | 2012-03-09 | 2026-12-24 | 5,404 | 5,357 |
| `twosfpr` | 1 | 2018-04-06 | 2024-04-30 | 2,217 | 1,267 |

<details>
<summary>Daily table fingerprints · 日表校验值</summary>

Compare these SHA-256 values with `inputs` in the timeline’s `run.json`. Network files may change. 如数值不同，请先核对文件版本。

| File / 文件 | SHA-256 |
|---|---|
| `smokylook_DB_0001_1day.csv` | `dd23b6da7a2d1c524b2e35899bbfcb239b674b9b903d2ff1167edfafcfa7a20b` |
| `smokylook_DB_0002_1day.csv` | `b542a74ec933c09c531a950367489d38d354cf00ee9a51b4ff9b6316df800285` |
| `smokylook_DB_1000_1day.csv` | `b02503cfd22beaae98afe0495f8b3ace731e7447147aebf514709b613d0d38a5` |
| `smokylook_DB_2000_1day.csv` | `bf22280ebb368d2f96159f0165292fc965b4a3b7720802ac70b2f4a50247bc61` |
| `smokylook_DB_3000_1day.csv` | `227638318b552f8fc21ddc5eb0a4fd57e19ba6f25d0f9647175b085e64fdbdff` |
| `smokylook_XX_0001_1day.csv` | `b380c75eef85b23654d22fda7fd34bc52419ae009e0c2494b2d82b14ba34157a` |

</details>

## Credits · 来源

The [PhenoCam Network](https://phenocam.nau.edu/webcam/sites/smokylook/) distributes the daily data and photos under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [National Park Service Air Resources Program](https://www.nps.gov/AirWebCams/GRSM) provides the Look Rock camera images. The previews use resized photos and redrawn curves. See the [Network attribution and citation guidance](https://phenocam.nau.edu/webcam/fairuse_statement/) for publications.
