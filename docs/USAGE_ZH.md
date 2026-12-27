# PhenoCam-GRiTS 使用说明

[中文首页](../README.zh-CN.md) · [判读规则](HARVEST_PROTOCOL_ZH.md) · [验收范围](VALIDATION.md)

## 先选一个长期数据目录

在仓库根目录使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.11 或更高版本。首次安装需要联网。公开版提供命令行和 Python 库。

```sh
uv run --locked phenocam-grits --help
uv run --locked phenocam-grits local-sites
```

- 目录选择优先级为子命令前的 `--data-root 路径`、环境变量 `PHENOCAM_DATA_ROOT`、用户主目录下的 `phenocam-grits-data`。同一项目请始终使用同一目录。
- 如已在独立环境安装 wheel，可用 `phenocam-grits` 替换下文的 `uv run --locked phenocam-grits`。NASA 下载另需安装 `earthaccess` 或在可信环境配置有效的 `EARTHDATA_TOKEN`。

## 选站和查看产品

```sh
uv run --locked phenocam-grits catalog --search shangqiu
uv run --locked phenocam-grits query --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25
```

1. 用 `catalog --agriculture` 筛选农田站点。知道编号时，可直接用 `query` 查询。ORNL 归档独立查询，无需先加载实时目录。
2. 日期采用相机当地标准时间，包含首日与末日。ROI 是相机画面中的区域，同一个 ROI 可能对应多个有效期不同的掩膜。
3. 用 `plan` 预览文件数、已知字节数、大小未知项、缺失产品和警告。确认范围后再下载。即使只选一天，归档影像也可能传输整个自然月的文件。

| `--products` 参数 | 文件与用途 |
|---|---|
| `gcc_1day`、`gcc_3day` | 逐日或三日汇总，可对照不同时间尺度 |
| `roistats` | 单张照片的颜色统计，具体列由上游决定 |
| `roi` | 定义表、掩膜和上游提供的叠加图 |
| `images` | 照片。Network 直接取回单张文件，ORNL 下载并保留整月包 |
| `transition_dates` | 若上游提供，则下载物候转折日期表，仅供本地查阅 |

Network 的 `midday` 取官方正午列表。ORNL 的 `midday` 从包内选择当地时间最接近 12 点的 RGB 文件，两者可能不同。核对日表的 `midday_gcc` 时，必须逐一匹配 `midday_filename`。使用 `--image-mode all` 可以提取全部时次，Network 每次最多选 31 天，每个选中日最多 200 张。规划时每个涉及的月份只解析一次。使用 `--image-step-days 3` 可从起始日每隔三天取样，间隔内的缺口仍然保留。

## 认证与续跑

Network 公开下载无需 NASA 账号。ORNL 物候与影像的元数据可以先查，受保护文件需使用自己的 [Earthdata Login](https://daac.ornl.gov/sign_in.shtml)。首次登录按官方提示完成应用授权。请在本机终端输入凭据，避免把密码和令牌写入命令示例、仓库、聊天或问题报告。

```sh
uv run --locked --extra earthdata phenocam-grits login
uv run --locked --extra earthdata phenocam-grits download V3_PLAN_ID
```

`login` 委托 earthaccess 交互登录并保存本机凭据。后续下载可读取个人 netrc，或使用环境中的 `EARTHDATA_USERNAME` 和 `EARTHDATA_PASSWORD`。已设置的 `EARTHDATA_TOKEN` 优先用于 NASA 受保护文件。过期时请更新或移除该变量。每位用户分别配置。

### Look Rock 站的长期覆盖

[Look Rock 案例](LOOK_ROCK.md)展示了如何只用 6 份日表统计 2000–2022 年的有效观测日，再按需提取 2020 年的 6 张正午照片。用 `timeline` 查看全站逐年覆盖，用 `process --roi DB_3000` 查看单一区域的绿度。原始照片与掩膜宽高比不同，若要从照片重算绿度，请使用下面的商丘案例。

### 商丘站的多年时序

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25 --products gcc_1day roi
uv run --locked phenocam-grits download TABLE_PLAN
uv run --locked phenocam-grits timeline --source network --site shangqiu --start-date 2018-01-01 --end-date 2026-12-25
```

首次运行请替换 `TABLE_PLAN`。省略 `--roi` 可统计本站本地所有逐日表。程序逐张核对 SHA-256，按日期和区域保留观测，按站点和日期去重计数。可附加 `--roi AG_1000` 查看单个区域。没有可用观测时状态为 `empty`。未下载日表、同一区域出现多份日表、日期重复或校验失败时停止并报告原因。

`daily.csv` 保留 `outlierflag_gcc_90`、`snow_flag` 和 `int_flag`。原表未提供或填为缺失的标志留空，原表的 0 保留为 0。`run.json` 的 `inputs[].qc_values` 分别统计窗口内有值的行数。分析前请对照[商丘多年案例](SHANGQIU.md)核实各表实际提供的质控信息。

### 商丘站六天的逐日样例

```sh
uv run --locked phenocam-grits plan --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --products gcc_1day roi images --image-mode midday
uv run --locked phenocam-grits download PLAN_ID
uv run --locked phenocam-grits process --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05
```

### Point Reyes 灌丛的月包样例

```sh
uv run --locked phenocam-grits plan --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30 --products gcc_1day roi images
uv run --locked --extra earthdata phenocam-grits download V3_PLAN_ID
uv run --locked phenocam-grits process --source ornl_v3 --site pointreyes --roi SH_1000 --start-date 2006-06-01 --end-date 2006-06-30
```

分别将占位符换成同一数据根中对应的计划编号。单独执行 `query` 可检查元数据，参数与 `process` 相同。为避免计划变更，重试请使用原编号。程序核对 URL、文件名和 SHA-256，v3 另核对 CMR 的字节数和摘要。已完成且校验通过的文件可以复用，损坏的已提取照片会从月包重新提取。单个未完成的文件需从头下载。写入同一数据根的任务请使用一个进程按顺序运行。

| 现象 | 建议 |
|---|---|
| HTTP 503、429 | 服务暂不可用或请求受限。程序会有限次重试并遵循服务端的重试提示。仍失败时先打开本地数据，稍后再刷新，避免密集重试 |
| 显示缓存日期 | 实时站点目录刷新失败。核对日期后再选站。缓存不能证明上游当前有文件 |
| 目录为空或缺少产品 | 先核对来源、日期、站点名和 ROI。未知大小项不能按零字节估算 |
| HTTP 401、403 或登录页 | 核对所选来源、账号、令牌有效性及授权。登录页面不会被当成数据文件 |
| v2 返回 404 | [物候](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1674)和[影像](https://daac.ornl.gov/cgi-bin/dsviewer.pl?ds_id=1689)访问受限。保留旧版，另建 v3 计划。未经核对不要拼接版本 |
| `partial`、`failed` 或 `interrupted` | 查看该任务的 `errors`，排查认证、网络或磁盘，随后用同一编号重新执行下载 |

## 本地数据结构

```text
phenocam-grits-data/
├── cache/                         # 元数据缓存
├── queries/                       # 来源与站点的最近查询
├── plans/                         # 用户确认下载前的计划
├── jobs/                          # 每次任务进度与错误
├── network/<site>/                # 在线来源
│   ├── raw/                       # CSV、掩膜和照片等原件
│   └── manifest.json              # 站点相对路径及校验值
├── ornl_v3/<site>/                # 冻结归档
│   ├── raw/                       # 包括整月影像包
│   ├── images/                    # 从包内筛出的照片
│   └── manifest.json
├── ornl_v2/<site>/                # 与 v3 隔离的历史版本
├── exports/<source>/<site>/timeline/<start>_<end>/<run>/
│   ├── coverage.csv               # 逐年、逐月有效观测日数
│   ├── daily.csv                  # 分区域的逐日记录及正午照片索引
│   └── run.json                   # 日期、日表校验值和计数
├── exports/<source>/<site>/<roi>/<start>_<end>/<run>/
│   ├── greenness.csv              # 绿度观测
│   ├── candidates.json            # 值得检查的变化
│   └── run.json                   # 时间窗、状态、行数和输入摘要
├── samples/                       # 筛选得到的候选站点年份
├── reviews/                       # 逐图判读原件
└── annotations/                   # 标签及 exports/ 下的 CSV
```

建议用 `--roi` 固定研究区域。每个 ROI 优先使用逐日表，其次为三日表、逐图统计。省略 `--roi` 时，若有多块区域，只有恰好一个区域有可用记录才会自动选取。其余情况请先用 `timeline` 查看日表覆盖，再明确指定区域。缺少输入校验值或文件发生变化时，先重新下载并核对清单。

`process` 支持跨十年以上的时间窗。照片审计仍应按季执行。摘要中的 `rows` 为窗口内总行数，`usable_rows` 为可用行数。`empty` 表示有序列文件但没有可用记录，原始无效行仍保留。`no_series_file` 表示未找到匹配的序列文件。每次导出都会新建独立目录。

`process` 在终端仅显示导出摘要、候选数和警告。`review`、`annotate` 返回精简记录，`audit` 返回审计结果。完整判读和标注保存在本机。终端仍可能显示本机路径、站点和照片文件名，分享前请检查。

## 搬迁与旧目录

停止写入后备份并完整复制数据根，保留原有来源和站点层级。新旧清单都可以在目标目录读取。以下命令先列出站点，再逐项核对旧清单中的路径、来源与校验值。将 `../camera-store` 改成实际目标路径。

```sh
uv run --locked phenocam-grits --data-root ../camera-store local-sites
uv run --locked phenocam-grits --data-root ../camera-store migrate --source network --site shangqiu
uv run --locked phenocam-grits --data-root ../camera-store migrate --source network --site shangqiu --apply
```

不加 `--apply` 只预览。旧清单升级时先在站点目录生成 `manifest-v1-*.bak`，再写入相对路径。后续下载更新旧清单也会保留备份。迁移只更新站点清单，历史标注和备份可能仍含本机路径。请勿将数据根整体公开。

## 判读与分享

请先按[判读规则](HARVEST_PROTOCOL_ZH.md)检查照片。填写自己的 `review.json` 和 `label.json`，示例格式见[合成样本](DEVELOPMENT.md#photo-reviews)。每张图片分别执行一次 `review`，再用 `audit` 检查同一季内的缺图、判读状态与文件校验值，最后提交标签。

```sh
uv run --locked phenocam-grits review review.json
uv run --locked phenocam-grits audit --source network --site shangqiu --roi AG_1000 --start-date 2018-09-30 --end-date 2018-10-05 --season-id season_1
uv run --locked phenocam-grits annotate label.json
```

导出时用数据来源、站点、区域和年份限定范围。

```sh
uv run --locked phenocam-grits export-labels --source network --site shangqiu --roi AG_1000 --year 2018
```

分享版保留日期、状态、作物、站点、ROI 和照片文件名等复核字段。命令行省略筛选条件会扩大范围。完整档案使用 `--private`，仅供内部审阅。分享前请核对日期、待复核记录、文件名及数据使用许可。详见[判读规则](HARVEST_PROTOCOL_ZH.md)及[隐私说明](../SECURITY.md)。
