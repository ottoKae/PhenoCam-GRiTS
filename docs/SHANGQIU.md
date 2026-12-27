# Shangqiu · 商丘站的多年观测

[English overview](../README.md#shangqiu-example) · [中文首页](../README.zh-CN.md#商丘示例) · [Other validation runs](VALIDATION.md)

**How many days did this camera actually observe?** The [Shangqiu Network tables](https://phenocam.nau.edu/webcam/sites/shangqiu/) span 2018–2026. The answer depends on whether you count rows, regions in the frame, or calendar days. The five regions of interest (ROIs) overlap in time. In 2020 there were 164 usable ROI-days but just 82 distinct days.

**同一相机有多少天可用？** 商丘站的 5 个观测区域在时间上有重叠。仅看 2020 年，两块区域各有 82 个有效日，日期完全重合。保留 164 条记录，计算站点覆盖时计 82 天。跨年份比较前还需要确认相机视角和掩膜是否一致。

[2018–2026 timeline and six midday photos](../assets/shangqiu-timeline.png) · [九个年份与六张正午照片](../assets/shangqiu-timeline.zh-CN.png) · [Look Rock 2000–2022](LOOK_ROCK.md)

## Reproduce the case · 复现步骤

Run the commands from the checkout using one data root. Inspect each plan, then substitute the corresponding `plan_id` for `TABLE_PLAN` or `PHOTO_PLAN`. No account is required for this Network example.

在同一数据目录中依次执行。先核对计划，再把 `TABLE_PLAN` 和 `PHOTO_PLAN` 分别替换为对应的 `plan_id`。第一批取所有区域的日表与掩膜，第二批仅取 6 张正午照片。Network 样例无需登录。

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25 --products gcc_1day roi
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25
```

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --roi AG_1000 --start-date 2018-02-04 --end-date 2018-12-01 --products images --image-mode midday --image-step-days 60
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked python examples/shangqiu.py
uv run --locked phenocam-grits process --source network --site shangqiu --roi AG_1000 --start-date 2018-01-01 --end-date 2018-12-31
```

The Network serves complete tables. `timeline` filters them locally using inclusive camera-local dates. The table/ROI plan retrieved 22 files (660,127 bytes). The second plan retrieved six photos (2,684,675 bytes). The daily series does not require a complete image archive.

Network 提供整张日表，程序按相机当地标准时间截取首尾两天均包含的时间段。此处约 3.19 MiB 的下载量只包含日表、ROI 相关文件和六张抽样照片。完整的多年照片库需要另行规划。

## Coverage · 站点覆盖

Snapshot retrieved 2026-12-27. The analysis ends **2026-12-25**. The first table row is dated 2018-01-24. The last year is partial. The small plots in the [preview](../assets/shangqiu-timeline.png) use one common GCC scale and show individual ROI observations. The 12 cells under each year count distinct site days by month. Brighter cells indicate more days.

本次核验截至 **2026 年 12 月 25 日**。图中年度小图纵轴尺度一致，各区域分别绘点。下方色条从 1 月排到 12 月，越亮表示有效观测日越多。2022–2025 年在这五张日表中没有记录，不能据此推断相机是否停机或地表植被状态。

| Year 年份 | Rows 日表行数 | Usable ROI-days 有效区域日 | Site days 有效观测日 | Multi-ROI days 同日多区域 |
|---|---:|---:|---:|---:|
| 2018 | 342 | 318 | 318 | 0 |
| 2019 | 666 | 589 | 313 | 276 |
| 2020 | 557 | 164 | 82 | 82 |
| 2021 | 364 | 96 | 96 | 0 |
| 2022 | 0 | 0 | 0 | 0 |
| 2023 | 0 | 0 | 0 | 0 |
| 2024 | 0 | 0 | 0 | 0 |
| 2025 | 0 | 0 | 0 | 0 |
| 2026 | 207 | 179 | 179 | 0 |
| **Total 合计** | **2,136** | **1,346** | **988** | **358** |

- `daily.csv` retains one row per ROI and date present in the source, with `gcc_90`, quality flags, image count and the midday reference. Each of the 790 excluded rows in this snapshot had a zero image count and no valid daily GCC.
- `coverage.csv` counts distinct dates with at least one usable observation. A date with two or more usable ROIs adds one to `overlap_days`. Monthly fields `m01`–`m12` are blank outside the requested months. Zero means the selected period in that month has no usable date.
- `run.json` records the source, dates, per-table SHA-256 and counts. For each input, `qc_values` counts rows with a supplied flag, including explicit zeros. The Network revises live products. Check these hashes before comparing runs.

Across all five Network tables, the 2,136 rows have no reported snow or GCC P90 outlier values, and no interpolation column. The usable count reflects only the checks supported by these rows. A blank flag gives no evidence that the corresponding check passed.

本次五张 Network 日表的 `snow_flag` 和 `outlierflag_gcc_90` 全部缺值，表中没有 `int_flag` 列。`qc_values` 只统计有值行数，明确填 0 也计入。**1,346 个有效区域日只通过了数据允许执行的检查**，缺失标志不能当作无雪或无异常的证据。

逐日表保留无效行和原始标志。计数要求 `gcc_90` 为 0–1 内的有限值，并通过可用的异常值、雪、插值、照片数量和太阳高度检查。既不补齐缺测年份，也不跨区域平均。月度统计中的空白表示未选该月，0 表示所选时段内没有有效日。运行记录可用于确认上游是否更新。

<details>
<summary>Daily table checksums · 逐日表校验值</summary>

| ROI | Usable days | SHA-256 |
|---|---:|---|
| `AG_1000` | 355 | `7cddba6b80c42e42f82f444459859d0ace247e410aab4d75e0f4933271a78913` |
| `AG_2000` | 276 | `3a370ddfe5283e73ff1bc303b3f36444609b3618ec68efe94b28db73cc4269d9` |
| `AG_3000` | 358 | `b0c89bd0880ebc141394620f392f303d37b6a58565519017b09d87bf8a598bda` |
| `AG_4000` | 178 | `f517cf35e2a97df24f9dad8b593ddb3ea55fda9acc6771d23671f2a16de026cc` |
| `AG_5000` | 179 | `e9e6fe0075f4b10ca74d461c7f873963cd4a72ad77e9ef9cfe28e7474aaef94b` |

</details>

## Six photos · 从绿度曲线回到照片

In `AG_1000`, the daily 90th percentile of the green chromatic coordinate (GCC) was nearly equal on 5 April and 3 August. The photos differ in texture and visibility. A single value cannot identify the crop or a harvest operation. The [example script](../examples/shangqiu.py) checks exact `midday_filename` matches and uses the mask whose validity interval contains the local photo timestamp.

从 2018 年 2 月 4 日起，每隔 60 天取一个正午样本。2 月使用掩膜 01（301,463 像素），其余五张使用掩膜 02（289,883 像素）。对黑色掩膜内像素分别计算 RGB 通道均值，再求 `G / (R + G + B)`。重算值与同一张照片的 `midday_gcc` 比较。图中橙点和照片下方数值对应当日 `gcc_90`。

| Local date 当地日期 | Daily P90 | Midday GCC | Recomputed 重算 | Mask |
|---|---:|---:|---:|---|
| 2018-02-04 | 0.37306 | 0.36746 | 0.3674508 | 01 |
| 2018-04-05 | 0.43412 | 0.42991 | 0.4299223 | 02 |
| 2018-06-04 | 0.37452 | 0.37330 | 0.3733021 | 02 |
| 2018-08-03 | 0.43140 | 0.42714 | 0.4271797 | 02 |
| 2018-10-02 | 0.37639 | 0.37263 | 0.3726222 | 02 |
| 2018-12-01 | 0.42923 | 0.42157 | 0.4215695 | 02 |

Maximum absolute difference from the published midday values was **0.00003973**. JPEG decoders can introduce small differences. On 2 October, `image_count` was 40. It counts images selected for the daily summary. The green curve is a centered seven-day median of usable daily P90 values within the selected year. Missing observations remain gaps. The six photos cannot establish a harvest date.

10 月 2 日的 `image_count` 为 40，表示用于当日汇总的照片数。全天实际拍摄数可能更多。绿色曲线为年内逐日 P90 的居中七天中位数，缺测处断开。六张稀疏样本用于核验绿度，不能确定收获日期。另见[连续六天对照图](../assets/shangqiu.zh-CN.svg)和[逐日判读要求](HARVEST_PROTOCOL_ZH.md)。

## Credits · 来源

Photos and daily measurements from the [PhenoCam Network, Shangqiu](https://phenocam.nau.edu/webcam/sites/shangqiu/), International Institute for Earth System Sciences (ESSI), Nanjing University (NJU), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Thumbnails were resized and the series redrawn. The public example includes only static previews and code to reproduce the calculations. See the [Network's acknowledgments and citation guidance](https://phenocam.nau.edu/webcam/fairuse_statement/) for publications.
