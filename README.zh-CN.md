<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="PhenoCam-GRiTS"></p>
<p align="center">
  <em>从固定相机的照片里，追踪植被的季节变化和年际差异。</em><br>
  <em>统计有效观测日，从绿度曲线回看照片，分区域导出长时序。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong> · <a href="https://github.com/ottoKae/GRiTS_Data_Cubes_Agent/blob/main/README.zh-CN.md">GRiTS Agent</a></p>
<p align="center">
  <a href="#快速开始"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/CLI-timeline-042566" alt="CLI time series"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/export-CSV%20%2B%20JSON-117971" alt="CSV and JSON export"></a>
</p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GRiTS%20NC%201.0-226476" alt="GRiTS 非商业软件许可 1.0"></a>
  <a href="#选择数据源"><img src="https://img.shields.io/badge/PhenoCam-Network-236DA9" alt="PhenoCam Network"></a>
  <a href="#选择数据源"><img src="https://img.shields.io/badge/ORNL%20DAAC-v3.0-624BA3" alt="ORNL DAAC v3.0"></a>
</p>
<p align="center"><a href="#look-rock">Look Rock</a> · <a href="#快速开始">快速开始</a> · <a href="#核验照片">核验照片</a> · <a href="#选择数据源">数据源</a> · <a href="#判读与导出">导出</a></p>

---

## Look Rock

**跨越 23 个日历年，有多少天的绿度数据可用？** 美国大烟山国家公园的 [Look Rock 站](https://phenocam.nau.edu/webcam/sites/smokylook/)（`smokylook`）在 [PhenoCam Network 观测区域目录](https://phenocam.nau.edu/api/roilists/?limit=25000)中记录跨度最长（2026 年 12 月 27 日查询）。从 2000 年 2 月 14 日到 2022 年 1 月 13 日，8,005 天中有 **6,994 个有效观测日，覆盖率 87.37%**。

[![Look Rock 站 2000–2022 年的年度绿度和月度覆盖。2009 年只有 190 个有效日，2020 年有 361 个。中图为 2000–2022 年的全站绿度时序，底纹标出 2020 年，六个橙点对应下方六张正午照片。](assets/smokylook-timeline.zh-CN.png)](assets/smokylook-timeline.zh-CN.png)

*本地 GUI 静态预览，公开版提供命令行和 Python 库。数据与照片来自 [PhenoCam Network](https://phenocam.nau.edu/webcam/sites/smokylook/) 和[美国国家公园管理局空气资源项目](https://www.nps.gov/AirWebCams/GRSM)，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。照片已缩放，曲线已重绘。*

**先看缺口，再看季节变化。** 2008 年底至 2009 年年中连续缺测 171 天，2009 年只有 190 个有效日。中图底纹标出的 2020 年有 361 个有效日。对照六张照片，可以看到林冠在 4 月到 5 月间迅速转绿，10 月已染上橙色。同一天即使多个图像观测区域（ROI）都有数据，站点也只计一天。

[查看选站依据、逐年覆盖统计与六张照片的核验结果 →](docs/LOOK_ROCK.md)

## 快速开始

使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.11 或更高版本。本例无需登录。先下载覆盖 2000–2022 年的 6 份日表，合计约 5 MB。照片可按需取回。

```sh
git clone https://github.com/ottoKae/PhenoCam-GRiTS.git
cd PhenoCam-GRiTS
uv run --locked phenocam-grits plan --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31 --products gcc_1day
```

核对文件数 `file_count`、已知字节数 `known_size_bytes`、未知大小项 `unknown_size_count` 和警告。将 `TABLE_PLAN` 换成返回的 `plan_id`，全程使用同一个数据目录。

```sh
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site smokylook --start-date 2000-01-01 --end-date 2022-12-31
```

打开 `timeline` 返回的 `directory`。每次运行都会在 `exports/network/smokylook/timeline/` 下新建独立目录。

| 文件 | 可以查看什么 |
|---|---|
| `coverage.csv` | 按年、月统计的站点有效日数，以及每年多区域同时观测的天数 |
| `daily.csv` | 每个区域逐日的原始绿度、质量标记、正午绿度和照片文件名 |
| `run.json` | 数据来源、起止日期、记录数、各日表的质控字段覆盖数与 SHA-256 校验值 |

默认目录为用户主目录下的 `phenocam-grits-data`。可设置 `PHENOCAM_DATA_ROOT`，或在子命令前加 `--data-root 路径`。重跑同一计划会复用校验通过的文件，未完成的单个文件会重新下载。新建 Network 计划会刷新上游可能更新的表格和 ROI 文件。

## 核验照片

每隔 52 天抽取一张正午照片，取回图中的六张照片和落叶阔叶林区域（`DB_3000`）的配套文件。将 `PHOTO_PLAN` 换成新的 `plan_id`，再用已下载的日表导出 2020 年全年曲线。

```sh
uv run --locked phenocam-grits plan --source network --site smokylook --roi DB_3000 --start-date 2020-02-10 --end-date 2020-10-27 --products roi images --image-mode midday --image-step-days 52
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked phenocam-grits process --source network --site smokylook --roi DB_3000 --start-date 2020-01-01 --end-date 2020-12-31
```

`process` 导出 366 行，其中 **361 天有效**。在 `greenness.csv` 中找到 5 月 24 日，当天有 12 张照片参与统计，绿色色度坐标（GCC）的第 90 百分位为 **0.43385**，`midday_filename` 对应的单张正午照片绿度为 **0.42707**。两者均来自官方日表。照片与掩膜的宽高比不同，照片仅用于目视核对。

## 商丘示例

**从照片像素重算 GCC** 时，可用[商丘站的六张照片和配套掩膜](docs/SHANGQIU.md)。这个农田站点在 2018–2026 年间有 988 个有效观测日。[连续六天对照图](assets/shangqiu.zh-CN.svg)也展示了单张正午照片绿度和逐日 P90 的区别。

## 选择数据源

| 来源 | 覆盖时段 | 登录与传输方式 |
|---|---|---|
| [PhenoCam Network](https://phenocam.nau.edu/api/cameras/) | 持续更新，按站点而异 | 公开访问。绿度 CSV 按全时段下载，在本地筛选日期。可选每日正午或短时段内全部照片 |
| ORNL DAAC v3.0 | 2000–2023 年归档，[物候](https://doi.org/10.3334/ORNLDAAC/2389)与[影像](https://doi.org/10.3334/ORNLDAAC/2364) | NASA CMR 目录可公开查询。受保护文件需 [Earthdata Login](https://daac.ornl.gov/sign_in.shtml)。照片按整月下载，再按日期提取 |
| ORNL DAAC v2.0 | 2000–2018 年历史版本 | [物候](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1674)和[影像](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1689)均受限。保留已有清单和文件读取能力，查到目录条目也可能无法取回原件 |

**当前为预发布版。** Network 和 v3 认证下载已通过[样例验证](docs/VALIDATION.md)，v2 新下载仍受限。三个来源分目录保存。以下命令用个人 Earthdata 账号下载 Point Reyes 站的 v3 灌丛影像月包。请替换对应的 `V3_PLAN_ID`。

```sh
uv run --locked --extra earthdata phenocam-grits login
uv run --locked phenocam-grits plan --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30 --products gcc_1day roi images
uv run --locked --extra earthdata phenocam-grits download V3_PLAN_ID
uv run --locked phenocam-grits process --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30
```

遇到 HTTP 503 或 429 时，请稍后再试。安装完成后，`local-sites` 和 `timeline` 可离线使用。目录刷新失败时会标出已有缓存的时间，也可通过站点编号直接查询 ORNL。若 DOI 页面无法打开，请查阅 ORNL 的[物候指南](https://data.ornldaac.earthdata.nasa.gov/public/global_vegetation/PhenoCam_V3/comp/PhenoCam_V3.pdf)和[影像指南](https://data.ornldaac.earthdata.nasa.gov/public/global_vegetation/Phenocam_Images_V3/comp/Phenocam_Images_V3.pdf)。

## 判读与导出

在商丘这样的农田站点，针对同一田块、同一作物季，选择最后一张仍有站立作物的照片和第一张能确认收后裸地的照片。核实当季作物身份，证据不足时先存为待复核。

| 字段 | 判读含义 |
|---|---|
| `last_unharvested` 与 `first_harvested` | 前后照片界定的日期范围，采用相机当地标准时间 |
| `reference_date` | 首次裸地法下，第一次看到收后裸地的日期 |
| `harvest_date` | 实际作业日。有独立依据时填写，无法确定时留空 |
| `label_role` | 首次裸地记录标为 `validation_only`，只用于独立验证 |

先下载候选时段的逐日照片，再按[判读规则](docs/HARVEST_PROTOCOL_ZH.md)准备自己的 `review.json` 和 `label.json`。以下命令检查连续六天的证据。

```sh
uv run --locked phenocam-grits review review.json
uv run --locked phenocam-grits audit --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --season-id season_1
uv run --locked phenocam-grits annotate label.json
uv run --locked phenocam-grits export-labels --source network --site shangqiu --roi AG_1000 --year 2018
```

默认分享版 CSV 排除判读者、备注、本机路径和嵌套证据。对外分享前仍需检查站点编号与照片名。加 `--private` 可导出本地复核用完整档案。与卫星像元比较前，还要独立核查图像 ROI 对应的地面田块范围。

## 文档与引用

**[GRiTS 非商业软件许可 1.0](LICENSE)**　自有代码从本版（`0.1.0rc4`）起免费用于非商业科研、教学和个人项目。**禁止商用及有偿交付**，包括高校承接的有偿委托项目、企业内部商业运营和收费 API。旧版及第三方材料保留原有条款。

- **获取与处理** · [Look Rock 长时序](docs/LOOK_ROCK.md) · [商丘多年案例](docs/SHANGQIU.md) · [命令行使用说明](docs/USAGE_ZH.md)
- **结果与判读** · [实测与限制](docs/VALIDATION.md) · [照片判读规则](docs/HARVEST_PROTOCOL_ZH.md)
- **开发与维护** · [开发与测试](docs/DEVELOPMENT.md) · [隐私与安全](SECURITY.md) · [版本记录](CHANGELOG.md)

使用照片和观测数据时请遵守 [PhenoCam 署名要求](https://phenocam.nau.edu/webcam/fairuse_statement/)。首次裸地判读参考 [Xu 与 Zhu 的研究](https://doi.org/10.1016/j.rse.2026.115649)。
