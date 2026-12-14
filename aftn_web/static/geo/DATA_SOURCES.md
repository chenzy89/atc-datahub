# 珠三角卫星影像 / DEM 高程数据获取说明

> 适用：`3D 雷达视图` 的离线卫星底图与 3D 地理模型。
> 生成脚本：`scripts/build_prd_geo.py`（DEM/初版卫星图）、`scripts/build_prd_geo_hires.py`（60m DEM）、`scripts/build_prd_z13_single.py`（z13 单张贴图）、`scripts/calibrate_z13_offset.py`（配准偏差量化）；前端图层：`index.html` 的 `_addPrdGeoLayer()`。
> **运行时零外网请求**——所有数据在开发机下载、离线生成后随项目部署，适合空管内網环境。

## 一、合规红线（务必遵守）

| 类别 | 可用 | 禁用 |
|---|---|---|
| 底图 / 影像服务 | 天地图、腾讯地图、高德地图、百度地图 | Google Maps / Earth、Bing 海外版、Mapbox、OpenStreetMap 境外瓦片、Esri World Imagery 等无国内资质的第三方源 |
| 坐标系 | 天地图 CGCS2000（≈ WGS84，与本项目雷达/航迹坐标一致，**推荐**） | 腾讯/高德为 GCJ-02，直接叠加 WGS84 航迹会偏移数十至数百米，使用前必须纠偏 |

- 密钥（tk / key）必须由使用单位自行在官方开放平台申请，**不要写进代码、配置或提交到 Git**；本仓库不预置任何可用密钥。
- 政企 / 内网业务系统使用天地图服务接口需按官方要求取得授权；批量抓取瓦片离线部署前请确认服务条款、配额与审图号要求，并保留数据来源标注。
- 地理信息数据不得擅自转让、转借或公开传播；涉密数据不得在非涉密网络使用。

## 二、卫星影像（推荐：天地图影像底图）

- 官方服务说明：<https://lbs.tianditu.gov.cn/server/MapService.html>
- 影像底图：`img_w`（Web 墨卡托 EPSG:3857）/ `img_c`（经纬度 EPSG:4326）；影像注记 `cia_w` / `cia_c`；地形晕渲 `ter_w`。
- 密钥申请：<https://lbs.tianditu.gov.cn/authorization/authorization.html> → 注册并实名认证 → 控制台「应用管理」创建应用 → 取得 `tk`。
- 覆盖能力：全国 2.5 m 分辨率影像，300+ 城市建成区 0.6 m；珠三角（广州、深圳、珠海、香港、澳门）属高分辨率覆盖区。
- 建议范围：与 `config/trail3d.json` 的 `area` 保持一致 → **112.0°E ~ 115.0°E，21.5°N ~ 23.5°N**。

### 离线瓦片准备（在开发机完成）

1. 用 QGIS 添加 XYZ Tiles 连接（URL 中填入自己的 tk，不要外传）：
   `https://t0.tianditu.gov.cn/img_w/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=img&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk=<你的密钥>`
2. 「处理 → 工具箱 → 生成 XYZ 瓦片(目录)」，范围设为上述经纬度，缩放级别建议 **z=9~11**（z=10 覆盖该范围约几十张瓦片，够用且不触发限流）。
3. 输出目录结构为 `z/x/y.png`，交给 `build_prd_geo.py --tiles`。控制下载节奏，避免短时间大量请求触发配额限制。

> 备选：腾讯地图 / 高德卫星影像瓦片，需自行申请 key，并做 GCJ-02 → WGS84 纠偏后再与本系统航迹叠加。

## 三、DEM 高程数据（生成 3D 地理模型）

| 数据源 | 精度 | 格式 / 坐标系 | 获取 |
|---|---|---|---|
| 地理空间数据云 GDEMV3 30M（中科院，推荐） | 30 m | GeoTIFF，经纬度 WGS84 | <https://www.gscloud.cn/sources/index?pid=302>，注册后免费下载；高级检索按经纬度框选珠三角 |
| GDEMV2 30M / SRTMDEM 90M | 30 m / 90 m | GeoTIFF | 同上，作为备选 |
| 天地图三维地形服务 | — | 在线服务 | 需 tk 且运行时联网，内网不适用；仅作在线参考 |

- 珠三角涉及图幅约为 `N21~N24 / E112~E115`，按框选结果下载对应 GeoTIFF 即可（通常 4~9 幅）。
- **来源标注要求**：地理空间数据云数据须在使用成果中注明「数据来源于中国科学院计算机网络信息中心地理空间数据云平台(http://www.gscloud.cn)」，且未经许可不得转让或传播。请在 `prd_terrain.json` 的 `source` 字段中记录。
- 多幅 DEM 可先自行 mosaic 成一幅，或分别生成后合并；脚本当前接受单幅 GeoTIFF 或已裁切好的灰度 PNG。

## 四、生成与启用

```bash
pip install Pillow numpy rasterio

# 只有 DEM：生成 3D 地形 + 高程分级晕渲底图（无需申请任何 key，可先验证 3D 效果）
python scripts/build_prd_geo.py \
    --dem data/ASTGTM_N22E113.tif \
    --bounds 112.0 21.5 115.0 23.5 --size 512 \
    --source "DEM: 地理空间数据云 GDEMV3 30M (http://www.gscloud.cn)"

# DEM + 天地图影像瓦片：卫星影像替换海岸线地图
python scripts/build_prd_geo.py \
    --dem data/mosaic.tif --tiles data/img_w_tiles --zoom 10 \
    --bounds 112.0 21.5 115.0 23.5 --size 512 \
    --source "影像: 天地图 img_w (授权 tk 由本单位申请); DEM: 地理空间数据云 GDEMV3"
```

产物写入 `aftn_web/static/geo/`：`prd_heightmap.png`、`prd_relief.png`、`prd_satellite.png`（可选）、`prd_terrain.json`。

- **启用**：打开 3D 雷达视图时自动检测 `prd_terrain.json`，存在即生成带真实起伏的地形网格；若有卫星影像则自动隐藏原海岸线图层。
- **回退**：删除 / 改名 `prd_terrain.json` 即回到原有海岸线，无需改代码、无需重启服务（刷新页面即可）。
- **高度比例**：地形按真实米制，`terrain_exag` 默认 1.0；与航空器/空域使用的 `vert_exag`（当前 3）相互独立，避免山体被放大到失真。
- 生成资源仅放在本地项目目录，**不要**把密钥、瓦片原始下载脚本或大批量影像提交到公开仓库。

## 五、与现有资源的关系

| 资源 | 状态 |
|---|---|
| `static/coastline_prd.json` | 当前 2D/3D 海岸线（源自 `map/COASTLINE.txt`），无数据时继续作为底图 |
| `static/geo/gd_hk_mo_land_texture.png` 等 | 项目已有的 1:100 万广东+港澳陆地贴图（含海岛），可作为矢量/贴图备选，README 有接入示例 |
| `static/geo/prd_*` | 本方案新增的卫星影像 + DEM 地形，离线、可选、可回退；**2026-11-12 起卫星影像已落地，DEM 仍待单位账号下载** |

## 六、本机已落地的离线卫星影像（2026-11-12）

**当前状态：卫星图已启用，刷新 3D 雷达视图即可看到；运行时零外网请求。**

| 项目 | 内容 |
|---|---|
| 影像来源 | 高德地图卫星影像公开瓦片（合规白名单内，`style=6`，无需 key） |
| 覆盖范围 | 112.0~115.0°E / 21.5~23.5°N（与 `config/trail3d.json` 的 `area` 完全一致） |
| 层级 / 数量 | **z=12，1036 张瓦片**（2026-11-13 高清升级），全部下载成功、0 失败；初版为 z=10 / 108 张 |
| 瓦片存档 | `data/prd_tiles/amap/12/x/y.png` + `SOURCE.json`（已被 `.gitignore` 的 `data/prd_tiles/` 忽略，不入库、不进交付包） |
| 坐标配准 | 高德为 GCJ-02，下载脚本已做 **GCJ-02 → WGS84 纠偏重采样**（珠三角约东偏 519 m / 北偏 −330 m），输出图与本系统雷达航迹同为 WGS84 |
| 成品资源 | `static/geo/prd_satellite.png`（**4096×2730，18.8 MB**）、`prd_heightmap.png`、`prd_relief.png`、`prd_terrain.json`（四者尺寸一致） |
| 高程 | **暂无 DEM**：`prd_terrain.json` 中 `dem.flat=true`、高程 0~0 m，为平面卫星底图，**不伪造地形起伏** |

### 复现 / 更新命令

```bash
# 1) 下载瓦片并生成 WGS84 配准大图（仅第一次需要联网；已有缓存时可离线重跑）
#    注意代理连通性：本机可用代理为 http://127.0.0.1:2360（7897 已失效）
python scripts/fetch_prd_satellite.py --zoom 12 --size 4096

# 2) 无 DEM：生成平面卫星底图，并让 heightmap / relief / json 与影像尺寸一致
python scripts/build_prd_geo.py \
  --satellite aftn_web/static/geo/prd_satellite.png --size 4096 \
  --source "影像: 高德卫星影像公开瓦片 z=12 (内部离线测试用途, GCJ-02 已纠偏至 WGS84); DEM: 无"

# 3) 日后拿到 DEM（地理空间数据云 GDEMV3）后升级为真实 3D 起伏地形
python scripts/build_prd_geo.py \
  --dem data/GDEMV3_prd.tif \
  --satellite data/prd_tiles/amap/mosaic_wgs84.png \
  --bounds 112.0 21.5 115.0 23.5 --size 1024 \
  --source "DEM: 地理空间数据云 GDEMV3 30M (http://www.gscloud.cn); 影像: 高德卫星影像"
```

### 合规提醒（重要）

- 本次为**内部开发/测试用途**的小范围离线缓存。高德影像版权归原服务方所有；批量缓存与内网部署前请确认平台服务条款、审图号与署名要求。
- 生产 / 正式部署建议改用**本单位自行申请授权的天地图 `img_w`**（CGCS2000 ≈ WGS84，无需纠偏）：
  `python scripts/fetch_prd_satellite.py --provider tianditu --tk <本单位密钥>`；`tk` 只在进程内使用，**不写入任何文件、不打印、不入库**。
- 地理空间数据云 DEM 需注册登录后下载（免费），成果须标注「数据来源于中国科学院计算机网络信息中心地理空间数据云平台(http://www.gscloud.cn)」，不得擅自转让或公开传播。
- 瓦片原始缓存 `data/prd_tiles/` 不入库、不进交付包；成品 `static/geo/prd_*.png` 是团队共用资源，**会随同步交付包一起落位**（同步脚本已为其放行图片类排除规则）。

## 七、2026-11-13 高清升级与背景底图切换

### 清晰度

| 指标 | 初版（z=10） | 现行（z=12） |
|---|---|---|
| 瓦片数 | 108 | 1036（脚本 `total > 2000` 守卫内） |
| 成品尺寸 | 1024×683 | **4096×2730** |
| 每度像素 | 341 px | **1365 px**（4 倍线性 / 16 倍面积） |
| 文件大小 | 1.21 MB | 18.8 MB（PNG 无损） |

前端仍是 2 个三角形 + `depthTest=false` 的背景层，**不增加 draw call**，仅增加约 45 MB 纹理显存；运行时零外网请求。若交付包体积敏感，可转高质量 JPEG（约 4~6 MB），需同步改 `prd_terrain.json` 的 `texture` 及 `sync_to_w.ps1` / `apply_on_server.sh` 的 `prd_*.png` 放行规则。

### 三种背景（3D 雷达页左上方第三个按钮）

| 选项 | 底图 | 数据来源 |
|---|---|---|
| 高德卫星（默认） | `prd_satellite.png` | 合规白名单，离线成品 |
| 本机图片 | 使用者从本机选择的任意图片 | **仅存浏览器 IndexedDB，不进项目、不进交付包** |
| 海岸线 | 项目原有 `coastline_prd.json` / 陆地贴图 | 项目自带 |

模式记在 `localStorage['live3dBgMode']`，本机图片 Blob 记在 IndexedDB `atc3dBgLocal/bg`；未选图片时自动回落高德，不会空白。切换只作用于实时 3D 雷达视图；轨迹回放 3D 与兼容模式 2D 沿用原海岸线。

### 合规说明（重要）

`E:\VsCodeProjects\linux_spis\map\Apple Maps\` 下 `z/x/y.jpg` 是标准 XYZ 瓦片，z=11 共 6440 张、无空洞，覆盖 99.84~120.06°E / 17.98~27.06°N；珠三角需 234 张，可拼为 4608×3328。经分析：

- 内容是**地形/矢量填色底图**（地形晕渲、水系、地名、道路），并非卫星遥感影像；
- 来源为 Apple Maps，属本文档第一节与 `fetch_prd_satellite.py` 文件头明确列出的**禁用源**：无国内测绘资质与审图号、国界及行政区界绘法未经审核，且无坐标系元数据，与 WGS84 航迹叠加可能偏移。

因此拼图仅作为**本机参考图片**保留在 `E:\VsCodeProjects\linux_spis\map\Apple Maps\珠三角拼接_z11_4608x3328.png`，**不预置进项目、不进入 W 盘同步交付包、不由系统分发**。如需预览，请在 3D 页背景浮框选「本机图片」后自行选择该文件——这是使用者本机行为，系统不内置该数据。生产环境请改用本单位授权的天地图 `img_w`。


## 十、2026-11-20 z13 单张贴图（v3.7.28 → v3.7.29）

分块方案（v3.7.27）效果不理想，v3.7.28 改为**直接用一张 z13 影像做 3D 地形贴图**；v3.7.29 已彻底删除分块代码、脚本、瓦片与元数据，不再保留回退入口。不是把 2048 瓦片拼成巨图再贴：那样是 24576×18432，超过 WebGL 纹理上限；而是从 Level13 源 TIFF 按目标区裁切后一次性缩放到 12288×8867。

| 项目 | 内容 |
|---|---|
| 源数据 | `map/data/矩形区域/Level13/矩形区域.tif`（18432×13312，702MB，19.1m/px） |
| 裁切 | 112.0~115.0E / 21.5~23.5N → 源像素 (158,406)-(17636,13018) = 17478×12612 |
| 输出 | `static/geo/prd_z13_single.jpg`，12288×8867，26.4MB，JPEG q92；每像素约 25m（原 z12 底图约 80m/px） |
| 显存 | RGBA 416MB/视图；`prd_terrain.json` 设置 `no_mipmap=true`，不生成 mip 链，两套 3D 视图合计约 831MB |
| 配准 | 与 `prd_satellite.png` 同口径的 WGS84 经纬度线性映射；`scripts/calibrate_z13_offset.py` 用灰度梯度 phase correlation + NCC 精修，实测整体东/北偏移均为 0.000km（score=0.9965） |
| 用户微调 | 3D 背景浮框中「z13校正 东/北 ___ km」，正值向东/向北，存 `localStorage`，刷新后保留；z12 模式下自动归零 |
| 切回 z12 | 3D 背景浮框勾选「z12轻量」即切到 `prd_satellite.png`（4096×2730，43MB/视图），再取消勾选回 z13；**用户操作，不需要改代码或重启** |

**限制**：源 TIFF 在东侧海域存在一条斜向色差带（不同影像批次拼接痕迹），单张贴图会完整呈现；这不是生成脚本引入的错误。生产部署仍须替换为已授权的影像源后重新生成。

```
python scripts/build_prd_z13_single.py            # 默认 12288 宽
python scripts/build_prd_z13_single.py --width 8192  # 核显卡顿时降到 8192 宽（约 185MB/视图）
python scripts/calibrate_z13_offset.py            # 重新量化 z13 相对 z12 的平移偏差
```
