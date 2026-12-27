<p align="center"><img src="assets/logo.svg" width="224" height="189" alt="PhenoCam-GRiTS"></p>
<p align="center">
  <em>用一台田间相机，追踪跨季节、跨年份的植被变化。</em><br>
  <em>统计有效观测日，从绿度曲线回看照片，分区域导出长时序。</em>
</p>
<p align="center"><a href="README.md">English</a> | <strong>简体中文</strong></p>
<p align="center">
  <a href="#快速开始"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/CLI-timeline-042566" alt="CLI time series"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/export-CSV%20%2B%20JSON-117971" alt="CSV and JSON export"></a>
</p>
<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-555555" alt="MIT license"></a>
  <a href="#选择数据源"><img src="https://img.shields.io/badge/PhenoCam-Network-236DA9" alt="PhenoCam Network"></a>
  <a href="#选择数据源"><img src="https://img.shields.io/badge/ORNL%20DAAC-v3.0-624BA3" alt="ORNL DAAC v3.0"></a>
</p>
<p align="center"><a href="#商丘示例">商丘案例</a> · <a href="#快速开始">快速开始</a> · <a href="#选择数据源">数据源</a> · <a href="#核验照片">核验照片</a> · <a href="#判读与导出">导出</a></p>

---

## 商丘示例

**商丘站有多少天的绿度数据可用？** 从 2018 年 1 月到 2026 年 12 月 25 日，5 个图像观测区域（ROI）共有 **1,346 条有效日记录，覆盖 988 个不同日期**。其中 358 天有多个区域同时观测。2022–2025 年的日表缺口在图中原样保留。

[![商丘站 2018–2026 年绿度和月度覆盖。下方展示 2018 年 AG_1000 逐日绿度曲线和每隔 60 天抽取的六张正午照片。](assets/shangqiu-timeline.zh-CN.png)](assets/shangqiu-timeline.zh-CN.png)

*本地 GUI 截图，仅供展示。公开版提供命令行和 Python 库。[商丘站照片及数据](https://phenocam.nau.edu/webcam/sites/shangqiu/)来自 PhenoCam Network 和南京大学 ESSI，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。照片已缩放，曲线已重绘。*

**绿度接近，田间景象却不同。** 2018 年 4 月 5 日和 8 月 3 日，逐日绿度（GCC）的第 90 百分位分别为 0.43412 和 0.43140。对照照片，4 月的绿色覆盖较均匀，8 月已能辨认出植株行列。导出时保留观测区域、日期和正午照片文件名，方便从曲线回到现场核对。

[复现九个年度的覆盖统计与六张照片核验 →](docs/SHANGQIU.md)

## 快速开始

使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.11 或更高版本。商丘站 Network 示例无需登录。先下载日表和 ROI 文件，再按需取回照片。

```sh
git clone https://github.com/ottoKae/PhenoCam-GRiTS.git
cd PhenoCam-GRiTS
uv run --locked phenocam-grits plan --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25 --products gcc_1day roi
```

核对文件数 `file_count`、已知字节数 `known_size_bytes`、未知大小项 `unknown_size_count` 和警告。将 `TABLE_PLAN` 换成返回的 `plan_id`，全程使用同一个数据目录。

```sh
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25
```

打开 `timeline` 返回的 `directory`。每次运行都会在 `exports/network/shangqiu/timeline/` 下新建独立目录。

| 文件 | 可以查看什么 |
|---|---|
| `coverage.csv` | 按年、月统计的站点有效日数，以及每年多区域同时观测的天数 |
| `daily.csv` | 每个区域逐日的原始绿度、质量标记、正午绿度和照片文件名 |
| `run.json` | 数据来源、起止日期、记录数和每张输入日表的 SHA-256 校验值 |

默认目录为用户主目录下的 `phenocam-grits-data`。可设置 `PHENOCAM_DATA_ROOT`，或在子命令前加 `--data-root 路径`。重跑同一计划会复用校验通过的文件，未完成的单个文件会重新下载。新建 Network 计划会刷新上游可能更新的表格和 ROI 文件。

## 核验照片

每隔 60 天抽取一张正午照片。将 `PHOTO_PLAN` 换成本次新计划的编号。脚本读取本地原件，为每张照片选择当时生效的掩膜。

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --roi AG_1000 --start-date 2018-02-04 --end-date 2018-12-01 --products images --image-mode midday --image-step-days 60
uv run --locked phenocam-grits download PHOTO_PLAN
uv run --locked python examples/shangqiu.py
```

10 月 2 日的日表汇总了 40 张照片，逐日 P90 为 **0.37639**。官方正午绿度为 **0.37263**，由同名照片重算得 **0.37262**。六张照片与对应正午值的最大绝对差为 **0.00003973**。[连续六天对照图](assets/shangqiu.zh-CN.svg)展示了两种绿度统计量的区别。

要导出单个区域的 2018 年完整曲线和候选变化时段，可运行

```sh
uv run --locked phenocam-grits process --source network --site shangqiu --roi AG_1000 --start-date 2018-01-01 --end-date 2018-12-31
```

`process` 输出 `greenness.csv`、`candidates.json` 和 `run.json`。绿度下降有助于筛选照片。仅凭这六张间隔两个月的照片，无法确定收获日期。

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

对同一田块、同一作物季，选择最后一张仍有站立作物的照片和第一张能确认收后裸地的照片。核实当季作物身份，证据不足时先存为待复核。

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

[使用说明](docs/USAGE_ZH.md) · [判读规则](docs/HARVEST_PROTOCOL_ZH.md) · [实测与限制](docs/VALIDATION.md) · [开发与测试](docs/DEVELOPMENT.md) · [隐私与安全](SECURITY.md) · [版本记录](CHANGELOG.md)

项目代码采用 [MIT 许可](LICENSE)。使用照片和观测数据时请遵守 [PhenoCam 署名要求](https://phenocam.nau.edu/webcam/fairuse_statement/)。首次裸地判读参考 [Xu 与 Zhu 的研究](https://doi.org/10.1016/j.rse.2026.115649)。
