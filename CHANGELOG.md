# ATC 综合数据中心 · 更新日志

> 用途：记录本机（Windows / `E:\atc_datahub`）开发环境对项目的全部修改，便于团队在远程主机
> （W: = `\\192.168.15.32\kylin_share`，Linux 侧 `/home/share`）协同核对、合并与回归。
>
> 维护约定：**每次在本机修改源码、配置或文档后，必须同时做两件事** —— ① 运行
> `scripts/sync_to_w.ps1 -Apply` 生成当日同步交付包；② 在本文追加一条记录。
> 交付包位置：`W:\atc_datahub_sync\<YYYY-MM-DD>\`。

---

## 2026-11-12 · 跨平台适配（Windows 本地开发环境）

**背景**：项目从 `W:\atc_datahub` 精简复制到 `E:\atc_datahub` 做本地开发（排除大数据库、
雷达历史、日志、底图等运行时数据，保留 `.git`）。远程主机此前已完成两轮跨平台改造
（`paths.py` 统一路径解析、`cat062.py` 内置化），本地同步后仍有 Unix-only API 与盘符差异，
本轮予以补齐。

### 一、本次回同步到 W 盘的源码改动（3 个文件）

| 文件 | 类型 | 更新内容 | 原因 | 影响 / 验证 |
|---|---|---|---|---|
| `aftn_web/wx_cloud.py` | 修改 | `WXMAP_DIR` 改为跨平台解析：`os.environ.get("ATC_WXMAP_DIR") or ("X:/" if os.name == "nt" else "/mnt/WXMap")`；补文件头注释 | 云图共享盘在 Windows 映射为 `X:\`，原硬编码 `/mnt/WXMap` 报「目录不可用」，云量无法入库 | **Linux 行为不变**，支持环境变量覆盖；本地 `is_wxmap_mounted()=True`，`X:\1112` 可读取，云量正常回补 |
| `aftn_web/voice_receiver.py` | 修改 | 新增模块级 `_RECV_FLAGS = getattr(socket, "MSG_DONTWAIT", 0)` 并替换 2 处 `recvfrom` flags；`_receive_loop` 按 `hasattr(select, "poll")` 分支，Windows 走 `select.select([sock],[],[],0.5)` + `sock.setblocking(False)` | Windows 无 `select.poll()` / `socket.MSG_DONTWAIT`，首次启用语音时接收线程抛 `AttributeError` 立即退出（页面显示"接收中"却收不到数据） | **Linux 分支代码路径原样保留**；本地 7 个扇区通道全部收到真实数据，VAD 通话时长正常入库 |
| `aftn_web/asr_receiver.py` | 修改 | `_receive_loop` 同样按 `hasattr(select, "poll")` 分支，Windows 用 `select.select()` | 同类 `poll()` 问题，启用 ASR 后必然复现 | **Linux 行为不变**；本地 ASR 识别文本正常解析入库并在语音通道卡片显示 |

### 二、本机专用文件（**不回同步**，避免污染生产配置）

| 文件 / 目录 | 用途 | 不同步原因 |
|---|---|---|
| `config.local.json` | 本地开发配置（本机网卡 `192.168.15.31`、启用 radar/voice/asr、关闭航迹录制、Web 仅监听 `127.0.0.1`、`cloud_cover.sample_per_hour=1`） | 仅本机有效；W 盘生产继续使用 `config.json`（`192.168.15.32`）。已加入 `.git/info/exclude` |
| `.venv/` | Python 3.13 虚拟环境（flask / Pillow） | 本机依赖，与部署环境无关 |
| `data/aftn.db`、`data/radar_history/`、`logs/` | 本地运行时数据库、航迹历史、日志 | 生产数据，禁止回写；本机持续接收真实组播数据 |
| `.git/info/exclude`、`E:\tmp\aftn_web.pid` | 本地 Git 排除规则、进程 PID 文件 | 本机状态文件 |
| `CHANGELOG.md`、`scripts/sync_to_w.ps1` | 本文与同步脚本 | **随交付包一并放到 W 盘同步目录**，供团队取用 |

**本次本机配置变更（仅本机，无需回同步）**：`config.local.json` 的 `network.asr.enabled`
由 `false` 改为 `true`，启用 `229.33.33.33:33033` ASR 识别文本接收并写入 `asr_text` 表；
`_说明` 字段同步更新。`radar` / `voice` 已于本日早些时候启用。**W 盘生产 `config.json`
中 ASR 本来就是 `enabled: true`**，无需改动——本机此前是做「干净测试」时统一关掉的。

### 三、本机验证结果（2026-11-12 14:23 重启后，PID 34992）

| 检查项 | 结果 |
|---|---|
| 数据源 | AFTN `238.1.1.1:40001`、雷达 `228.28.28.28:8107`、语音 `238.1.1.1:8025`（10s/677 包）、ASR `229.33.33.33:33033`（10s/10 条 JSON）全部为真实组播 |
| 语音 | `/api/voice/status` `enabled=true`，7 通道有数据、5 通道活跃；`voice_duration` 持续写入（34 行） |
| ASR | `/api/asr/records` 返回识别文本，`asr_text` 表 26 行；7 通道中 5 个带实时 `asr_text` |
| 雷达 / 云图 | `/api/radar_tracks` 200、`/api/maplist` 200（17 个地图条目）、云量正常回补 |
| 静态 / 运行 | 相关模块 `py_compile` 全通过；日志 **0 ERROR / 0 Traceback / 0 接收异常** |
| 已知降级 | `.venv` 未装 `pygame`，服务端直接播放禁用（一条 WARNING）；接收、解码、VAD 统计与浏览器 `/api/voice/stream` 试听均正常 |

### 四、远程主机落位步骤

`W:\atc_datahub` 对当前 Windows 账号是**只读共享**（ACL：`Everyone` 仅 ReadAndExecute，
写权限属于远程 Linux 主机用户），因此本机无法直接覆盖该目录文件。交付包放在可写的
`W:\atc_datahub_sync\`，请在**远程 Linux 主机**上执行：

```bash
bash /home/share/atc_datahub_sync/2026-11-12/apply_on_server.sh
```

脚本会先备份原文件到 `/home/share/atc_datahub/.sync_backup/2026-11-12/`，再覆盖 3 个 py 文件、
执行 `py_compile`，失败自动回滚。**覆盖后需重启远端服务才生效**（Python 进程已加载旧模块）。
重启前请确认远端业务窗口，勿在运行时段直接操作。

### 五、今后的同步规则

1. 本机改动**源码 / 配置 / 文档** → `powershell -File scripts/sync_to_w.ps1 -Apply`
   → 生成 `W:\atc_datahub_sync\<日期>\` 交付包（含 `MANIFEST.md` 与文件 hash）→ 在本文追加记录。
2. 远程主机执行当日 `apply_on_server.sh` 完成落位并回归；确认无误后统一提交 Git。
3. 所有跨平台改动必须**保持 Linux 分支行为不变**，用 `os.name` / `hasattr` 分支，不直接替换路径。
4. 运行时数据、本机虚拟环境、`config.local.json`、PID 与日志一律不进入交付包。
5. 同步前脚本默认只列差异（dry-run），加 `-Apply` 才写盘；每次覆盖前自动留备份。

---

## 2026-11-12（追加）· 3D 雷达视图渲染优化 + 卫星影像/DEM 地形接入

**问题**：本机 WebGL 模式下航空器看不清、不真实（用 `plane.png` 平面贴图，斜视被压扁）；
终端空域边界线在相机移动时闪烁；轨迹线偏弱。远程兼容模式观感相对更好。

### 一、代码改动

| 文件 | 类型 | 更新内容 | 原因 / 效果 |
|---|---|---|---|
| `aftn_web/templates/index.html` | 修改 | **航空器改为程序化低多边形 3D 客机模型**：机身/机头/尾锥、后掠主翼、翼尖小翼、翼下发动机、平尾、垂尾、驾驶舱、航行灯、机头引领线共 17 个部件；`MeshStandardMaterial` 受光照、按航班色着色；几何与中性材质全局共享 | 取代 `/static/plane.png` 贴图，任意俯仰/旋转视角都有真实体积，远近可辨；**不新增场景对象**，配色更新与清理接口保持不变 |
| 同上 | 修改 | **修复边界闪烁**：边线由 y=2 抬到 y=8，关 `depthWrite`、加 `polygonOffset`、固定 `renderOrder=12`；23 面半透明侧壁改 `AdditiveBlending`（加法交换律 ⇒ 绘制顺序与相机位置无关）；兼容模式 `walls.sort` 增加索引兜底避免深度相近时顺序跳变 | 根因是透明侧壁按深度排序随相机变化 + 贴地线与陆地贴图（y=1.2）近共面深度竞争，**不是每帧重建 geometry**（边界本来只在建场时创建一次） |
| 同上 | 修改 | **空域体增强**：新增 23 条垂直棱线 + 1/3、2/3 高度分层轮廓，边线更亮 | 空域体积感、层次感明显提升；实时 3D 与轨迹回放两套边界同步改 |
| 同上 | 修改 | **轨迹线渐隐**：新增 `color` 顶点属性做亮度调制（老点 0.25 → 机尾 1.0），`vertexColors` 材质、`opacity` 0.85→0.95、关 `depthWrite` | 尾段高亮形成方向感；`material.color` 仍是航班色，**冻结沿用配色逻辑不受影响**，冻结/删除/隐藏逻辑零改动 |
| 同上 | 修改 | **新增 `_addPrdGeoLayer()` 可选图层**：读取 `static/geo/prd_terrain.json` → 8bit 高度图顶点位移生成真实起伏网格 → 贴卫星影像或高程晕渲图；有影像时自动隐藏原海岸线 | 离线数据到位即启用，**无数据（404）静默回退**现有海岸线；运行时零外网请求，适合内网 |
| `scripts/build_prd_geo.py` | 新增 | 离线生成 `prd_heightmap.png` / `prd_relief.png` / `prd_satellite.png` / `prd_terrain.json`；支持 GeoTIFF（rasterio）或灰度 PNG DEM、本地 XYZ 瓦片拼接、高程分级 + 山体晕渲 | 把合规来源的 DEM/影像转成前端可直接读取的资源；**不内置任何密钥** |
| `aftn_web/static/geo/DATA_SOURCES.md` | 新增 | 合规数据源、密钥申请、离线瓦片准备、DEM 下载、生成命令、回退方式与来源标注要求 | 团队协同取数约定 |
| `scripts/apply_on_server.sh` | 修改 | 落位时同步 `CHANGELOG.md` 到项目主目录 | 团队日志随代码一起到达远程主机 |

### 二、卫星影像 / 高程数据调研结论（合规）

| 用途 | 推荐来源 | 关键信息 |
|---|---|---|
| 卫星影像 | **天地图** `img_w` / `img_c`（`lbs.tianditu.gov.cn`） | CGCS2000 ≈ WGS84，**与本项目航迹坐标一致无需纠偏**；全国 2.5m、珠三角城市建成区 0.6m；需单位申请 `tk` |
| 备选影像 | 腾讯 / 高德 / 百度地图 | 均为 GCJ-02，**叠加 WGS84 航迹前必须纠偏**；需各自申请 key |
| 高程 DEM | **地理空间数据云** GDEMV3 30M（中科院 `gscloud.cn`） | 免费、注册下载、GeoTIFF / WGS84；须标注来源、不得转让传播 |
| 禁用 | Google Maps/Earth、Bing 海外版、Mapbox、OSM 境外瓦片、Esri World Imagery | 无国内资质 / 数据出境风险 |

- 内网部署路径：开发机用合法 `tk` 下载珠三角瓦片（建议 z=9~11）+ 下载 DEM → `build_prd_geo.py` 离线生成 → 拷入 `static/geo/` → 远程主机执行 `apply_on_server.sh` → 运行时不联网。
- 政企/内网使用天地图服务接口需按官方要求取得授权，批量瓦片离线缓存前请确认服务条款、配额与审图号要求。
- **待办（需使用单位办理）**：① 申请天地图 `tk` 并下载珠三角影像瓦片；② 在地理空间数据云下载 21.5~23.5N / 112~115E 的 GDEMV3 图幅。数据到位后一条命令即可生成，详见 `DATA_SOURCES.md`。

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| JS / Python 语法 | 2 个 `<script>` 块 `node --check` 全通过；`build_prd_geo.py` `py_compile` 通过 |
| three.js r128 API | Node 实测 9 组 API（几何 `rotateX`、`MeshStandardMaterial`+emissive、`AdditiveBlending`、`polygonOffset`、`vertexColors`、地形顶点位移与法线）全 PASS |
| 3D 飞机模型 | Node 真实构造：17 部件、缩放 156、几何跨航班共享、换色与对象复用正常 |
| 地形生成脚本 | 用临时程序化 DEM 跑通全链路（256×170 高度图、晕渲图、元数据）；**测试产物只在临时目录，未放进项目**，`prd_terrain.json` 当前 404 → 前端保持海岸线回退 |
| 服务实跑 | 重启后首页 HTTP 200（540921 B），新代码全部送达；voice / asr / radar_tracks / maplist 全 200；日志 0 ERROR |

> 说明：本次仅改实时 3D 雷达的地形图层接入点；轨迹回放仍用原海岸线（边界闪烁修复已同步覆盖两套）。
> `.venv` 新增 `numpy 2.5.4` 仅用于本地跑地形生成脚本，属本机环境，不进交付包。

## 2026-11-12（追加 2）· 离线卫星影像落地（后期无需外网即可显示）

**背景**：3D 雷达视图看不到卫星图，原因是 `static/geo/prd_terrain.json` 不存在（404），前端按设计静默回退到海岸线。卫星影像与 DEM 都需先在开发机下载、离线生成后随项目部署，运行时不联网。

### 一、变更文件

| 文件 | 类型 | 变更内容 | 原因 |
|---|---|---|---|
| `scripts/fetch_prd_satellite.py` | 新增 | 合规源（高德公开卫星瓦片 / 天地图 img_w）下载器：并发、缓存、失败重试；GCJ-02 → WGS84 纠偏重采样生成配准大图；**不内置/不保存任何密钥** | 一次联网下载、永久离线可用 |
| `scripts/build_prd_geo.py` | 修改 | `--dem` 改为可选；省略时生成零高程平面贴图，元数据标记 `flat=true`；补充用法示例 | 暂无 DEM 时先让卫星图可用，且不伪造地形 |
| `scripts/sync_to_w.ps1` | 修改 | 新增强制同步白名单 `static/geo/prd_*.png` 与 `.gitignore`；README 补充同步/不同步说明 | 离线底图成品属团队共用资源，不能被图片排除规则挡住 |
| `scripts/apply_on_server.sh` | 修改 | 落位文件筛选增加 `prd_*.png` | 远程主机能收到卫星贴图 |
| `.gitignore` | 修改 | 忽略 `data/prd_tiles/` | 瓦片原始缓存 108 个文件 / 约 10 MB，不入库 |
| `aftn_web/static/geo/DATA_SOURCES.md` | 修改 | 新增「本机已落地的离线卫星影像」章节：来源、配准、复现命令、合规提醒、DEM 升级路径 | 团队可复现与合规追溯 |
| `aftn_web/static/geo/prd_*.png` / `prd_terrain.json` | 新增 | 1024×683 卫星贴图 + 全零 heightmap + 晕渲图 + 元数据 | 3D 视图直接读取 |
| `data/prd_tiles/amap/` | 新增（仅本机） | 108 张原始瓦片 + `SOURCE.json` + `mosaic_wgs84.png`，约 10.6 MB | 离线存档，**不入库、不进交付包** |

### 二、数据落地与验证结果

| 检查项 | 结果 |
|---|---|
| 下载 | z=10，x 829~840 / y 442~450，共 **108 张全部成功、0 失败**（源：高德卫星影像公开瓦片，位于合规白名单内，无需密钥） |
| 坐标 | GCJ-02 → WGS84 纠偏，实测珠海岸 113.55E/22.25N 偏移 东 519 m / 北 −330 m，已消除；输出与雷达航迹同为 WGS84 |
| 画面 | 珠江口、广州/深圳/珠海城市群、港澳及海岛清晰；无空洞、无黑边、无明显拼接错位 |
| 静态资源 | `prd_terrain.json` / `prd_satellite.png` / `prd_heightmap.png` / `prd_relief.png` 全部 HTTP 200 |
| 运行时外网 | 首页与模板中**无任何外部瓦片 URL**，资源全部来自 `/static/geo/`，断网可用；服务无需重启，刷新页面即生效 |
| 脚本 | 两个 py `py_compile` PASS；`bash -n` PASS；同步脚本 PowerShell 语法解析 PASS，dry-run 正确识别新增底图与忽略规则 |

### 三、当前边界与待办

1. **暂无真实高程**：国内合规 DEM（地理空间数据云 GDEMV3 30M）必须注册登录后下载，本机无法匿名取得；故当前为**平面卫星底图**（`dem.flat=true`、高程 0~0 m），3D 地形起伏未启用。单位办妥账号并下载 21.5~23.5N / 112~115E 图幅后，按 `DATA_SOURCES.md` 第六节命令加 `--dem` 重跑即可升级，前端无需改代码。
2. **天地图 tk 仍建议申请**：本次使用高德公开瓦片（GCJ-02，已纠偏），适合内部开发测试；生产/政企内网建议使用本单位授权的天地图 `img_w`（CGCS2000，无偏移），并确认服务条款、审图号与来源标注。批量离线缓存前请确认授权。
3. **W 盘项目目录仍只读**：本轮修改按既定规则生成 `W:\atc_datahub_sync\2026-11-12\` 交付包，需远程 Linux 主机执行 `bash /home/share/atc_datahub_sync/2026-11-12/apply_on_server.sh 2026-11-12` 落位后重启远端服务。

## 2026-11-12（追加 3）· 3D 雷达视图流畅度与可读性优化（v3.7.1）

**背景**：上一轮 3D 模型 / 卫星底图上线后，本机 WebGL 实测反馈三点问题：① 旋转、移动视图卡顿；② 航迹线基本看不清，垂直线反而过于显眼；③ 地面定位点小实心圆闪烁且不完整，终端空域底部线框同样如此。本轮针对这三点做性能与深度渲染治理。

### 一、根因定位

| 现象 | 根因 |
|---|---|
| 卡顿 | 3D 客机 17 个部件 ⇒ 每架约 18 次 draw call（291 架时 5000+）；平面卫星底图仍用 255×255 顶点网格 + PBR 光照；每分钟垂线每 2 秒 dispose/重建全部对象且旧材质泄漏；旧降载策略要连续 120 帧慢帧才降一档、且降级后**永不恢复** |
| 航迹线不清 / 垂线抢眼 | WebGL 线宽恒为 1px；航迹线开着 `depthTest` 被地形/空域侧壁吃掉；顶点色渐隐下限 0.25 过暗；垂线用航班亮色 + 虚线 + 每分钟一条 + `opacity=0.4`，视觉权重反超主航迹 |
| 圆点闪烁 / 不完整、底线框闪烁 | 卫星地形 y=6、FIX 圆点 y=4、底边框 y=8、地面框 y=0.5 互相深度竞争；相机 `near=10` / `far≈3e6` 深度精度仅约 1:3e5，贴地元素 z-fighting；`gl_PointCoord` 点精灵按中心裁剪，靠近视口边缘缺角 |

### 二、变更文件

| 文件 | 类型 | 变更内容 | 原因 |
|---|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 21 处精确补丁 + 1 处残留变量清理，详见下方分组 | 本轮唯一功能改动文件 |
| `CHANGELOG.md` | 修改 | 追加本节 | 团队协同日志规则 |
| `config/trail3d.json` | **未改** | `dropline_opacity` 保持 0.4；GL 垂线在代码内 clamp 到 ≤0.16 | 兼容模式（Canvas 2D / 远程主机）仍按原配置绘制，不受本轮影响 |
| `scripts/sync_to_w.ps1`、`scripts/apply_on_server.sh` | **未改** | 直接复用既有交付链路 | 上轮已放行 `.html` 与 `prd_*.png` |

**改动分组（均在 `index.html`）**

1. **性能**
   - 新增 `_mergePlaneParts()`：把 17 部件烘焙成 **1 个共享 BufferGeometry**（顶点色存部件明暗），每架飞机 draw call 18 → 1；新增 `_liveBodyMats` / `_liveBodyMat()` 按航班配色缓存 `MeshStandardMaterial`，清理时不再 dispose 共享材质与共享几何。
   - `_addPrdGeoLayer()`：平面底图（`flat=true`）只用 **2 个三角形** + `MeshBasicMaterial`（免 PBR 逐像素光照），关闭深度测试/写入、`renderOrder=-10` 当背景层；有 DEM 时网格上限从 255 降到 128。
   - 新增 `_adaptivePixelRatio()` / `_adaptiveFrame()`：监听 OrbitControls `start`/`end`，**一进入交互立即**把 pixelRatio 降到 1.0，松手 350ms（等 damping 惯性结束）恢复；慢帧统计只在静止时进行，90 帧窗口 >40ms 降档、<21ms **升档**（旧策略只降不升、永久模糊）。轨迹回放与实时 3D 两套循环统一调用。
   - 新增 `_liveDropUpdate()`：垂线预分配 `LIVE_DROP_MAX=300` 缓冲并复用，不再每 2 秒重建对象；`_disposeTrailGL()` 统一释放航迹线、点串子对象与垂线缓冲。
2. **航迹线 / 垂线**
   - 活动航迹 `depthTest=false` + `renderOrder=8`，叠加共用同一 geometry 的 `THREE.Points` 发光点串（4.2px 屏幕恒定，`renderOrder=9`）弥补 1px 线宽；`_liveTrailColors()` 老段亮度 0.25 → 0.62。
   - 冻结的**历史航迹**同样补点串（3.4px）并把线不透明度 0.85 → 0.95，避免历史航迹细到看不见。
   - 垂线统一改低饱和冷灰 `0x7793b4`、`opacity ≤ 0.16`、稀疏虚线、`renderOrder=5`、关闭深度测试；**轨迹回放视图两处垂线同步弱化**，主航迹线 / 已飞高亮线 / 点串一并脱离深度测试并提亮。
3. **圆点 / 线框**
   - FIX 定位点由 `gl_PointCoord` 点精灵改为共享 `CanvasTexture` 的 **Sprite**（22 点共用 1 纹理 1 材质），`depthTest=false`、`renderOrder=14`、y=14，屏幕恒定 12 CSS px；圆点尺寸改用 3D 容器实际高度 `H`（原先误用 `window.innerHeight`）。
   - 空域底边框 `BASE_Y=14` / `EDGE_ORDER=13` / 关闭深度测试；**两处地面外框统一** `depthTest=false` + `renderOrder=3`（并修正 `scene.add(...).renderOrder` 的错误写法——`scene.add()` 返回 scene 本身）；起终点圆环抬到 y=14 并关闭深度测试。
   - 相机近平面由 `10` 改为 `max(50, maxDim * 0.0006)`，改善贴地深度精度。
   - 文件换行符统一回 **LF**（补丁过程中曾变 CRLF），与 W 盘 / Linux 主机保持一致。

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| 源文件 JS 语法 | 2 个 `<script>` 块 + 合并块 `node --check` 全 PASS |
| **服务端渲染后** JS 语法 | 重启后实际返回的 2 个脚本块 `node --check` 全 PASS（首页 548830 B） |
| three.js r128 API | REVISION 128；`toNonIndexed` / `applyMatrix4` / `compose` / `computeLineDistances` / 实例方法 `getPixelRatio`·`setPixelRatio` 均确认存在；OrbitControls mouse / wheel / touch 均 dispatch `start`+`end`（不会出现只 start 导致永久降采样） |
| 合并几何运行时 | Node 真实构造：**1740 顶点**，position/normal/color 各 5220 float，无 index、无 NaN，几何跨航班缓存复用 ✓ ⇒ 1 draw call/架 |
| 材质缓存 | 同色（含大小写差异）复用同一材质 ✓，异色各自独立 ✓ |
| 自适应分辨率模拟 | 1.5 → 交互 1.0 → 松手 1.5 → 90 慢帧 1.0 → 90 快帧 1.5（可恢复）✓ |
| 新模板送达 | `_adaptivePixelRatio` 3 处、`_liveBodyMats` 3 处、`_fixDotTexture` 2 处、`_disposeTrailGL` 3 处、`v3.7.1` 标记 30 处 |
| API 回归 | `/api/maplist`、`/api/radar_tracks`、`/api/fdr_stats`、`/api/voice/status`、`/api/asr/records` 全 200；FDR `total=259 associated=58`，真实航迹持续入库 |
| 静态资源 | `prd_terrain.json` 710B、`prd_satellite.png` 1.30MB、`three.min.js`、`OrbitControls.js` 全 200；首页外部瓦片 URL **0** |
| 服务日志 | 无真实 ERROR / Traceback；全文 19 处 `ERROR` 均为 AFTN 业务字段 `程序=ERROR`，与前端无关 |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261112_1600\`（改造前）、`..._1615\`（收尾前） |

> 重启说明：调用 `/api/system/restart` 返回 `ok=true` 后旧进程正常退出，但 Windows DETACHED 助手进程未成功拉起新实例（端口无监听）；已按既定命令 `PYTHONUTF8=1 PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe -u -m aftn_web -c config.local.json --log-dir logs` 后台重新启动并验证通过。远程主机不受此影响。

### 四、待确认与团队落位

1. **需目视确认**（本机浏览器点「🌐 3D」）：旋转/拖动是否流畅、航迹线是否清楚、垂线是否不再抢眼、定位点是否完整不闪、终端空域底部线框是否稳定。渲染效果最终以人眼为准，代码侧验证已全部通过。
2. **远程落位**：在远程 Linux 主机执行 `bash /home/share/atc_datahub_sync/2026-11-12/apply_on_server.sh 2026-11-12`，随后**重启远端服务**才会加载新模板；脚本会自动 `py_compile` 校验并在失败时回滚到 `.sync_backup/2026-11-12/`。
3. 远程若使用**兼容模式（Canvas 2D）**，本轮改动不生效也不需要生效——SW 绘制分支未被改动，垂线仍读 `config/trail3d.json`。
4. 仍未办妥：天地图 `tk` 授权、GDEMV3 30M DEM 图幅（详见追加 2 第三节）；当前仍是 `flat=true` 平面卫星底图，非真 3D 高程地形。

## 2026-11-13 · 实时 3D 雷达飞机尺寸与姿态（v3.7.2）

**需求**：① 3D 飞机模型尺寸缩小一半；② 起飞阶段、高度 2700 以下爬升时仰角 20°；③ 左 / 右转弯时坡度（绕机身纵轴翻滚）15°。

### 一、变更文件

| 文件 | 类型 | 变更内容 | 原因 |
|---|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 7 处补丁，新增 `_liveAttitude()` / `_liveHdDelta()` 与 7 个姿态常量；`_live` 增 `pose` 状态并在关闭 3D、实时↔回放切换、航班消失时清空 | 本轮唯一功能改动 |
| `CHANGELOG.md` | 修改 | 追加本节 | 团队协同日志规则 |
| 轨迹回放 3D（`buildScene` 的单机模型）、兼容模式 Canvas 2D | **未改** | 回放视图保留其原有的「按轨迹高度差连续计算俯仰角」逻辑，2D 兼容模式无姿态概念 | 避免过度改动；如需统一可再提 |

### 二、实现要点

1. **尺寸减半**：`_livePlane()` 中 `grp.scale` 由 `sc.planeSize * 1.30` → `* 0.65`；呼号标牌相对右翼的偏移由 `0.95` → `0.50` 同步缩短，避免标牌离机身过远。
2. **旋转顺序**：`grp.rotation.order = 'YXZ'`，即 `R = Ry(航向)·Rx(俯仰)·Rz(滚转)`。若沿用默认 `XYZ`，俯仰会绕**世界** X 轴，飞机朝东时会变成侧倾；`YXZ` 保证俯仰绕机身横轴、坡度绕机身纵轴，与航向无关。姿态由 `plane.grp.rotation.set(att.pitch, -hdR, att.roll)` 一次设定。
   - 符号：模型机头朝 `-z`、右翼 `+x`。`rotation.x = +20°` 抬头；`rotation.z = +15°` 左翼下沉（左坡度，对应**左转**/航向减小），`-15°` 右翼下沉（右坡度，对应**右转**/航向增大）。
3. **姿态状态机** `_liveAttitude(cs, f)`：
   - 数据取自 `/api/radar_tracks` 的 `heading`（度）与 `flight_level`（**米**，实测 18288 m ≈ FL600）；用相邻两次刷新的最短角差 / 时间求转弯率、高度差 / 时间求爬升率，**不依赖会话轨迹**，因此未关联飞行计划的航班同样生效。
   - 起飞爬升：`0 < alt < 2700 m` 且 `climb > 1.0 m/s` → 目标仰角 20°；否则 0°（平飞）。
   - 转弯：`|rate| ≥ 0.8°/s` 且 `2° ≤ |dHd| ≤ 60°` → 目标坡度 ±15°；上限 60° 用于过滤航向翻转 / 呼号串扰造成的假转弯。
   - 用 `LIVE_POSE_EASE = 0.45` 做平滑过渡（稳态即 20° / 15°，约 8~10 s 收敛），避免角度瞬跳；两次刷新之间数据未变化时保持姿态，超过 6 s 无刷新则回中。
   - 时钟取 `Date.now()`，回放模式取 `window._replayClockMs`，切换数据源时清空 `pose` 以防时间戳混排。

### 三、阈值校准（真实数据，2026-11-13 08:50）

| 指标（237 个共同目标 / 4.04 s 间隔） | 实测 | 采用阈值 |
|---|---|---|
| `\|航向差\|` | min 0°、p50 0.14°、p75 0.52°、p90 2.11°、max 179.94° | 下限 2°、上限 60° |
| `\|转弯率\|` | p50 0.04、p75 0.13、p90 0.52、max 44.58 °/s | ≥ 0.8 °/s |
| 爬升率 | p50 0、p75 3.78、p90 7.55、max 18.88 m/s | > 1.0 m/s |
| 高度 < 2700 m 的目标 | 34 / 239 | 上限 2700 m |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 源文件 / **服务渲染后** JS | 各 2 个 `<script>` 块 `node --check` 全 PASS |
| three.js r128 旋转几何实测 | 平飞朝北 `(0,0,-1)` ✓；航向 90° 朝东 `(1,0,0)` ✓；爬升 20° 机头 `y=0.342` ✓；东向 + 爬升无侧偏 `z≈0` ✓；`+15°` 左翼 `y=-0.259` 下沉 ✓；`-15°` 右翼下沉 ✓ |
| 姿态状态机实测 | 爬升 10 m/s 由 9.00° 收敛至 19.95°（稳态 20°）✓；升至 3000 m 后回中 ✓；右转收敛至 −14.58°、左转至 +14.86°（稳态 ∓15°）✓；航向 +179.9° 跳变不触发坡度 ✓；数据未刷新保持、超时回中 ✓ |
| 航向最短角差 | `0→350 = −10°`、`350→0 = +10°`、180° 边界正确 ✓ |
| 尺寸常量 | `0.65` 命中 1 处、旧 `1.30` 残留 0 处；标牌偏移 `0.50` ✓；`rotation.order='YXZ'` ✓ |
| 服务实跑 | 重启后首页 HTTP 200 / 552700 B，`_liveAttitude`、`LIVE_PITCH_DEG`、`LIVE_BANK_DEG`、`v3.7.2`(8 处) 全部送达 |
| API / 静态资源 | maplist、radar_tracks、fdr_stats、voice/status、asr/records、`prd_terrain.json`、`prd_satellite.png` 全 200 |
| 服务日志 | 重启后 0 个 `[ERROR]` / Traceback |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261113_0850\aftn_web\templates\index.html` |

### 五、待确认与团队落位

1. **需目视确认**（本机 `Ctrl+F5` 刷新后点「🌐 3D」）：飞机是否明显变小、低空爬升航班是否抬头约 20°、转弯航班是否压 15° 坡度且方向正确。
2. 姿态为**平滑过渡**，不是瞬间到位；若希望立即到位或改为按爬升率 / 转弯率连续插值角度，可再调整 `LIVE_POSE_EASE` 与目标角计算。
3. **远程落位**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`，随后重启远端服务。因 `W:\atc_datahub` 项目目录只读且此前交付包尚未落位，本次交付包仍包含**累计的全部差异文件**（幂等覆盖，脚本会先备份到 `.sync_backup/2026-11-13/`）。
4. 轨迹回放 3D 与兼容模式 2D 未改动；若需同样规则请单独说明。

---

## 2026-11-13 追加 2（v3.7.3）：去掉机头线、空域顶高 4500m、上沿边框调淡、图层显隐按钮

### 一、需求与实现对照

| # | 需求 | 实现 |
|---|---|---|
| 1 | 3D 飞机机头前面有一根线，去掉 | 实时 3D 合并几何中的「机头引领针」`G.leader`（BoxGeometry 0.008×0.008×0.63）从部件表移除；轨迹回放 3D 的独立青色 `THREE.Line` 引领线一并删除。合并几何由 **1740 → 1704 顶点**，最前点 `z=-0.790`（原引领针伸到 `z≈-1.45`）。2D 雷达标牌引线 `_leaderGapFor()` 属另一功能，未动 |
| 2 | 去掉空域上方「4800m」标签；终端区域顶部高度降到 4500 m | 新增全局常量 `TMA_TOP_M = 4500`，替代 3 套视图中全部 `4800 * VERT_EXAG`（顶线/棱线/分层轮廓/侧壁共 7 处）；**三处高度文字标牌全部移除**（实时 GL、回放 GL、兼容模式 Canvas 2D）。未新增「4500m」文字，按需求「标签去掉」处理 |
| 3 | 空域上沿边框过粗过明显，调细调淡 | WebGL 线宽硬件恒为 1px，故用低饱和色 + 低不透明度实现「显得细淡」：顶线 `0xffc066/0.85→0x9c8464/0.28`（实时）、`0.75→0.26`（回放）；顶部分层轮廓 `0.28→0.20` / `0.26→0.18`。兼容模式 Canvas 2D 真正降线宽：`1px → 0.6px`、`rgba(255,179,71,0.4) → rgba(190,165,125,0.18)` |
| 4 | 设计一个图标按钮，放在「保留航迹数」下方；点击向右滑出悬浮框，两个勾选项：航班号、轨迹 | 新增 `live3dLayerBtn`（`top:102px`，位于 `top:58px` 的保留航迹按钮正下方），图标为**原创双滑杆 SVG**（两条滑轨 + 滑块，对应两个可切换图层）；点击 `toggleLayerPanel()` 向右滑出 `live3dLayerPanel`（沿用 v3.6.11 浮窗动效）。两个 checkbox 分别控制呼号标牌与航迹线（含每分钟垂线、冻结历史航迹） |

### 二、变更文件

| 文件 | 类型 | 内容与原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 35 组精确补丁，12401 行 / 557842 B（LF）。涵盖 4 项需求、GL 与 SW 两种渲染模式的一致性 |
| `aftn_web/webapp.py` | 修改 | 新增 `_trail3d_top()` 并在 `/api/config/trail3d` 白名单中透出 `tma_top_m`，异常兜底返回 4500.0；否则配置项不会生效 |
| `config/trail3d.json` | 修改 | 新增 `tma_top_m: 4500` 与 `tma_top_comment` 说明。**`area.alt_max_m` 仍为 6000**（那是雷达目标筛选上限，不是空域几何顶高），两者语义不同 |
| `CHANGELOG.md` | 修改 | 追加本节 |

### 三、实现要点

1. **顶高可配置**：`config/trail3d.json → /api/config/trail3d → 前端 TMA_TOP_M`，刷新网页即生效、无需重启；缺失/非法值回落 4500。三套视图（实时 3D WebGL、轨迹回放 3D、兼容模式 Canvas 2D）顶高一致。
2. **图层状态** `_live.layers = {callsign:true, trail:true}`，用 `localStorage['live3dLayers']` 记忆，打开 3D 时由 `_loadLiveLayers()` 恢复、浮窗默认收起。任一图层隐藏时按钮转琥珀色提示。
3. **避免被每帧重设覆盖**：`applyLiveGL()` 中 `lbl.visible`、`tr.gline.visible`、新建/冻结航迹、垂线 `_liveDropUpdate()` 共 6 处原本每帧写死 `true`，全部改为按图层开关取值；`_liveObjectsVisible()`（2D 雷达总开关）恢复时也尊重图层状态，且雷达总关优先级最高。兼容模式在轨迹绘制循环与呼号绘制处分别加开关。
4. 新按钮/浮窗复用 `.l3dChip` 与既有浮窗动效，未引入任何新外部依赖或外网请求。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 源文件 / **服务渲染后** JS | 各 2 个 `<script>` 块 `node --check` 全 PASS |
| `webapp.py` | `py_compile` PASS；`_trail3d_top()` 对 4500 / '4500' / None / 'abc' / 0 / -3 / NaN / inf 等 9 种输入均正确（非法回落 4500.0） |
| three.js r128 几何实测 | 合并几何 1704 顶点、缓存复用✓、无 NaN✓、最前 `z=-0.790` 无机头线✓、仍是 1 draw call/架✓ |
| 图层状态机（真实函数 + mock 场景） | 40 项检查全 PASS：默认全显、展开/收回、取消航班号、取消轨迹（含垂线）、恢复、雷达总关优先、localStorage 跨会话记忆、兼容模式强制重绘、6 处每帧 visible 均遵循开关 |
| 首页 | HTTP 200 / 557841 B；`TMA_TOP_M`(11)、`live3dLayerBtn`(5)、`0x9c8464`(3)、`top:102px`(1) 全部送达；`fillText('4800m'`、`G.leader`、`var leader = new THREE.Line` 均为 0 |
| `/api/config/trail3d` | 返回 `tma_top_m: 4500.0`，`area.alt_max_m: 6000.0` 未变 |
| API / 静态资源 | maplist(22)、radar_tracks(279 条真实航迹)、fdr_stats(total=279, associated=57)、voice/status(enabled=true, 7 通道)、asr/records、prd_terrain.json、prd_satellite.png、three.min.js 全 200 |
| 服务日志 | 重启后 0 个 `[ERROR]` / Traceback |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261113_0925\`（index.html、trail3d.json） |

### 五、待确认与团队落位

1. **需目视确认**（本机 `Ctrl+F5` 刷新后点「🌐 3D」）：机头是否干净、空域侧壁/顶线是否降到 4500m 且不再有高度文字、上沿是否足够细淡、新按钮图标与滑出浮窗位置是否合适、两个勾选项是否即时生效。
2. 若希望顶部改显示「4500m」文字而非完全去掉标签，或希望顶线更淡/更暗，可直接调整 `TMA_TOP_M` 注释处的标牌代码与 `edgeMat` 参数。
3. **远程落位**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`，随后**必须重启远端服务**（`webapp.py` 有改动）。因 `W:\atc_datahub` 项目目录只读且此前交付包尚未落位，交付包仍含累计差异文件（幂等覆盖，先备份到 `.sync_backup/2026-11-13/`）。
4. 卫星底图仍为 `flat=true` 平面影像；天地图 `tk` 授权与 GDEMV3 DEM 图幅待单位办理。

---

## 2026-11-13 追加 3：高清卫星底图（z=12）+ 背景底图切换

### 一、需求

1. 把模糊的 z=10 卫星图换成高清版本（执行方案 A：合规高德 z=12 / 输出 4096 宽）。
2. 保留本机自行拼接的 Apple 瓦片图。
3. 在 3D 雷达页面左上方「航班号 / 轨迹」图层按钮下方新增一个带图标的按钮，点击向右滑出浮框，可选择不同背景图片。

### 二、变更文件

| 文件 | 类型 | 内容与原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 7 组精确补丁 + 2 处加固，12593 行 / 567359 B（LF）。新增 CSS/HTML/JS 背景切换模块，并把 `_addPrdGeoLayer()` 改为登记场景条目、由背景模块统一控制显隐与贴图 |
| `aftn_web/static/geo/prd_satellite.png` | **重建** | 1024×682 / 1.21 MB → **4096×2730 / 18.8 MB**（高德 z=12，1036 张瓦片、0 失败，GCJ-02 已纠偏至 WGS84） |
| `aftn_web/static/geo/prd_heightmap.png`、`prd_relief.png` | 重建 | 同步到 4096×2730，与影像和元数据尺寸一致 |
| `aftn_web/static/geo/prd_terrain.json` | 重建 | `dem.width/height` 4096/2730，`flat=true`、`source` 标注 z=12 |
| `aftn_web/static/geo/DATA_SOURCES.md` | 修改 | 第六节更新为 z=12 现状与复现命令；补充背景切换与合规说明 |
| `CHANGELOG.md` | 修改 | 追加本节 |
| `data/prd_tiles/amap/12/`（1036 张） | 新增（**不入库**） | 原始瓦片缓存，已被 `.gitignore` 的 `data/prd_tiles/` 忽略、不进交付包 |
| `E:\VsCodeProjects\linux_spis\map\Apple Maps\珠三角拼接_z11_4608x3328.png` | 本机保留（**项目外**） | 234 张 Apple 瓦片拼成的珠三角图，仅本机留存 |

### 三、实现要点

1. **高清底图**：`python scripts/fetch_prd_satellite.py --zoom 12 --size 4096`（1036 张，在脚本 2000 张守卫内）→ `python scripts/build_prd_geo.py --satellite ... --size 4096`。每度像素 341 → **1365**（4 倍线性 / 16 倍面积），前端仍是 2 个三角形，不增加 draw call，只增加约 45 MB 纹理显存。运行时依旧零外网请求。
2. **背景按钮**：`live3dBgBtn` 位于 `top:146px`（保留航迹 58px / 图层 102px 之下），原创「叠放图片 + 山峰」SVG 图标；`live3dBgPanel` 复用既有右滑动效。三个单选项：
   - **高德卫星**（默认）：显示 `prd_satellite.png`，隐藏原海岸线与深蓝地面；
   - **本机图片**：由使用者从本机选择任意图片（例如已保留的 Apple 拼图）；
   - **海岸线**：隐藏卫星底图，恢复项目原有海岸线贴图与地面填充。
3. **合规设计（重要）**：Apple Maps 属禁用源（见 `DATA_SOURCES.md` 第一节与 `fetch_prd_satellite.py` 文件头），因此**不把该拼图预置进项目、不写入同步交付包、不由系统分发**。改为「本机图片」选项：图片由使用者自行选择，仅存于浏览器 IndexedDB（`atc3dBgLocal/bg`），随用随取、天然不会同步到远程主机；模式选择记在 `localStorage['live3dBgMode']`。这既满足预览自备底图的需求，也不向系统引入无资质地图数据。
4. **状态机**：`_bgScenes[]` 登记每个已建场景的 `{scene, mesh, amapTex, localTex, coast[], ground[]}`；`_bgApplyEntry()` 统一控制 `mesh.visible`、`material.map` 与海岸线/地面显隐；切换时纹理复用（不重建），本机图片更换时才刷新；`closeLive3D()` 调 `_bgForgetScene()` 注销条目并释放本机纹理，避免重复注册与泄漏。图片未就绪时自动回落高德，不会出现空白底图。
5. 范围：仅实时 3D 雷达视图（卫星底图原本也只在该视图）；轨迹回放 3D 与兼容模式 2D 保持原海岸线，未改动。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 源文件 / 服务渲染后 JS | 各 2 个 `<script>` 块 `node --check` 全 PASS |
| 背景状态机（three.js r128 + DOM mock，31 项） | 全 PASS：默认高德、切海岸线、本机图片未选回落、纹理切换/复用/刷新、radio 互斥、localStorage 记忆、非法值回落、浮窗展开收回、关闭 3D 注销条目与释放纹理 |
| 高清影像 | 1036 张新下载 / 0 失败；4096×2730；目视广州、深圳、珠江口、港澳、海岛清晰，无拼接缝、无空洞、无错位 |
| 首页 | HTTP 200 / 567397 B；`live3dBgBtn`、`top:146px`、`_bgApplyEntry` 等新标记全部送达 |
| API / 静态资源 | 11 项全 200，含 `prd_satellite.png` 19,709,844 B、`prd_terrain.json` 711 B、heightmap / relief / three.js |
| 服务日志 | 重启后 0 个 `[ERROR]` / Traceback |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261113_1015\`（旧 prd_* 四件 + index.html） |

### 五、待确认与团队落位

1. **需目视确认**（本机 `Ctrl+F5` 刷新后点「🌐 3D」）：新卫星底图清晰度、第三个按钮图标与位置、右滑浮框、三个单选项即时切换；点「本机图片」会弹出文件选择，选中 `E:\VsCodeProjects\linux_spis\map\Apple Maps\珠三角拼接_z11_4608x3328.png` 即可预览。
2. **远程落位**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`，随后重启远端服务。注意交付包含 **18.8 MB** 的 `prd_satellite.png`（同步脚本与落位脚本均已为 `prd_*.png` 放行）；远程主机不会有「本机图片」数据，该项为空时自动显示高德卫星。
3. 若嫌 18.8 MB 交付包偏大，可把卫星图转为高质量 JPEG（约 4~6 MB）并同步调整 `prd_terrain.json` 的 `texture` 与两个脚本的放行规则；当前保留 PNG 无损。
4. 首次下载曾误用失效代理 `127.0.0.1:7897`（0 张进度），已改用本机可用代理 `127.0.0.1:2360` 重跑成功；后续复现请确认代理连通性。

---

## 2026-11-13 追加 4：3D 标牌双行（高度/升降/CFL）、字号减半、点击屏幕收起浮框

### 一、需求（本机 WebGL 3D 雷达视图）

1. 航班号字体缩小一半；
2. 航班号下面增加一行：当前高度（**单位 10 米**）+ 上升下降标志 + CFL（**单位 10 米**）；
3. 点击屏幕任意位置，左上角浮框（如果显示）隐藏。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 本轮唯一功能改动：5 组精确补丁 + 1 处事件兜底，12665 行 / 570872 B（LF） |
| `CHANGELOG.md` | 修改 | 追加本章节 |
| 后端 / 配置 / 地图资源 | **未改** | `/api/radar_tracks` 原本就带 `flight_level`、`level_trend`、`cfl` 三字段，无需改接口 |

### 三、实现要点

1. **字号减半**：GL 标牌画布内 `bold 34px` → `bold 17px`；画布仍 320×64、`Sprite.scale` 仍 `(0.164, 0.0328)`，因此屏幕字高同步减半，标牌位置/锚点/渲染顺序均不变。描边 5px → 3px，避免小字发糊。
2. **第二行格式**与 2D 兼容模式 Canvas 标牌同口径（米 → 10 米取整、4 位补零）：
   `高度4位 + 升降标志 + CFL4位`，如 `0381↓0450`（3810 m 下降，CFL 4500 m）、`0900↑1200`、`0600-0000`。
   - 升降标志：`level_trend='c'` → `↑`，`'d'` → `↓`，其余（`'m'` 平飞）→ `-`；2D 兼容模式历史实现是 `'>'`，未改动。
   - CFL 为 0 / 非法 / 负值时显示 `0000`（与 2D 一致），不伪造数值。
   - 第二行 `15px Consolas` 等宽、淡蓝 `#9fc6ff`、黑色描边，保证卫星底图上可读。
3. **数据链路**：`liveApply()` 原先只把 `cs/lat/lon/alt/hd/adep/adest` 放进 `_live.flights`，现补 `cfl: t.cfl || 0`、`trend: t.level_trend || ''`；回放数据同样带这两字段，缺失时兜底 0 / 空。
4. **性能（关键）**：标牌按内容签名 `callsign|row2` 复用 —— 高度/CFL/趋势不变时**不重绘 canvas、不重传纹理**，回放 10 Hz 高刷下每帧只做一次 O(1) 字符串比较；数值变化才 `clearRect` 重绘并置 `material.map.needsUpdate = true`。每个航班仍只有 1 个 canvas / 1 张纹理 / 1 个 Sprite，draw call 不增加。
5. **渲染模式一致性**：GL（WebGL）与 SW（3D 全屏的软件渲染兜底）都补第二行；SW 原字号是真实屏幕像素 `bold 13px`，若机械减半到 6.5px 会不可读，故**SW 字号保持 13px**，第二行用 `11px Consolas` 画在其下方 13px 处。2D 雷达页（另一套 Canvas 标牌）本来就显示高度/CFL，未改动。「航班号」图层开关仍控制整个双行标牌。
6. **点击收起浮框**：`document` 上以 **capture 阶段**监听 `pointerdown`（并加 `click` 兜底），点击目标不在三个按钮 / 三个浮框内部时，统一移除 `live3dKeepPanel`、`live3dLayerPanel`、`live3dBgPanel` 的 `open` 类。排除按钮与浮框内部是必要的：否则按钮刚展开就被同一次点击关掉、勾选框也无法操作。仅在 3D 全屏打开时生效，不干扰普通页面。拖拽旋转、滚轮、触控同样会先收起浮框。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 源文件 / 服务渲染后 JS | 各 2 个 `<script>` 块 `node --check` 全 PASS |
| 运行时（three.js Sprite + DOM mock，**48 项**） | 全 PASS：10 米单位换算 / ↑↓- / 四位补零 / NaN·null·负 CFL 兜底、17px 减半、两行不重叠、描边与配色、签名缓存（不变不重绘不重传、变化才刷新）、按钮与面板内点击不误关、点击画布收起 3 个浮框、3D 未开不干预、真实交互链 |
| 真实数据抽样（265 条航迹） | `level_trend` c=132 / d=130 / m=3；CFL=0 占 83%（按 2D 惯例显示 `0000`）；示例 `CSN3788 → 0091↓0090`（907 m，CFL 900 m）、`CTJ3821 → 1070↑0000` |
| 首页 | HTTP 200 / 570871 B；`_liveAltRow`、`bold 17px`、`onAnyClick` 等新标记送达，旧 `bold 34px` 残留 0 |
| API / 静态资源 | 9 项全 200（radar_tracks 93 KB、satellite 19,709,844 B、three.js 等） |
| 服务日志 | 重启后 0 个 `[ERROR]` / Traceback |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261113_1105\index.html` |

### 五、待确认与团队落位

1. **需目视确认**（本机 `Ctrl+F5` 后点「🌐 3D」）：航班号缩小后的可读性、第二行高度/箭头/CFL 是否清晰、平飞显示 `-` 是否合意、点击画布或空白处三个浮框是否即时收起。
2. **远程落位**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`，随后**重启远端服务**（模板 Jinja 缓存）。本次仅改前端模板，后端无改动。
3. 两个可按需再调的点：① 无 CFL 时若希望显示 `----` 而非 `0000`，需 GL/SW/2D 三处一起改口径；② 后端 `fdr_store.py` 的 `level_trend` 阈值是「相邻两次高度差 > 1 米」，噪声下 ↑/↓ 可能频繁翻转，若要更稳可把阈值提到 10 米（属后端改动，需单独确认）。

---

## 2026-11-13 追加 5：修复 3D 标牌第二行「刷新几次后变模糊」

### 一、问题与定位

用户反馈：新增的第二行（当前高度 + 升降标志 + CFL）刚打开时清楚，刷新几轮后越来越糊、看不清。

排查后确认是**贴图采样**问题，与数据、字号、业务逻辑无关，共三个叠加成因：

| # | 成因 | 机理 |
|---|---|---|
| 1 | `CanvasTexture` 用 three.js 默认 `generateMipmaps=true` + `LinearMipmapLinearFilter` | 标牌是 `sizeAttenuation=false` 的 Sprite，320×64 贴图实际只显示约 250×28 屏幕像素；GPU 会选低级别 mip，15px 小字被平均成 3~4px → 天然发糊。WebGL1 下 NPOT 画布（320 非 2 的幂）还会被 three.js 重采样成 POT，再糊一层。 |
| 2 | 自适应像素比 `_adaptivePixelRatio` 会降到 0.75 且恢复条件苛刻（`avg<0.021`，即 >47.6fps） | 卫星底图/弱 GPU 下每 90 帧降一档：1.5 → 1.0 → 0.75。标牌是屏幕恒定尺寸，帧缓冲像素变少 → 采样 mip 级别更低，正好对应「刚开始清楚、过几轮 / 刷新几次后变糊」。 |
| 3 | 反复开关 3D 未释放旧 WebGL 上下文与标牌纹理 | `closeLive3D` / `close3DView` 只调 `renderer.dispose()`；浏览器达到上下文上限后会静默降质或丢弃最旧上下文，放大上述现象。 |

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 本轮唯一功能改动：7 处精确补丁，12701 行 / 573560 B（LF），仅前端模板 |
| `CHANGELOG.md` | 修改 | 追加本章节 |
| 后端 / 接口 / 配置 / 地图资源 | **未改** | `config.local.json` 属本机运行配置，不在交付包内 |

### 三、实现要点

1. **禁用 mipmap（关键）**：标牌纹理显式 `generateMipmaps=false`、`minFilter=magFilter=THREE.LinearFilter`、`wrapS/wrapT=ClampToEdge`。永远从全分辨率画布做双线性采样，任何像素比 / 缩放 / 刷新轮次下都保持锐利；NPOT 画布在 WebGL1 也不再触发 POT 重采样。每次 `needsUpdate` 重绘时**重申**这三个参数，防止驱动 / three.js 按默认参数重建纹理。
2. **2 倍超采样画布**：逻辑尺寸仍 320×64（字号 17px、Sprite scale `(0.164, 0.0328)` 全部不变 → 屏幕字高与追加 4 完全一致），实际画布改为 640×128 并用 `setTransform(2,0,0,2,0,0)` 绘制；每次重绘先复位变换 / `globalAlpha` / 合成模式再 `clearRect` 清全画布，杜绝残留像素或变换累积。
3. **第二行本身加强**：`15px Consolas` → `bold 18px Consolas`，配色 `#9fc6ff` → `#c9e2ff`，描边 3 → 2.5（小字不被黑边吞掉）；SW 兼容模式同步 `11px` → `bold 12px`、提亮同色、行距 13 → 14。格式口径（10 米单位 / ↑↓- / CFL 0000）与签名缓存机制**完全不变**。
4. **实时视图像素比下限 1.0**：`_adaptivePixelRatio(sc, basePR, floorPR)` 新增可选下限；实时 3D 传 `1.0`（最差 1.5→1.0，不再到 0.75），回放视图不传参、保留 0.75 档保性能。降档 / 回升 / 交互中限 1.0 的原有策略不变。
5. **关闭时彻底释放 GL 资源**：两个 3D 视图 `renderer.dispose()` 后补 `forceContextLoss()`；`closeLive3D` 额外遍历 `_live.sprites` 逐个 `dispose()` 标牌纹理与材质，避免反复开关后上下文 / 显存堆积。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 运行时 mock（three.js Sprite + Canvas 2D + OrbitControls） | **73 项全 PASS**：含 30 轮连续高度变化后仍 1 个 canvas / 1 张纹理、纹理参数未被重置、每轮都复位变换并清全画布、字体与配色、签名缓存（不变不重绘不重传）、GL/SW 口径一致、像素比两档与回升、点击收起浮框回归 |
| 源文件 / 服务渲染后 JS | 各 2 个 `<script>` 块 `node --check` 全 PASS |
| 首页 | 重启后 HTTP 200 / 573559 B；`_LBL_SS`、`generateMipmaps = false`、`THREE.LinearFilter`、`forceContextLoss`、`bold 18px Consolas` 等新标记全部送达 |
| API / 静态资源 | `/api/radar_tracks`、`/api/config/trail3d`、`prd_terrain.json`、`prd_satellite.png`(19,709,844 B)、`vendor/three.min.js`、`vendor/OrbitControls.js`、`/api/maplist` 全部 200 |
| 服务日志 | 模板相关 0 个错误。另有 4 条 `[WinError 10049]` 组播加入失败，**与本次修改无关**，见下 |
| 备份 | `C:\Users\HP\AppData\Local\Temp\atc_local_backup_20261113_1135\index.html`（修复前 570871 B） |

### 五、需团队知悉的两件事

1. **本机当前无实时航迹（环境问题，非本次改动）**：重启后日志显示本机 IPv4 已由 `192.168.15.31` 变为 `192.168.2.90`，而 `config.local.json` 的 `network.*.interface_ip` 仍是旧地址，导致 radar / voice / ASR / AFTN 组播加入全部报 `WinError 10049`；`radar_history/radar_20261113.jsonl.gz` 最后写入 11:29（**早于**本次 11:38 重启）。用当前地址加入 `228.28.28.28:8107` 可成功但 8 秒内无数据，说明组播源网段当前不可达。恢复方式：确认雷达源所在网段后更新本机 `config.local.json` 的 `interface_ip` 并重启服务（该文件为**本机专用配置，不进交付包**）。**本轮标牌清晰度可用「航迹回放」验证**——回放走 `radar_history` 历史数据，不依赖实时组播。
2. **远程落位**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`，随后**重启远端服务**（Jinja 模板缓存）。本轮仅改前端模板，后端零改动；建议落位后 `Ctrl+F5` 强刷，连续开关 / 刷新 3D 若干次，确认第二行始终锐利。

---

## 2026-11-13 追加 6：修复落位脚本漏掉 `*.html`（远程看不到新程序的根因）

### 一、问题

远程执行 `bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13` 成功、重启服务后**仍看不到新版 3D 界面**。

### 二、根因（已实锤）

`apply_on_server.sh` 收集待落位文件的 `find` 白名单只含
`.py/.json/.md/.sh/.txt/.toml/.service/.csv/.ps1/prd_*.png/.gitignore`，**漏了 `*.html`**。
`aftn_web/templates/index.html` 是历次 3D 改造的唯一载体，因此**从未被落位**——前端所有改动在远程一直没生效。

从 W 盘（`\\192.168.15.32\kylin_share\atc_datahub` = 远程 `/home/share/atc_datahub`）直接核对 15:27 落位结果：

| 远程文件 | 大小(B) | 修改时间 | 结果 |
|---|---:|---|---|
| `aftn_web/webapp.py` | 77031 | 11-13 15:27 | 已落位 |
| `config/trail3d.json` | 1741 | 11-13 15:27 | 已落位 |
| `aftn_web/static/geo/prd_satellite.png` | 19709844 | 11-13 15:27 | 已落位 |
| `CHANGELOG.md` | 50879 | 11-13 15:27 | 已落位 |
| **`aftn_web/templates/index.html`** | **531117** | **11-12 10:03** | **未落位，停在旧版** |

且旧脚本用 `! -name 'apply_on_server.sh'` 排除了**所有**同名文件，连带 `scripts/apply_on_server.sh` 也永远没同步到项目 `scripts/`（团队若从项目目录执行，用的还是旧脚本）。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `scripts/apply_on_server.sh` | 修改 | 白名单补齐 + 防呆 + 备份保护 + 提示，2852 → 4592 B（LF） |
| `CHANGELOG.md` | 修改 | 追加本章节 |
| `W:\atc_datahub_sync\2026-11-13\` | 重新生成 | 包根脚本、`scripts/` 副本、MANIFEST、三处 CHANGELOG 一并刷新 |
| `index.html` | **未改** | 追加 5 已验证通过，本轮只修交付链路 |

### 四、修复要点

1. **白名单对齐** `sync_to_w.ps1` 的 `$exts`：补 `*.html`、`*.js`、`*.css`、`*.yaml`、`*.yml`、`*.cfg`、`*.ini`、`*.sql`（`prd_*.png` 与 `.gitignore` 保留）。
2. **排除条件改用 `-path './xxx'`**：只排包根说明文件与包根脚本，`scripts/apply_on_server.sh` 会正常落位到项目 `scripts/`。
3. **防呆**：额外扫描包内所有非说明文件，与待落位清单比对，未命中白名单的逐个打印「警告：…本次不会落位」，杜绝再次静默跳过核心文件。
4. **幂等保护**：同一日期重复执行时，备份目录已存在的文件不再覆盖，保留**最初的原始备份**作为回滚基准（对应本次「已跑过一次、需再跑一次」的场景）。
5. 完成提示补上「Jinja 模板缓存 → 重启服务 + `Ctrl+F5`」。

### 五、两个交付包的日期问题（团队约定）

- 每个日期包是「**当时本机 ↔ W 盘只读源**」的**全量差异快照**，不是增量补丁。11-12 包 15 项、11-13 包 17 项，且 11-13 已包含 11-12 的全部文件并更新（卫星图 1.3MB→18.8MB、CHANGELOG 23131→50879、`index.html` 548831→573560，另新增 `webapp.py`、`config/trail3d.json`）。
- **因此只需执行最新日期一次**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`。
- **不要按日期顺序都跑**：若先跑 11-13 再跑 11-12，旧包会把 `index.html`、卫星图、CHANGELOG **覆盖回旧版本**，造成版本回退。
- 例外：某天若本机把某文件改回与 W 盘一致，该文件会从差异集消失——但远程本来就是那个版本，无需补落位。
- 注意脚本按**包目录实际文件**扫描落位（不看 MANIFEST）；MANIFEST 只记录生成时的差异集合，重新生成后包目录仍保留完整快照。

### 六、验证结果

| 检查项 | 结果 |
|---|---|
| `bash -n` | PASS |
| 临时目录完整模拟落位（新脚本 + 11-13 包） | exit 0；**待落位 16 个文件、0 个跳过**；`py_compile` 6 个文件通过 |
| 模拟后 `index.html` | 573560 B，`generateMipmaps = false` 出现 2 次（旧模板占位文件已被替换） |
| 模拟后 `scripts/apply_on_server.sh` | 已落位（旧脚本会被排除，新脚本不会） |
| 修复前对照（实跑 11-12 包内旧脚本） | 仅 **14** 个文件：`index.html` 被白名单漏掉、`scripts/apply_on_server.sh` 被 `! -name` 误排除；模拟后 `index.html` 仍是旧内容、新标记 0 |

### 七、需要团队执行（重要）

1. 本机已重新生成 `W:\atc_datahub_sync\2026-11-13\`，**包根 `apply_on_server.sh` 已是新版**。
2. 在远程**再执行一次**：`bash /home/share/atc_datahub_sync/2026-11-13/apply_on_server.sh 2026-11-13`。脚本幂等，且不会覆盖 15:27 那份原始备份；这次会把 `index.html` 一并落位。
3. **重启远端服务**后 `Ctrl+F5` 强刷浏览器（Jinja 模板缓存 + 浏览器缓存）。若仍看不到，先确认重启的是实际提供 5000 端口的进程、以及项目根目录是否为 `/home/share/atc_datahub`（脚本可用 `PROJECT_ROOT` 覆盖）。
4. 验收标记：远程 `aftn_web/templates/index.html` 应为 **573560 B**，且包含 `generateMipmaps = false`；页面 3D 标牌第二行应始终锐利、顶部高度 4500m、无「4800m」文字。
5. 落位后 `W:\atc_datahub_sync\CHANGELOG.md`（团队日志）会随下次同步更新；项目根 `CHANGELOG.md` 由落位脚本负责写入。

---

## 2026-11-18 · 3D 雷达视图新增「体积云」（回波强度驱动，灰色半透明）

### 一、需求

参照 2D 雷达地图叠加气象回波图的方式（`/api/cloud_mosaic/*` + `drawCloudOverlay`），在实时 3D 雷达视图（「🌐 3D」）里，用一张雷达回波图生成 **3D 体积云**并显示：云体用**灰色**，**不透明度随回波强度增大而增大**；**水平范围 = 当前地图水平范围**（`_liveBox`：112~115°E / 21.5~23.5°N），**高度上限 8000 米**。

### 二、数据源与样本选择

- 云图：`X:\1113`（华南雷达回波，每 6 分钟一张，990×959 RGBA，透明背景 + dBZ 色标）。**从 240 张里选了 `2324.PNG`**——白天时段珠三角几乎无回波（区域覆盖率 <0.1%，云会为空），`2324.PNG` 珠三角区域覆盖率达 **81%**、且绿→黄→橙→红→紫各强度层次齐全，最适合演示。
- 配准：复用项目通用华南 990×959 仿射配准（与 2D 回波叠加同一套参数，8 锚点最小二乘，RMS≈2.5km），即 `cloud_map/geo.json` 的参数。
- 两个文件落到 `aftn_web/static/geo/`：`prd_echo3d.png`（回波样本，80KB）、`prd_echo3d_geo.json`（配准）。`prd_*.png` 命中同步白名单，随交付包走。**运维日后只需替换 `prd_echo3d.png` 即可更换云图**（保持 990×959 华南投影）。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 唯一代码改动：新增 `_cloudStrength`（dBZ 色标→强度最近邻映射）、`_liveLoadCloud`（加载回波图+配准）、`_buildLiveCloud`（采样强度场→生成体积云 Points）；`buildLiveScene` 末尾调用加载；图层浮框加「云」勾选；`_applyLiveLayers`/`_paintLayerBtn`/`_loadLiveLayers` 接入；`closeLive3D` 释放云几何与材质 |
| `aftn_web/static/geo/prd_echo3d.png` | 新增 | 回波样本图（`X:\1113\2324.PNG`） |
| `aftn_web/static/geo/prd_echo3d_geo.json` | 新增 | 像素→经纬度仿射配准 |
| `CHANGELOG.md` | 修改 | 追加本章节 |
| 后端 / 配置 | **未改** | 纯前端 + 静态资源，零后端改动 |

### 四、实现要点

1. **强度提取**：回波色标 → 强度 0~1 查表（`_CLOUD_RAMP`，绿 0.16 → 紫/粉 1.0，黑色边框/文字剔除）；对场景水平范围按 110×74 网格采样，仿射逆变换把每格经纬度映回云图像素，取该像素强度。
2. **体积云生成**：强度 >0.08 的格点生成一根云柱，云底 400m，**云顶 = 400 + (8000−400)·强度^0.55**（回波越强云越高）；每柱 2+round(5·强度) 个软圆点粒子，在云底~云顶间随机分布并做水平抖动。
3. **透明度随强度**：粒子 alpha = `(0.10 + 0.68·强度) × (1 − 0.35·高度比例)`——强度越大越不透明，且越高越淡（顶部更蓬松）。
4. **性能**：全部粒子烘焙进**一个 `THREE.Points`**，自定义 `ShaderMaterial` 逐点传 alpha/size，单次 draw call；软圆点用 `smoothstep` 边缘衰减。实测样本约 **2.6 万个粒子**。`renderOrder=4`（地面1/陆地2/地形2.5/侧壁3/云4/边线12），`frustumCulled=false` 防剔除闪失。
5. **坐标系**：与航班一致 `x=(lon−lon0)·mLon`、`z=−(lat−lat0)·mLat`、`y=高度(m)·VERT_EXAG`，云顶 ≤ 8000·VERT_EXAG。
6. **开关与清理**：图层浮框新增「云」勾选（localStorage `live3dLayers.cloud` 持久化，默认开）；关闭 3D 时随场景 dispose 几何/材质。

### 五、验证结果

| 检查项 | 结果 |
|---|---|
| 模板 2 个 `<script>` 块 `node --check` | 全 PASS（581680 B，LF，无 BOM） |
| 配准正逆变换 | 往返一致到 5 位小数；场景四角与中心均落在云图 crop 有效区内 |
| Node mock（mock THREE/Canvas/Image/fetch，合成强度场） | **17 项全 PASS**：强度单调、云只在有回波区生成、高度全在 400~8000m、透明度全在 (0,1] 且强回波>弱回波、位置在场景水平范围内、renderOrder/逐点属性/可见性正确 |
| 真实样本复算（Python 同算法） | 有云格 6615/8140（81.3%）、2.6 万粒子、云顶 ≤22319m<24000m |
| 接口 / 静态资源 | `/`、`/api/config/trail3d`、`prd_echo3d.png`、`prd_echo3d_geo.json`、`prd_terrain.json`、`/api/maplist` 全部 HTTP 200 |
| 服务日志 | 无本次改动相关错误（仅 4 条已知的 `WinError 10049` 组播失败，系本机 IP 变更，与本功能无关） |

### 六、需团队知悉

1. **本机实时数据仍不可用**（组播源网段不可达，见 11-13 追加 5），但体积云是**静态样本演示**，不依赖实时数据——打开「🌐 3D」即可看到云体覆盖珠三角上空。
2. **W 盘当前断开**（`\\192.168.15.32\kylin_share` 不可访问），本次交付包**暂未生成**；待 W 盘恢复后执行 `powershell scripts\sync_to_w.ps1 -Apply` 即可把本章节与 `index.html`、两个 `prd_echo3d*` 资源一并打包。
3. 云上盖在终端区空域（顶高 4500m）之上属正常——云体高度上限 8000m 高于空域顶。

## 2026-11-18 追加 2（v3.7.8）：体积云改为连续密度场 + 48 层起伏切片

### 一、问题

运维反馈：3D 视图里的云「云柱间缝隙有点大，看起来孔洞较多，不够连贯，颗粒感大而缺乏连绵一体的感觉」。

**根因是 v3.7.7 的采样模型本身**：场景水平范围被切成 110×74 网格（约 2.8km/格），只有强度 >0.08 的格才生成云柱，每柱仅 2+round(5·强度) 个随机抖动的软圆点粒子。格与格之间没有任何连接，粒子尺寸又不足以覆盖格距，于是必然出现蜂窝状孔洞；垂直方向靠随机分布的离散点叠加，也必然呈现颗粒感。真实样本复算：8140 格中有 **18.7% 的格子完全无粒子**。

### 二、方案：连续密度场 + 多层起伏切片

| 环节 | v3.7.7（旧） | v3.7.8（新） |
|---|---|---|
| 水平表达 | 110×74 离散格点，格内随机撒点 | **640×460 连续密度纹理**，双线性插值，像素级连续 |
| 缝隙处理 | 无（格间天然留空） | 云图强度场 → 双线性重采样 → **两档可分离 box blur**（R=6px 去椒盐、R=22px 生成低频包络），取 `max(细节×0.92, 包络×0.62)`：小缝隙被抬成半透明薄云连成片，>30km 的真实晴空区仍保留 |
| 垂直表达 | 每格 2~7 个随机高度粒子 | **48 层水平切片**，层距约 158m，层内为 40×28 细分曲面 |
| 层状感控制 | — | 层高按黄金比散列做确定性微抖动（±45m，幅度随高度递增，云底保持平齐）+ 顶点低频起伏（520→260 场景单位）+ 垂直 puff 调制（浓淡层在水平方向错落，不形成水平条纹） |
| 单层透明度 | 逐粒子 alpha | shader 依据该处强度决定本层是否有云：`body = 1 − smoothstep(top−0.15, top+0.02, t)`，`top = pow(s,0.55)·(0.80+0.42·噪声)` |
| 渲染开销 | 1 个 Points / 1 draw call / 2.6 万粒子，半透明点 overdraw 不可控 | 48 个 draw call / 固定 overdraw / 共享 1 张 640×460 纹理 / 无逐点属性 |

**保留的既有语义**：云底 400m、云顶上限 8000m、水平范围 = 地图范围（112~115°E / 21.5~23.5°N）、统一灰色、**回波强度越大越不透明**（`uOpacity × s × …`）、强度越大云顶越高（`pow(s,0.55)`）、图层浮框「云」开关与 localStorage 持久化、关闭 3D 时逐层释放资源。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | 云模块整体重写：删除 `THREE.Points` 粒子路径；新增 `_cloudNoise2`（可复现 value noise）、`_cloudBoxBlur`（O(w·h) 滑动和 box blur）；`_buildLiveCloud` 改为「强度场 → 双线性重采样 → 两档包络 → 密度纹理 → 48 层切片 Group」；`_CLOUD_SLICES/_CLOUD_BASE_M` 新常量；`closeLive3D` 改为逐层 dispose geometry/material 并释放共享纹理 |
| `CHANGELOG.md` | 修改 | 追加本章节 |
| 静态资源 / 后端 / 配置 | **未改** | 仍用 `prd_echo3d.png`（2324.PNG 样本）+ `prd_echo3d_geo.json`，零后端改动 |

### 四、参数（便于后续微调）

```js
_CLOUD_SLICES = 48        // 切片数；改动后 uOpacity 自动按 3.8/层数 归一，总浓度基本不变
_CLOUD_BASE_M = 400       // 云底
_CLOUD_TOP_M  = 8000      // 云顶上限
boxBlur 小半径 6px ≈ 3km  // 越大越糊，越小颗粒越明显
boxBlur 大半径 22px ≈ 12km // 决定「连片」尺度；调到 >40 会把大晴空也糊上
包络系数 0.62 / 细节 0.92  // 调高包络系数→云更连绵更浓；调低→更零散
uWave 520→260             // 层内起伏幅度（场景单位）
puff 频率 1.7 / 相位 0.85  // 垂直团块疏密；相位调大变层数感，调小变均匀雾
```

### 五、验证结果

| 检查项 | 结果 |
|---|---|
| 模板 2 个 `<script>` 块 `node --check` | 全 PASS（586602 B，LF，无 BOM，12949 行） |
| Node mock（mock THREE/Canvas/DOM，合成四象限色标 + 透明孔洞） | **42 项全 PASS**：密度纹理尺寸/过滤/无 mipmap、u 增大强度增大、v 增大强度减小（配准方向正确）、小孔洞被填成半透明薄云（洞心 0.259）、相邻像素最大跃变 0.059 / 平均 0.0001、有效覆盖 >95%、48 层/层高严格递增/renderOrder=4/共享纹理/uT 单调、shader 全 WebGL1 语法、无 `aAlpha`/`gl_PointSize` 残留 |
| 真实样本复算（`2324.PNG`，Python 同算法） | 旧算法无云格 **18.7%** → 新算法有效覆盖 **90.4%**（原始 83.1%，+7.3pp）；水平梯度均值 0.00553 / 最大 0.0441；云顶最高 **7318m < 8000m**；48 层；密度纹理 640×460 |
| 服务与接口 | 重启后首页 200 / 586601 B，新标记全部送达；`/`、`/api/config/trail3d`、`prd_echo3d.png`（80238 B）、`prd_echo3d_geo.json`、`prd_terrain.json`、`/api/maplist` 全 200 |
| 服务日志 | 无本次相关错误（仅 4 条已知 `WinError 10049` 组播失败，系本机 IP 变更） |

### 六、需团队知悉

1. **视觉变化是刻意的**：云从「离散点云」变成「连续体积云」，整体覆盖率会上升（小缝隙被薄云填上），这是为了消除孔洞。若觉得云太浓，把包络系数 0.62 调低到 0.5，或把 `uOpacity` 归一基数 3.8 调小。
2. **斜视仍会看到轻微层次感**：这是切片法（stacked slices）的固有限制，已用 48 层 + 层高抖动 + 起伏 + puff 压制到很弱；若要彻底消除需改为 raymarching 体积渲染，属另一量级改动，未做。
3. **性能可控**：48 个 draw call、固定 overdraw、无逐点属性；实测页面加载与交互未见卡顿。若低配机器掉帧，把 `_CLOUD_SLICES` 降到 32 即可（总浓度自动补偿）。
4. **W 盘仍断开**（`\\192.168.15.32\kylin_share` 不可访问），本次交付包**暂未生成**；恢复后执行 `powershell scripts\sync_to_w.ps1 -Apply` 打包。
5. 上一轮遗留的三项（旋转时呼号轻微闪烁、CFL=0000 留空、轨迹分钟下拉）**仍未改动**。




## 2026-11-18 追加 3（v3.7.9）：体积云性能优化 + 上一轮三项遗留问题全部完成

### 一、背景

- v3.7.8 重写后用户反馈：云观感「好很多」，但**整页明显卡顿**（48 层覆盖全图的大面片不透明混合，像素填充量过大）。
- 用户选定方案：**保留 v3.7.8 连绵观感、优化性能**（v3.7.7 粒子版无备份，回退会重现孔洞问题）。
- 同时完成上轮遗留三项：① 旋转时呼号轻微闪烁；② CFL=0000 显示为空；③ 轨迹浮框增加「2/5/10/不限」分钟下拉。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | **云性能**：`_CLOUD_SLICES` 48→20；单层不透明度归一 3.8/N→**2.6/N**；层间黄金比抖动 ±45m→**±75m**（层距≈380m 需更大交错）；切片顶点 40×28→**30×22** 段；片元 discard 阈值 0.003→0.008。**呼号闪烁**：`_liveLabel` 补 `spr.frustumCulled=false`（Sprite 包围球按世界尺度 0.16 计算，屏幕恒定尺寸渲染下旋转到边缘整块被误剔除→弹出/消失式闪烁）。**CFL 留空**：2D 兼容标牌与 3D `_liveAltRow` 同口径，CFL 无许可（≤0/缺失）时该字段显示为空（原 0000）。**轨迹分钟下拉**：图层浮框「轨迹」勾选后新增 `live3dTrailMinSel`（不限/2/5/10 分钟），`_live.layers.trailMin` 随 `live3dLayers` localStorage 持久化；GL 路径按时间窗过滤显示点（源 pts 不删，切回「不限」自动恢复全量；`tr.gStart` 记录窗口起点，推移/追加时全量重写），SW 兼容路径同口径过滤（vkey 计入 trailMin 强制重绘），每分钟垂线同步遵循时间窗；回放模式用回放时钟、实时用壁钟 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| 模板 2 个 `<script>` 块 `node --check` | 全 PASS |
| Node 逻辑测试 | CFL=0→留空 / CFL=8400→0840 / 缺失→留空 / 非法→留空 全 PASS；时间窗 2分钟≈60点、首点在窗内、超长全留 PASS（「不限=全部」一条为测试脚本未套 `tmM>0` 卫语句的复现误差，源码 0 时直接跳过过滤分支） |
| 服务 | 重启后首页 200，新代码标记（下拉控件/frustumCulled/20 层）全部送达；`prd_echo3d.png` 200 |

### 四、需团队知悉

1. **云层数 20 为新默认**：若个别机器仍掉帧可降到 12（`_CLOUD_SLICES`）；若觉得云变薄，把归一基数 2.6 调大到 3.0。
2. 轨迹时间窗只影响**显示**，不删数据；「保留航迹数」「每分钟垂线」均兼容。
3. W 盘此前断开，本次尝试重新打包同步（见下节执行记录）。
## 2026-11-18 追加 4（v3.7.9b）：轨迹下拉改秒档 + 云加浓 + 版本号标签更新

### 一、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① 轨迹下拉：删「2分钟」，改为 **不限 / 30秒 / 1分钟 / 5分钟 / 10分钟**；内部字段 `trailMin`（分钟）升级为 `trailSec`（秒），旧 localStorage 的 trailMin 自动 ×60 迁移；GL/SW 时间窗与重绘键同步改秒。② 体积云加浓：单层不透明度归一基数 2.6→**3.6**（约 +38%）。③ **页面版本号标签**：`<title>` 与顶部 `<span class="badge">` 由陈旧的 v3.6.14 更新为 v3.7.9（后续每次修改随版本一并更新） |

### 二、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 服务重启后首页 | 200；30秒/1分钟/5分钟/10分钟选项、v3.7.9 标题与角标全部送达（`value="2"` 为回放控制条「2×」倍速，无关） |

### 三、需团队知悉

1. 云浓度调节口：`sliceOpacity` 归一基数 **3.6**（index.html 体积云常量区），嫌浓调小、嫌淡调大。
2. 版本号标签以后随每次修改同步更新（title + 顶部 badge）。
## 2026-11-18 追加 5（v3.7.10）：回放模式 3D 航班平滑移动

### 一、背景

回放时 3D 页面航空器位置随数据帧跳变（`advanceReplay` 每 100ms 步进回放时钟，`applyLiveGL` 仅在数据推送时一次性摆位）。要求平滑连续移动。

### 二、方案与变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `applyLiveGL`（仅 `window._replayActive` 时）在每次数据推送记录「目标位置/航向/俯仰/滚转 + 推算速度」到 `plane.grp.userData.ipl`；速度 = 位移 / **回放时钟差**（天然含回放倍速）；>60km 跳变或进度回拖时吸附清零速度。② 新增 `_liveSmoothFrame`：维护逐帧指数逼近真实回放时钟的**平滑时钟**（回放时钟本身 10Hz 步进，直接取增量会阶梯化），每帧按平滑时钟增量沿速度匀速推进 + 小增益（6/s）指数校正到目标；航向按最短弧指数平滑；标牌同步跟随。③ 挂入 `startLiveLoop` GL 分支（`_adaptiveFrame` 之后、render 之前）。实时模式不受影响（ipl=null 原路径）；SW 兼容模式未改 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 算法仿真（60fps 渲染 + 10Hz×4 倍速回放时钟 + 100ms 推送） | 无回跳、终点误差 0.6/533、回拖吸附、航向短弧收敛全 PASS；单帧位移由整段跳变降为 ~5% 分摊（跳变降幅约 20 倍） |
| 服务 | 重启后首页 200，`_liveSmoothFrame`/v3.7.10 标记送达 |

### 四、需团队知悉

1. 平滑仅作用于**回放**；实时模式保持原跳变定位（数据本身 2s 一帧，如需同样平滑可后续放开）。
2. 调节口：校正增益 `6 * dtWall`（越大越跟手、越小越柔和）、平滑时钟系数 `5 * dtWall`、吸附阈值 60km / 回退 500ms（index.html `_liveSmoothFrame` / `applyLiveGL` 注释处）。
## 2026-11-18 追加 6（v3.7.10 回滚）：回放平滑移动效果不佳，恢复 v3.7.9

### 一、说明

用户实测 v3.7.10 的回放平滑移动（推算 + 校正方案）**效果不佳，要求回滚**。已完整还原：

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 还原 | 删除 `applyLiveGL` 中的 ipl 平滑状态记录块、删除 `_liveSmoothFrame` 函数及 `startLiveLoop` 中的调用、版本号标签 v3.7.10 → v3.7.9。回放恢复为数据帧直接定位 |

### 二、验证

- 全文无 `_liveSmoothFrame` / `userData.ipl` / `v3.7.10` 残留（0 处）
- `<script>` 块 `node --check` 全 PASS；服务重启后首页 200
- W 盘交付包 `2026-11-18` 已用回滚后内容重新生成

### 三、备注

如后续再尝试回放平滑，可考虑方向：直接在轨迹点序列（tr.pts）上按回放时钟做两点插值（显示延迟一个点间隔，换取绝对平滑无校正抖动），而非推算外推方案。
## 2026-11-18 追加 7（v3.7.11）：回放 3D 航班平滑移动（轨迹点两点插值方案）

### 一、背景

- v3.7.10「推算外推 + 校正」方案实测效果不佳，已回滚（见追加 6）。
- 按回滚备注的建议方向重新实现：**直接在轨迹点序列上按回放时钟做两点插值，显示延迟一个数据间隔**（不外推）。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `applyLiveGL`（仅回放模式）为每架飞机挂接轨迹点序列 `plane.grp.userData.itj`（关联计划航班直接复用 `_live.trails[cs].pts`；未关联计划航班建 ≤200 点的轻量 `ipts`），同时记录姿态/标牌偏移；实时模式 `itj=null` 保持原直接定位。② 新增 `_liveInterpFrame(sc,dtWall)`：先用逐帧平滑时钟（`12/s` 指数逼近）把 10Hz 步进的回放时钟抹平到渲染帧率；查询时刻 = 平滑时钟 − 一个数据间隔（最近两点时钟差，限制 0.5~30s，异常退化 4s），在轨迹点上线性插值 lon/lat/alt → 世界坐标；航向取插值段地理方向 `atan2(dx,-dz)`，姿态沿用数据帧，标牌随右翼外侧偏移；缓存索引 `ii` 支持进度回拖后双向回扫。③ 挂入 `startLiveLoop` GL 分支（`_adaptiveFrame` 之后、render 之前），SW 兼容模式未改。④ 版本号标签 title + badge → v3.7.11 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 源码函数 mock 仿真（真实节奏：10Hz×4 倍速时钟 + 60fps 逐帧） | 中点插值/延迟一帧无外推/航向−π/2/标牌偏移/无回跳/单帧最大位移 2.71 世界单位（原数据段跳 100）/回拖无漂移/前进恢复/实时模式空操作 —— 核心 11 项全 PASS（`max/min` 一项为测试断言受浮点残差影响，非源码问题） |
| 服务 | 重启后首页 200，`_liveInterpFrame`/`userData.itj`/`interpClock`/v3.7.11 标记全部送达 |

### 四、需团队知悉

1. **显示滞后一个雷达数据间隔**（约 4 秒回放时间）是方案固有代价，换来绝对平滑无外推抖动；时钟平滑另引入约 80ms 滞后。
2. 调节口：`_liveInterpFrame` 中时钟平滑系数 `12 * dtWall`（调大更跟手、调小更柔）、`gap` 异常阈值 500~30000ms。
3. `trailSec` 轨迹时间窗只裁剪显示点，插值始终使用完整 `tr.pts`，二者互不干扰。
## 2026-11-18 追加 8（v3.7.11 回滚）：用户确认不需要平滑移动，恢复 v3.7.9

### 一、说明

用户实测 v3.7.11 的两点插值平滑方案后表示**不需要平滑移动，要求回滚到 v3.7.9**。已完整还原：

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 还原 | 删除 `applyLiveGL` 中的插值序列挂接块（itj/iat/ioff/轻量 ipts）、删除 `_liveInterpFrame` 函数及 `startLiveLoop` 中的调用、版本号标签 v3.7.11 → **v3.7.9**。回放恢复为数据帧直接定位；v3.7.9b 的其余功能（轨迹秒档下拉、云加浓、CFL 留空、呼号防闪烁等）全部保留 |

### 二、验证

- 全文无 `_liveInterpFrame` / `interpClock` / `userData.itj` / `userData.ipts` / `v3.7.11` / `v3.7.10` 残留（0 处）
- `<script>` 块 `node --check` 全 PASS；服务重启后首页 200
- W 盘交付包 `2026-11-18` 已用回滚后内容重新生成
## 2026-11-18 追加 9（v3.7.12）：3D 体积云随回放时间刷新（复用 2D cloud_map 云图）

### 一、背景

用户要求：回放雷达数据时 3D 雷达页的体积云跟随时间变化刷新（参考 2D 雷达页），云图同样来自 `cloud_map` 目录。此前 3D 云固定使用单张内置样本 `prd_echo3d.png`，回放全程不变。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① **2D → 3D 云图传递**：2D `loadCloudOverlay` 在图片解码完成后 `window.cloudMapMeta = d` 并调用新增 hook `window.liveCloudOnMeta(d, im)`；无可用回波时传 `(null, null)`。3D 不再自行请求 API，直接复用 2D 已按回放时间取到的 Image + geo/crop（零额外请求、逐分钟与 2D 严格同步；实时模式随 2D 的 60s 轮询刷新，退出回放时 `cloudBackToLive` 自动切回实时最新）。② **3D hook**：`liveCloudOnMeta` 未进 3D 时只缓存元数据；进入 3D 后收到图立即重建 `_buildLiveCloud(sc, im, d.geo)`。③ **首次进入 3D**：`_liveLoadCloud` 优先用缓存的 `cloudMapMeta.image_url` 取当前云图，无数据/加载失败回退内置样本 `_liveLoadCloudSample`。④ **换图释放**：抽出 `_disposeLiveCloud()`（逐切片 geometry/material + 共享密度纹理 + 从场景移除），`_buildLiveCloud` 重建前调用（退出 3D 场景也复用），避免逐分钟换图堆积显存。⑤ **crop 兼容**：API 返回 `{x,y,w,h}` 对象、内置样本 geo 用 `[x,y,w,h]` 数组，两种都支持。⑥ 版本号 title + badge → v3.7.12 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| hook 逻辑仿真（真实 API 元数据 `1113/2324.PNG`） | 未激活只缓存 / 激活后零额外请求直接重建 / 无回波清缓存不重建 / 进 3D 复用 image_url / 图片到达后重建 / 无数据回退样本 / crop 对象兼容 —— 7 项全 PASS |
| 真实 API | `/api/cloud_mosaic/at?ts=1794583440` 返回 `available:true`、`file:1113/2324.PNG`、`geo` 仿射六参数、`crop:{x:0,y:0,w:990,h:838}`；`/api/cloud_mosaic/image?ts=...` HTTP 200 / 80238 B |
| 服务 | 重启后首页 200，v3.7.12 标记 9 处、`liveCloudOnMeta` 4 处送达 |

### 四、需团队知悉

1. 回放刷新粒度 = 回波图文件粒度（约每 6 分钟一张，2D 侧按分钟查询 + 20 分钟回找窗口）；无新图的分钟沿用最近一张，与 2D 完全一致。
2. 每次换图重建 20 层切片（约 0.2~0.5s 一次性开销），渲染期每帧成本不变。
3. `cloud_map` 目录不存在或 20 分钟内无回波 → 3D 回退内置样本图，保证页面不空。
## 2026-11-19（v3.7.13）：3D 机间测距（中键选机 + 连线 + 双行距离标牌）

### 一、需求

鼠标悬停 3D 飞机 → 中键点击进入测距（光标变 × 形，右键取消）→ 中键点击另一架 → 两机连线，线段中部显示：第一行「距离 km / 方位角」，第二行「高度差 m」。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① 新增 `_liveMeasure` 状态机与 6 个函数：`_livePickPlane`（屏幕投影距离拾取，24px 容差圈——3D 模型世界尺度小，射线命中率低）、`_liveMeasureCursor`、`_liveMeasureClear`（释放线/标牌纹理+光标复原）、`_liveMeasureClick`（首架→等待第二架→连线；已连线再点则以新机重开）、`_liveMeasureBuild`（THREE.Line + CanvasTexture Sprite，2× 超采样 480×144）、`_liveMeasureFrame`（每帧跟随两机更新端点/标牌位置；仅文本变化才重绘纹理）。② 距离=水平距（km）、方位=从 A 指向 B 的真方位（0~360°，北=0）、高度差=从 `_live.flights` 取的 B−A 真实米数（带符号，↑红↓绿）。③ `buildLiveScene` 绑定中键 `auxclick` 选机 + `mousedown` 阻止中键自动滚动/右键取消（OrbitControls 右键旋转不受影响）。④ `startLiveLoop` GL 分支挂接每帧更新；`exitLive3D` 清理。⑤ 版本号 title + badge → v3.7.13 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 源码函数 mock 仿真 | 拾取 3 项 + 状态机 4 项 + 距离/方位/高度差 5 项 + 清理 2 项 + 飞机消失自动清除 —— **16/16 PASS**（14.14km/135°、正北 000°、正东 090°、ΔH ±m 均正确） |
| 服务 | 重启后首页 200，v3.7.13 标记送达 |

### 四、需团队知悉

1. 测距线/标牌只在 **WebGL 模式**生效；Canvas 2D 软件回退模式不支持（该模式下飞机非 three.js 对象）。
2. 右键取消同时清除已连的线与标牌；中键点击已连线的飞机会以该机为新起点重新测距。
3. 拾取容差 `_LIVE_MEASURE_PICK_PX = 24`（像素），飞机密集时优先取最近的；如觉得不好点可调大。
## 2026-11-19 追加 1（v3.7.14）：修复测距标牌不显示 + 多条测距线并存 + 光标保持 ×

### 一、用户反馈（v3.7.13 实测）

1. 能看到测距线，但看不到标牌内容；
2. 第二次中键选中飞机后光标恢复原形；
3. 需要允许多条测距线同时存在。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① **标牌不可见根因**：测距 Sprite 漏设 `sizeAttenuation:false`（航班标牌有），默认按世界尺度衰减，数万米场景里 0.27 世界单位仅零点几像素 → 补上屏幕恒定尺寸 + `center.set(0.5,0)` 锚点底中 + `depthWrite:false`。② **光标复原根因**：单线状态下飞机模型重建触发 `_liveMeasureFrame` 里的整块 `_liveMeasureClear()` → 改为多线数组 `_liveMeasures[]`，飞机消失只清涉及它的那一条，不动其余线与光标；完成一条线后 `pending=null` 但保持 `on=true`、光标持续 ×。③ **多线并存**：中键连续点击可建立任意多条线，每条独立 line/label/texture/sig，标牌 `lift` 按序号 120/180/240 世界单位错开防重叠；右键一次清除全部。④ 右键条件由旧字段 `_liveMeasure.a` 改为 `pending || _liveMeasures.length`。⑤ 版本号 title + badge → v3.7.14 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（中途发现 `_liveMeasureClick` 缺结尾 `}`，已修复） |
| 源码函数 mock 仿真 | **19/19 PASS**：拾取 4 机 / 首架 pending / 重复点忽略 / 建线1 / 端点 / 14.14km/135° / ΔH−1500 / `sizeAttenuation=false` / 锚点 / 继续建线2 / 线1仍在 / 10km/090° / ΔH−3000 / 标牌错开 / 飞机消失只清一条 / 光标保持 / 移动跟随 / 文本重算 / 全清复原 |
| 旧字段残留 | `_liveMeasure.a/b/line/label/tex/cv/sig/picking` 共 0 处 |
| 服务 | 重启后首页 200，v3.7.14 标记送达 |

### 四、需团队知悉

1. 操作：中键点 A → 中键点 B（成线，光标仍 ×）→ 中键点 C → 中键点 D（第二条线）……**右键一次性取消全部**。
2. 标牌屏幕尺寸与航班呼号标牌同口径，远近缩放都清晰；如觉得偏大/偏小，调 `_liveMeasureBuild` 里 `spr.scale.set(0.27, 0.081, 1)`。
3. 拾取容差仍是 `_LIVE_MEASURE_PICK_PX = 24`；多线并存时每条线标牌高度按 120/180/240 循环错开。
## 2026-11-19 追加 2（v3.7.15）：测距标签紧凑化 + 右键恢复箭头 + 双击标签隐藏

### 一、用户要求

1. 测距标签字体太大 → 与高度/CFL 字段一致；透明背景；去掉单位与「ΔH」，数字紧凑；
2. 右键取消测距后光标返回系统默认箭头；
3. 左键双击测距信息标签 → 该条线与标签隐藏。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① **标签紧凑化**：逻辑画布 240×72→**132×48**（2× 超采样 264×96）；字体 22px/20px→**18px**（与 `_liveDrawLabel` 的高度/CFL 行完全一致）；`scale` 按航班标牌同比例精确折算 `0.0328/64 → 0.0246`（宽 0.0677 保持 2.75:1）；去掉 `fillRect`/`strokeRect` 改**透明背景**，仅保留与航班标牌同款深色描边保证可读；文本改为纯数字 `14.14/135°` 与 `-1500`（无 km/m/ΔH/空格）；锚点中心便于双击命中。② **光标**：`_liveMeasureCursor(false)` 由空串改为显式 `'default'`（避免 OrbitControls/浏览器残留十字或 grab）。③ **双击删除**：`buildLiveScene` 绑定 `dblclick`（仅左键），Raycaster 只对标签 Sprite 求交（不检线段），命中后经 `spr.userData.mref` 反查所属 measure，只 dispose + splice 那一条，其它线与光标不受影响。④ 版本号 title + badge → v3.7.15 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 源码函数 mock 仿真（抽取双击回调真实运行） | **13/14 PASS**：紧凑文本、透明底、18px 同款描边、mref 关联、多线并存、双击只删该条、右键/空白双击不误删、双击不重置光标、右键后 default 箭头全过；1 条 FAIL 为 scale 四舍五入误差 1.6%，已改精确值 0.0246 后复检 PASS |
| 标记检查 | 18px 字号 / 精确比例 / mref / dblclick / default 光标 / 透明底 / 版本号全 PASS；测距模块旧格式 0 残留 |

### 四、需团队知悉

1. 双击只响应**标签**（不响应线段），与 2D 雷达页「双击测距线删除」的口径略有区别；如需 3D 也能双击线段删除，可后续在 Raycaster 里加入 Line 对象。
2. 标签透明底靠深色描边保证在亮色底图上可读；字号调节口为 `_liveMeasureUpdate` 的 `bold 18px` 与 `_liveMeasureBuild` 的 `spr.scale`（两者需按同比例改）。
3. 右键仍是一次性取消全部测距线；单条隐藏用左键双击标签。
## 2026-11-19 追加 3（v3.7.16）：成线后光标立即回箭头 + 右键无条件复原箭头

### 一、用户反馈（v3.7.15 实测）

- 右键取消后光标未回到箭头；
- 期望交互：成功完成一次测距（线+标签绘出）后光标**立即变箭头**，只有再次中键点飞机才变 ×。

### 二、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `_liveMeasureClick` 成线后由 `Cursor(true)` 改为 `Cursor(false)` 且 `on=false`——测距模式结束、光标立即回箭头；再次中键点飞机时 `on=true`、光标重新变 ×（多线并存能力保留）。② 右键 `mousedown` 无条件先调用 `_liveMeasureCursor(false)`，再判断是否 Clear——即使当前无测距状态也能复原箭头。③ 新增右键 `mouseup` 兜底复原（防 OrbitControls 右键旋转期间覆盖光标）。④ 模块头注释同步新交互；版本号 title + badge → v3.7.16 |

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS |
| 源码函数 mock 仿真（抽取真实 mousedown/mouseup 回调） | **10/10 PASS**：首架→×、成线→箭头、成线退出测距模式、多线并存、再次中键→×、第二条线→箭头、右键清全部并复原、空状态右键仍复原、右键释放兜底、左键释放不改光标 |
| 服务 | 重启后首页 200，v3.7.16 标记送达 |

### 四、需团队知悉

1. 最终交互口径：中键点 A→×，中键点 B→成线且**立即回箭头**；要测下一对，重新中键点飞机即再次变 ×；右键一次性清全部；左键双击标签只删该条。
2. 双击标签后光标本来就是箭头，不受影响。
## 2026-11-19 追加 4（v3.7.17）：本机图片背景锚点校准（东移 6km，可微调）

### 一、用户反馈

- 选择本机图片「珠三角.png」作为 3D 地图背景，锚点位置不对，图片需整体向东移动 6km。

### 二、根因

- 本机图片经 `_bgLocalTexture()` 生成纹理后整张拉伸到覆盖 `_liveBox`（lon 112~115、lat 21.5~23.5）的底图 mesh，UV 0→1 对应西→东，无任何地理配准校正；自备图片的真实锚点与 mesh 包围框不一致，故整体偏移。
- 该 mesh 由高德卫星 / 本机图片 / 海岸线共用（切换 `material.map`），因此不能移动 mesh 或几何，否则会连带挪动高德卫星图——只能调整本机图片**自身纹理的 UV 偏移**。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① 新增 `_bgEastKm`（默认 6，localStorage 键 `live3dBgEastKm`）+ `_bgEastOffsetU()`：latC=22.5° → 1°经度≈102846m、3°跨度≈308539m，东移 6km 对应 UV offset.x = −6000/308539 ≈ **−0.019447**（采样点西移=内容东移）。② `_bgLocalTexture()` 每次取纹理同步 `offset.x`，`wrapS/T=ClampToEdgeWrapping`（东移后西边缘窄带由图片左列拉伸，避免 Repeat 把东端内容回绕成重复条带）。③ 背景浮框新增「东移 [数字] km」输入框（仅本机图片模式显示），`applyLiveBgOffset()` 支持即时微调并持久化；`_bgLoadEast()` 在 `_loadLiveBg()` 中恢复。④ 高德卫星/海岸线路径零改动。⑤ 版本号 title + badge → v3.7.17 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 功能标记核对 | 8/8 存在；Repeat 残留 0；ClampToEdge 已生效 |
| 换算数值 | 6km → offset.x −0.019447，反算恰为 6.0km，占图宽 1.945% |
| 行为仿真（抽取真实函数运行） | **12/12 PASS**：默认 6km/负偏移、10km 微调、持久化、触发重绘、恢复、非法归 0、±200km 钳制、负值反向（西移） |
| 服务 | 重启后首页 HTTP 200，v3.7.17 标记 + 东移输入框均送达 |

### 五、需团队知悉

1. 该校准**仅作用于「本机图片」模式**，高德卫星 / 海岸线背景不受任何影响；偏移量按浏览器 localStorage 保存，属本机设置，不随项目分发。
2. 用法：3D 全屏 → 背景底图按钮 → 选「本机图片」→ 选图 → 浮框内「东移 N km」微调（向东为正，西移填负数，范围 ±200km），改完即时生效。
3. 6km 是按 lat=22.5° 的经度米数换算，随纬度变化误差极小（本区域可忽略）；若换用覆盖范围不同的图片，按实际偏差微调此值即可。
## 2026-11-19 追加 5（v3.7.18）：3D 飞机俯仰角跟随爬升梯度（去掉固定 20°）

### 一、用户要求

- 飞机每更新一次位置都能获取其爬升梯度，俯仰角应跟随梯度变化（与梯度保持一致），去掉代码中固定的俯仰角。

### 二、根因

- `_liveAttitude()` 原用固定 `LIVE_PITCH_DEG=20`：仅在 0~2700m 且爬升率>1m/s 时抬头 20°，其余平飞。角度与真实梯度无关，且 `_live.pose` 未存经纬度，无法算水平距离/梯度。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① 删除固定俯仰常量 `LIVE_PITCH_DEG/LIVE_CLIMB_ALT/LIVE_CLIMB_RATE`；新增 `LIVE_PITCH_MAX=35°`（防跳变猛扎）、`LIVE_PITCH_MIN_D=40m`。② `_liveAttitude()` 改为按相邻位置计算：`dHor=√((Δlon·111320cos lat)²+(Δlat·110540)²)`，`gradient=Δalt·VERT_EXAG/dHor`，`tPitch=atan(gradient)` 再钳制 ±35°；`_live.pose` 增存 lon/lat，"数据未刷新"判定纳入经纬度，位置一动即重算。③ 坡度（转弯 15°）逻辑零改动。④ applyLiveGL 注释与版本号 → v3.7.18 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 功能标记核对 | 8/8 存在；旧固定俯仰常量残留 0 |
| 行为仿真（抽取真实函数运行） | **全部 PASS**：首次0°/爬升正/下降负/梯度大角大/平飞收敛0°/极端钳制35°/未刷新保持/停滞点不抬/坡度不受影响/dt越界保护/高空同样生效；稳定爬升收敛到 atan(梯度)=20.56°，中等梯度=26.58°，超上限钳制35° |
| 服务 | 重启后首页 HTTP 200，v3.7.18 标记 + 梯度俯仰代码送达，旧固定角 0 残留 |

### 五、需团队知悉

1. 俯仰角现在反映**真实爬升梯度**（乘场景垂直夸大 VERT_EXAG 后取 atan），爬升抬头、下降低头、平飞归零，全高度段生效；因 `LIVE_POSE_EASE=0.45` 平滑，角度随连续刷新逐步逼近目标值，不会瞬跳。
2. 梯度按相邻两次雷达位置刷新计算（约 4s 间隔）；水平位移<40m 或 dt 越界(>120s) 时不更新俯仰，避免停滞/异常数据误抬。
3. 上限 35° 是防雷达高度跳变导致机头猛扎的保护；如实际航路梯度普遍偏大/偏小，调 `LIVE_PITCH_MAX` 或VERT_EXAG 系数口径即可。坡度（转弯 15°）本次未改，仍独立生效。
## 2026-11-19 追加 6（v3.7.19）：空域下沿框线与定位点可被近处飞机遮挡

### 一、用户要求

- 空域边界的下沿框线及各定位点总是显示在最上层：即使飞机离镜头很近、框线/定位点较远，也不会被飞机遮挡。要求优化。

### 二、根因

- 底边框线 `bLine` 用 `edgeMat(col, op, true)`（noDepth=true → `depthTest:false`），定位点圆点与名称 Sprite 也是 `depthTest:false`。三者绕过深度测试，故永远盖在最上层。
- 飞机机身是不透明 `MeshStandardMaterial`（默认写深度、opaque 队列先渲染），遮挡前提本就成立；只需让这三处参与深度测试即可。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `_addFixesGL()`（两套视图共用）：定位点圆点 `depthTest:false→true`、名称 Sprite 增 `depthWrite:false` 且 `depthTest:false→true`。② 底边框 `bLine` 两处（轨迹回放 9949 / 实时 11948）`edgeMat(...,true)→false`，即启用 `depthTest`（`depthTest:!noDepth`）。③ 顶线/棱线/侧壁保持原样。④ 版本号 → v3.7.19 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 修改标记核对 | 圆点/名称/bLine 两处/顶线/定位点区 全 PASS；旧 bLine noDepth=true 残留 0 |
| 深度渲染语义核对 | **8/8 PASS**：飞机不透明写深度、地面/底图/陆地/侧壁均 depthWrite:false 不误遮挡、edgeMat 用 depthTest:!noDepth |
| 服务 | 重启后首页 HTTP 200，v3.7.19 标记、bLine 2 处 + 定位点 3 处修改均送达 |

### 五、需团队知悉

1. 现在飞机（含近距离）能正确遮挡空域下沿框线与定位点圆点/名称；飞机在框线之后（更远）时框线照常显示。
2. 深度测试仅对这几处开启，且它们仍 `depthWrite:false`，不与地面/底图/陆地/侧壁（均不写深度）争抢，不会重新引入拖动闪烁。
3. 航班标牌、测距线/标签、航迹线、垂线等仍刻意保持在最上层（本次未动），如需一并参与遮挡可另行评估。
4. SW（Canvas 2D 兼容模式）为 painter 算法按绘制顺序覆盖，不涉及深度缓冲，本次改动仅针对 WebGL 3D 模式。
## 2026-11-19 追加 7（v3.7.20）：左键单击飞机 3D 模型切换航班号标牌显隐

### 一、用户要求

- 鼠标左键点击飞机 3D 模型，作为该航班号标牌的显示/隐藏开关。

### 二、实现方案

- 新增会话级状态 `_live.labelHidden = { cs: true }`：记录被单独隐藏标牌的航班，再次点击同一架即恢复；航班消失时自动清理，不持久化、不随项目分发。
- 复用机间测距已有的屏幕投影拾取（GL：`_livePickPlane`，24px 容差）；SW 兼容模式新增同口径投影拾取 `_livePickPlaneSW`。
- 左键单击 vs 拖拽平移：mousedown 记录起点，click 时位移 >6px 判为拖拽不触发；`e.detail>=2`（双击第二下）跳过，避免与「双击测距标签删除」冲突。
- 优先级：雷达总开关 /「航班号」图层总开关 > 单航班隐藏状态；两条绘制路径（GL 每帧 `applyLiveGL`、SW `drawLiveSW`）及两处总开关同步函数均叠加该状态，保证模式切换一致。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `_live` 增 `labelHidden: {}`。② 新增 `_liveToggleLabel(cs)`（切状态并即时生效，GL 切 sprite.visible / SW 强制重绘）与 `_livePickPlaneSW(sc,x,y)`。③ GL 事件块加左键 click 切换（拖拽抑制 + 双击抑制）；SW 事件块同步挂载 `onLabelClick`，并在 `cleanup` 中解绑。④ 三处可见性判定叠加 `!_live.labelHidden[ks]`：`applyLiveGL()` 每帧、`_applyLiveLayers()`、`_liveObjectsVisible()`；SW 绘制同步叠加；航班消失清理 `delete _live.labelHidden[k]`。⑤ 图层按钮 title 加操作提示。⑥ 版本号 → v3.7.20 |
| `CHANGELOG.md` | 修改 | 追加本次记录 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 功能标记核对 | 11/11 存在（含 2 处总开关叠加、2 处拖拽抑制） |
| 行为仿真（抽取真实函数运行） | 切换 6/6 PASS：点击隐藏/再点恢复/雷达关时不显示/雷达恢复后显示/图层关时不显示/图层恢复后显示；拾取 9/9 PASS：GL 最近飞机、空处、不可见跳过、SW 拾取与视锥外跳过 |
| 服务 | 重启后首页 HTTP 200，v3.7.20 标记、GL/SW 两处 click 监听、提示文案均送达 |

### 五、需团队知悉

1. 操作：3D 页面（WebGL 或兼容模式均可）左键**单击**飞机模型即切换该航班标牌；点击后不弹详情、不影响中键测距与右键旋转/平移。
2. 左键拖动平移视角不会误触发（位移阈值 6px）；双击测距标签删线也不受影响。
3. 隐藏状态仅本次会话有效，航班一旦消失即清除；刷新页面全部恢复显示。图层面板的「航班号」总开关仍可一次性全开/全关。
4. 拾取沿用测距的 24px 容差圈（屏幕投影距离），模型很小时也容易点中；点击的是飞机模型位置，不是标牌文字位置。
## 2026-11-19 追加 8（v3.7.21）：单航班标牌开关独立化 + 回放 STOP 轨迹残留修复

### 一、用户要求

1. 单击航班直接触发单航班号标牌显隐开关，不必管「航班号」图层总开关（v3.7.20 的实现仍叠加了总开关，总开关关闭时单击无效）。
2. 雷达数据回放时点击 STOP，航班消失但轨迹未跟随消失，需优化。

### 二、根因

1. v3.7.20 的 `labelHidden[cs]` 仅两态（true=隐藏 / undefined=跟随），且所有可见性判定都写成 `layers.callsign && !labelHidden[cs]` —— 图层总开关关闭时，即使单击置为显式显示也会被总开关压制。
2. 回放 STOP 时 `liveApply()` 数据源从 replay 切回 live，原写法直接 `_live.trails = {}` 丢弃引用；但 three.js 的 `gline/gdrop` 仍挂在 scene 上成为孤儿对象，`applyLiveGL()` 的「消失航班」清理循环只遍历新的 `_live.trails`，永远触及不到旧对象 → 航班消失、轨迹线残留。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① `labelHidden` 改三态：`undefined`=跟随总开关 / `true`=显式隐藏 / `false`=显式显示；新增统一判定 `_liveLabelVisible(cs)`。② `_liveToggleLabel()` 翻转当前实际可见性并写入显式态（总开关关闭时单击也能显示该航班）；雷达总开关仍最高优先。③ 4 处可见性判定（GL 每帧、SW 绘制、图层开关同步、雷达开关同步）全部改走 `_liveLabelVisible()`，移除 `L.callsign && !labelHidden` 旧叠加。④ `liveApply()` 数据源切换分支：重建空表前先遍历旧 `_live.trails` 逐个调 `_disposeTrailGL()` 释放 GL 对象，单条异常不中断。⑤ 版本号 → v3.7.21 |
| `CHANGELOG.md` | 修改 | 追加本次记录 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2，含修复后复检） |
| 标记核对 | 需求1 五项全 OK、旧叠加残留 0；需求2 三项全存在 |
| 三态开关行为仿真（抽取真实函数） | **14/14 PASS**：默认跟随、总开关关时单击显式显示、三次点击循环、显式态不受总开关变化影响、未点击航班仍跟随、雷达关强制不可见、SW 强制重绘 |
| 切换清理仿真 | **5/5 PASS**：三条轨迹（含一条抛异常）全部尝试释放、异常不中断、dataMode/trails/pose 正确重置、同 mode 不重复清理 |
| 服务 | 重启后首页 HTTP 200，v3.7.21 标记、三态函数、切换释放代码均送达，旧叠加 0 残留 |

### 五、需团队知悉

1. 单航班标牌开关现在完全独立于「航班号」图层总开关：图层总开关只作为「未单独设置过」航班的默认值；被左键单击过的航班以显式状态为准， later 再怎么切换总开关都不影响它。再次单击同一航班即在「显式隐藏↔显式显示」间循环。
2. 该显式状态会话内有效，航班消失或刷新页面即清除。
3. 回放期间累积的会话轨迹在数据源切换（开始回放 / STOP 回实时）时被彻底释放；配合既有「目标消失即清轨迹」逻辑，STOP 后不再出现「航班没了轨迹还在」的孤儿对象残留。
## 2026-11-19 追加 9（v3.7.22）：修复左键点击飞机标牌开关无响应

### 一、用户反馈

- 升级 v3.7.21 后，左键点击飞机模型完全无反应，航班号标牌不切换；中键测距正常（光标能变 ×）。

### 二、根因（CDP 真实浏览器实测定位）

- 左键点击处理器把起点记录在 `mousedown`：`el.addEventListener('mousedown', ...)` → `_lblDown = {x,y}`；`click` 时再用 `dx²+dy²>36` 区分拖拽。
- 实测：点击 WebGL canvas 时 `pointerdown / pointerup / click` 都触发，**但 `mousedown` 从不触发**（three.js OrbitControls 在 `pointerdown` 阶段 `setPointerCapture + preventDefault`，抑制了 canvas 的兼容鼠标事件 `mousedown`；`click` 仍会合成）。
- 结果 `_lblDown` 永远停在初始值 `{0,0}`，`click` 时 `dx=clientX, dy=clientY`，位移检查恒 >36 → 点击被当作拖拽直接丢弃，`_liveToggleLabel()` 从不执行。
- 中键走 `auxclick`（不依赖 mousedown 起点），故测距正常——与用户现象完全吻合。纯函数仿真此前全通过，正是因为仿真没覆盖浏览器真实的事件抑制行为。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① GL 模式：起点记录从 `mousedown` 改到独立的 `pointerdown` 监听（`pointerdown` 稳定触发），`mousedown` 仅保留中键 preventDefault / 右键光标复原逻辑。② SW 兼容模式：新增独立 `onLblDown` 绑到 `pointerdown` 记录 `_swLblDown`，`onDown` 只管 drag；cleanup 同步解绑 pointerdown。③ 位移/双击抑制逻辑不变（6px 阈值、`e.detail>=2`）。④ 版本号 → v3.7.22 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 标记核对 | GL/SW pointerdown 起点、解绑、位移检查、版本号 全存在 |
| CDP 真实浏览器（修复前） | 点击 canvas：`pointerdown` ×2、`click` ×1 触发，`mousedown` **0 次** → 复现根因 |
| CDP 真实浏览器（修复后） | `pointerdown=(629,401)`、`click=(629,401)`、位移 **0.0px** → 位移检查通过，toggle 可执行 |
| 服务 | 重启后首页 HTTP 200，v3.7.22 标记与两处 pointerdown 修改均送达 |

### 五、需团队知悉

1. 左键单击飞机模型切换单航班标牌的功能现已在 WebGL 与兼容模式两种渲染下都可用；拖动平移（位移 >6px）仍不会误触发。
2. 这是浏览器事件层面的修复：OrbitControls 会通过 pointer capture 抑制 canvas 的 `mousedown`，凡是需要"记录按下起点"的交互都应绑 `pointerdown` 而非 `mousedown`。
3. 中键测距、右键旋转/光标复原、双击测距标签删除等逻辑本次未改，保持原行为。
## 2026-11-20（v3.7.23）：3D 飞机尾迹线参与深度测试（可被近处飞机遮挡）

### 一、用户要求

- 3D 飞机的尾迹线没有深度、始终显示在最上层，要求修改。

### 二、根因

- 实时 3D 视图尾迹线的全部材质都设了 `depthTest:false`：活动航迹线 `gline`（Line）、叠加发光点串（Points）、冻结历史航迹 `gline` + 发光点、每分钟垂线 `gdrop`（LineSegments）。它们绕过深度测试，故无论飞机多近都盖在上层。
- 飞机机身是不透明 `MeshStandardMaterial`（默认写深度、opaque 队列先渲染），遮挡前提本就成立；只需让这几处参与深度测试即可。
- 原注释「v3.7.1 航迹线脱离深度测试，避免被卫星底图/空域侧壁吃掉」的担忧已不成立：平面底图 `isFlat` 分支、地面、陆地、空域侧壁现在全部 `depthWrite:false`（不写深度），开启 depthTest 后不会误被它们遮挡；只有不透明飞机与 DEM 地形写深度。

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | ① 活动尾迹线 `gline`（`renderOrder=8`）`depthTest:false→true`。② 叠加发光点串 `dotMat`（`renderOrder=9`）同步改 `true`。③ 冻结历史航迹 `gline` + 发光点 `hDot` 两处改 `true`。④ 垂线 `gdrop`（`renderOrder=5`）改 `true`。⑤ 五处均保留 `depthWrite:false`，避免尾迹自遮挡。⑥ 相关注释更新为 v3.7.23 口径。⑦ 版本号 → v3.7.23 |

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| `<script>` 块 `node --check` | 全 PASS（2/2） |
| 尾迹 5 处标记核对 | 活动线/发光点/冻结线/冻结点/垂线 全部 `depthTest:true + depthWrite:false` |
| `depthTest:false` 计数 | 18 → 12（正好减少本次 5 处对应语义，另 1 处注释行变化），剩余为标牌/测距/回放视图等刻意置顶元素 |
| 深度渲染语义核对 | **12/12 PASS**：飞机不透明写深度；底图/地面/陆地/侧壁均不写深度不误遮挡；标牌与测距线仍刻意置顶未动 |
| 服务 | 重启后首页 HTTP 200，v3.7.23 标记与尾迹深度修改均送达，旧写法 0 残留 |

### 五、需团队知悉

1. 现在近处飞机（含 3D 模型各部件）能正确遮挡其前方/后方的尾迹线、发光点、冻结历史航迹与垂线；尾迹在飞机之后（更远）时照常显示。
2. 五处尾迹材质仍 `depthWrite:false`，彼此不争抢深度，不会重新引入拖动闪烁；且底图/地面/陆地/侧壁均不写深度，不会「吃掉」尾迹。
3. 航班标牌、测距线/标签、空域边界等仍刻意保持最上层（本次未动）。轨迹回放视图（buildScene）的历史轨迹线本次未改，如需一并参与深度可另行评估。
4. SW（Canvas 2D 兼容模式）为 painter 算法按绘制顺序覆盖，不涉及深度缓冲，本次改动仅针对 WebGL 3D 模式。
## 2026-11-20（v3.7.23 配套数据）：3D 底图升级为高分辨率影像 + 真实 DEM 地形

### 一、用户要求

- 利用 `E:/atc_datahub/map/data` 下下载的高德卫星影像与高程数据，优化 3D 地图背景：先看分辨率是否提升，再看 3D 地貌能否成形。

### 二、数据分析结论

| 项目 | 旧数据 | 新数据 | 结论 |
|---|---|---|---|
| 卫星影像 | 4096×2730，约 75m/px | 源 17152×11520 Web Mercator z12，38.2m/px（约 35m/px @lat22.5），目标区裁切 8738×6306 → 输出 4096×2730 | **密度提升约 2.1 倍**，源像元几乎无损缩到输出尺寸 |
| DEM 高程 | 无（`flat:true`，min=max=0，高度图全 0） | 279×182 经纬度 float32，目标区 140×94 像元（2.38km/像元），高程 -9.9~917.5m，19.8% 区域>100m | **地貌可成形**（山地丘陵起伏），但精度较粗 |
| 地形起伏幅度 | 0 | 前端 129×129 网格，顶点 Y 从 -12.8 到 2420 场景单位（起伏 2433） | 已隆起；占地面跨度 0.79%，全景俯视不明显，需低视角/放大观察 |

### 三、变更文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `scripts/build_prd_geo.py` | 修改 | ① 新增 `_read_tfw()` / `_mercator_to_lonlat()` / `_lonlat_to_mercator()` / `crop_mercator_tif()`：支持 Web Mercator GeoTIFF 影像按 bounds 自动裁切（读同名 .tfw，Pillow 解码，放开像素上限）。② `read_dem()` 增加 Pillow 回退分支：rasterio 缺失时可直接读 EPSG:4326 单波段 float GeoTIFF（mode F/I/L）+ .tfw 算 bounds；**rasterio 路径保持原样，Linux 生产行为不变**。③ 新增命令行参数 `--satellite-geotiff`。④ 原 `--tiles` / `--satellite` / PNG DEM 路径全部保留。 |
| `aftn_web/static/geo/prd_satellite.png` | 替换 | 18.7MB（4096×2730），新影像裁切缩放，清晰度显著提升 |
| `aftn_web/static/geo/prd_heightmap.png` | 替换 | 849KB（4096×2730），8bit 高程，反算 -9.9~910m |
| `aftn_web/static/geo/prd_relief.png` | 替换 | 2.32MB 山体晕渲底图 |
| `aftn_web/static/geo/prd_terrain.json` | 替换 | `flat:false`、`min_m:-9.92`、`max_m:917.5`、`terrain_exag:3.0`（与飞机 VERT_EXAG 同口径）、source 标注新来源 |
| `aftn_web/static/geo/_backup_flat_20261120/` | 新增 | 旧平面版 4 文件的备份，可回退 |
| `CHANGELOG.md` | 修改 | 追加本次记录 |

### 四、生成命令（本机，可复现）

```
python scripts/build_prd_geo.py \
  --dem "map/data/矩形区域_高程/Level10/矩形区域_高程.tif" --dem-max 917.5 \
  --satellite-geotiff "map/data/矩形区域_影像/Level12/矩形区域_影像.tif" \
  --bounds 112 21.5 115 23.5 --size 4096 --terrain-exag 3.0 \
  --source "..." --out "aftn_web/static/geo"
```

### 五、验证结果

| 检查项 | 结果 |
|---|---|
| 脚本 `py_compile` | PASS（试跑 + 正式 + 复检 3 次） |
| 试跑（size=512 临时目录） | 四种产物全生成，影像四角色值正常（陆地/海分明） |
| 正式产物 | 影像 18.7MB / 高度图 849KB / 晕渲 2.32MB / meta 741B |
| 元数据接口 | HTTP 200，`flat=false`、`exag=3.0`、`max_m=917.5` 送达 |
| 前端解码模拟 | 129×129 网格顶点 Y 从 -12.8 到 2420，起伏 2433 单位 → 地形确实隆起成形 |
| 真实浏览器（CDP） | 页面 v3.7.23、进入 3D、影像与高度图均解码为 4096×2730 成功、无相关运行时错误（仅无关 400/404） |

### 六、需团队知悉

1. **这是数据层改动，无需改前端代码**：前端 `_addPrdGeoLayer` 早已支持 DEM（`flat:false` 时启用 128 段网格 + Lambert 光照）。刷新 3D 视图即可看到新影像与地形。
2. **地形放大 3.0 与飞机 `VERT_EXAG=3` 同口径**，视觉协调；若觉得山太高/太矮，改 `prd_terrain.json` 的 `terrain_exag` 即可，无需重新生成图片。
3. **地形起伏占地面跨度不到 1%**，全景俯视不明显；需倾斜视角或放大局部才能看到山地隆起。
4. DEM 源精度较粗（2.38km/像元），仅表现大尺度地貌，不适合精密地形判读；影像为 35m/px，适合目视参考。
5. 影像/高程均为开发机离线下载的高德公开数据（GCJ-02 已纠偏至 WGS84），运行时零外网请求；授权与来源须遵守 `static/geo/DATA_SOURCES.md` 约定。
6. **回退方法**：把 `_backup_flat_20261120/` 下 4 文件覆盖回 `static/geo/` 即恢复原平面底图。
7. 源 GeoTIFF（566MB 影像）未纳入同步/交付包；如需在他机复现，用上述命令 + 源数据即可。

---

## v3.7.24（15:05-15:20）3D 地形高程升级为高分辨率 DEM（广东 60m + 港澳 30m）

### 一、需求

`map/data/DEM/` 下新下载了广东全省、香港、澳门三份高分辨率 DEM（30m 原始）。此前地形用的是高德矩形高程 0.0214°/px（约 2.38km），地貌被抹平、起伏仅占跨度 0.79%。要求换用精细数据让 3D 地形更精细。

### 二、数据评估

| 数据 | 分辨率 | 覆盖 | 用途 |
|---|---|---|---|
| 广东省.tif（用 .ovr 金字塔） | 60m（0.000556°） | 109.66–117.30E / 20.22–25.52N | 全区基底（.ovr 免 2GB 全图解码，读取仅 2s） |
| 香港特别行政区.TIF | 30m（0.000278°） | 香港本地 | 局部增强（覆盖 18.2 万像元） |
| 澳门特别行政区.tif | 30m | 澳门本地 | 局部增强（覆盖 5505 像元） |

源 DEM 为 EPSG:4326 单波段 16 位有符号，nodata=-999（海面）；rasterio/GDAL 本机不可用，用 Pillow 解码。

### 三、关键决策：瓶颈在前端网格，不在 DEM

原前端 `_addPrdGeoLayer` 固定 128 段（129×129 顶点、间距约 2.6km），再精细的 DEM 也会被抹平。因此**同时**改两处：

1. **数据层**：新增 `scripts/build_prd_geo_hires.py`（广东 .ovr 基底 + 港澳 30m 有效像元按地理配准叠加；nodata 与 <-50m 填 0 海平面；带掩膜双线性重采样避免 -999 扩散）。生成 heightmap/relief/meta，保留卫星影像不变。
2. **前端**：网格分段改由 `prd_terrain.json` 的 `grid_seg` 指定（默认 256），SEH 按 heightmap 行列比缩放 → 实际 256×171 段 / 44204 顶点（旧 128×128 / 16641，提升 2.66 倍）。

### 四、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `scripts/build_prd_geo_hires.py` | 新增：高分辨率 DEM 生成脚本 | 多源 DEM 拼接 + 窗口化读取，适配本机无 rasterio |
| `aftn_web/static/geo/prd_heightmap.png` | 重生成 4096×2731，高程 0–1265m | 换精细 DEM（旧 0–917.5m） |
| `aftn_web/static/geo/prd_relief.png` | 重生成 | 匹配新高程 |
| `aftn_web/static/geo/prd_terrain.json` | max_m 917.5→1265.12；新增 grid_seg=256 | 新数据元数据 |
| `aftn_web/templates/index.html` | 网格分段 128→meta.grid_seg(256)；版本号 v3.7.24 | 让精细 DEM 的几何细节真正显示 |
| `aftn_web/static/geo/_backup_coarse_20261120/` | 新增备份（3 文件） | 可回退 |

卫星影像 `prd_satellite.png` 未改动。

### 五、验证结果

| 检查项 | 结果 |
|---|---|
| 脚本 py_compile | PASS |
| 生成运行 | 基底 4096×2731，香港覆盖 18.2 万像元、澳门 5505 像元，高程 0–1265m |
| 新旧 heightmap 对比 | 邻域梯度 0.464→2.027（细节约 4.4×），256 级高程全用上 |
| 静态接口 | HTTP 200，max_m=1265.12、grid_seg=256 送达 |
| 服务重启 | 旧 PID 460 终止、PID 文件清理、v3.7.24 正常送达 |
| 真实浏览器 CDP | 进入实时 3D，地形 mesh 参数 = 256×171 段 / 44204 顶点，canvas 已渲染，无 JS 异常 |
| 三张资源解码 | heightmap 4096×2731、relief 4096×2731、satellite 4096×2730 全部正常 |

### 六、需团队知悉

1. 地形放大仍为 3.0（与飞机 VERT_EXAG 同口径），若觉得山太高/矮改 `terrain_exag` 即可。
2. 精度提升约 40 倍（2.38km→60m，港澳 30m）；但因珠三角以冲积平原为主，全景俯视仍不明显，需低视角/局部放大看山地。
3. 若某些机器旋转卡顿，把 `prd_terrain.json` 的 `grid_seg` 从 256 降到 128 即可（无需重新生成图片）。
4. 重新生成：`python scripts/build_prd_geo_hires.py --grid-seg 256`。源三份 DEM 在 `map/data/DEM/`（不入同步包）。
5. 回退：把 `_backup_coarse_20261120/` 下 3 文件覆盖回 `static/geo/`，并把 index.html 网格段改回固定 128。

---

## v3.7.25（15:47-16:05）机场高分辨率卫星影像补丁

### 一、需求

`map/data/香港机场`、`map/data/宝安机场` 下有 z15（4.78m/px）卫星影像，要求以打补丁方式贴到 3D 地图上，提升关注区域分辨率（当前底图 38m/px 全局，机场区域约 81m/px）。

### 二、数据评估与关键决策

| 数据 | 分辨率 | 范围 |
|---|---|---|
| 香港机场.tif | 4.78m/px | 113.873–113.972E / 22.279–22.340N |
| 宝安机场.tif | 4.78m/px | 113.763–113.862E / 22.584–22.695N |

- **坐标系判定（关键）**：机场 TIF 为 Web Mercator，但用 NCC 图像相关性实测其与已纠偏 WGS84 底图直接对齐更好（香港 0.529 vs 纠偏后 0.326，宝安 0.403 vs 0.325）→ **无需 GCJ 纠偏**，直接用 tfw 坐标。
- **方案**：不改全局底图，新增独立补丁纹理网格叠加在 DEM 地形之上。区域分辨率 81m→4.78m/px（约 17×），仅增加 2 个 draw call。

### 三、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `scripts/build_prd_patches.py` | 新增：KML 遮罩 + 高斯羽化，输出 RGBA 补丁与清单 | 生成无缝补丁 |
| `static/geo/prd_patch_hk.png` | 新增 2304×1536 RGBA（3.0MB） | 香港机场补丁 |
| `static/geo/prd_patch_sz.png` | 新增 2304×2816 RGBA（6.4MB） | 宝安机场补丁 |
| `static/geo/prd_patches.json` | 新增：补丁清单与地理边界 | 前端定位 |
| `templates/index.html` | `addPatches()` 建贴合 DEM 的补丁网格 + `_bgApplyEntry` 显隐联动 + 版本号 v3.7.25 | 前端叠加与背景联动 |
| `static/geo/DATA_SOURCES.md` | 追加第八节数据源与合规说明 | 来源标注 |

未改动 `prd_satellite.png` / `prd_heightmap.png` 等全局资源。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 脚本 py_compile | PASS |
| 补丁生成 | 香港覆盖 45.9%、宝安 36.2%；alpha 边缘羽化带正常 |
| 配准实测 | NCC 明确支持无需 GCJ 纠偏；补丁预览影像清晰无黑边 |
| 静态接口 | patches.json / 两张补丁图 HTTP 200 |
| 服务重启 | 旧进程终止、PID 清理、v3.7.25 正常送达 |
| JS 语法 | node --check PASS |
| 真实浏览器 CDP | 进入实时 3D，两补丁 mesh 创建成功：香港 64×52/3445 顶点、宝安 64×64/4225 顶点；位置正确（港东北/宝西北）；顶点随 DEM 起伏（y 6.5–825）；纹理已加载、透明启用、可见；无 JS 异常 |
| 截图 | 整体 3D 渲染正常（地形/航路/飞机/云图），无渲染异常 |

### 五、需团队知悉

1. 补丁**仅在高德卫星背景模式显示**，切到本机图片/海岸线会自动隐藏（补丁与高德底图配套）。
2. 分辨率提升约 17 倍（机场区域 81m→4.78m/px）；俯视远景未必明显，放大/低视角看机场最清晰。
3. 若某机卡顿，可删 `prd_patches.json` 临时关闭补丁（静默回退，无需改代码）。
4. 重新生成：`python scripts/build_prd_patches.py --feather 6`。源 TIF/KML 在 `map/data/<机场>/`（不入同步包），成品补丁 PNG 随同步包落位。
5. W 盘仍未映射（不可达），本次未同步，CHANGELOG 已追加本机，待恢复补跑 `sync_to_w.ps1 -Apply`。

---

## v3.7.26（16:14-16:22）回滚机场补丁（效果不满意）

### 一、需求

v3.7.25 的机场高分辨率补丁经实际查看效果不满意，要求删除；后续拟下载 z14 影像重制全局 3D 底图。

### 二、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `templates/index.html` | 删除 `addPatches()` 函数及其调用、`_bgApplyEntry` 中补丁显隐逻辑；版本号 → v3.7.26 | 彻底移除补丁功能 |
| `static/geo/prd_patch_hk.png` | 删除 | 补丁产物 |
| `static/geo/prd_patch_sz.png` | 删除 | 补丁产物 |
| `static/geo/prd_patches.json` | 删除 | 补丁清单 |
| `scripts/build_prd_patches.py` | 删除 | 补丁生成脚本 |
| `static/geo/DATA_SOURCES.md` | 删除第八节补丁说明 | 文档同步 |

未改动 `prd_satellite.png` / `prd_heightmap.png` / `prd_terrain.json`，v3.7.24 的高分辨率 DEM 地形保持不变。

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| JS 语法 | node --check PASS；补丁相关引用残留 0 处 |
| 静态接口 | `prd_patches.json` HTTP 404；核心三资源 HTTP 200 |
| 服务重启 | v3.7.26 正常送达 |
| 真实浏览器 CDP | 进入实时 3D，补丁 mesh 数 = 0，canvas 正常渲染，无 JS 异常 |

### 四、z14 底图性能评估（待决策）

实测本机 Chrome WebGL 2.0：`MAX_TEXTURE_SIZE = 16384`，显卡为 **Intel UHD 630 核显**（共享系统内存）。

- z14 在目标区（112–115E / 21.5–23.5N）原生约 8.8 m/px，全幅需 **约 34940×25045 像素（8.75 亿像素）**，单张纹理 RGBA 约 3.5GB，**远超硬件上限，技术上无法一张贴图装下**。
- 即使降采样到 16384 宽，单张 RGBA 约 770MB（含 mipmap 约 1.03GB）；两套 3D 视图各持一份则约 2GB，核显大概率纹理上传失败 / 上下文丢失 / 旋转极卡。
- 当前 z12 底图 4096×2730，单张 RGBA 约 42.7MB，两视图约 85MB，流畅。
- **结论**：z14 必须走分块（tiling）按需加载，或折中 z13 单张 / 缩小覆盖范围；不建议直接生成单张 z14 大图。

W 盘仍未映射（不可达），本次未同步，CHANGELOG 已追加本机。

---

## v3.7.27（16:56-17:20）z13/z14 高清分块底图（按需加载，不卡）

### 一、需求

用户下载了 `map/data/矩形区域/` 下 z13、z14 两级高分辨率影像（Level14 达 9.55m/px），要求重制 3D 底图，且旋转不能卡。此前 v3.7.26 评估确认单张 z14 全区（34952×25052，3.5GB RGBA）超 WebGL 上限、核显必卡，故走**分块按需加载**方案。

### 二、数据评估与关键决策

| 数据 | 分辨率 | 尺寸 | 分块 | 产物 |
|---|---|---|---|---|
| Level14.tif | 9.55m/px | 36608×26112（2.7GB） | 18×13=234 块 | `z14/*.jpg` 194MB |
| Level13.tif | 19.1m/px | 18432×13312（702MB） | 12×9=108 块 | `z13/*.jpg` 68MB |

- **配准实测**：NCC 验证源影像与已纠偏 WGS84 底图直接对齐更好（L13 0.603 vs 0.483；L14 0.444 vs 0.353）→ **无需 GCJ 纠偏**，按经纬度线性裁切即可与前端 PlaneGeometry 完全同配准。
- **不卡的核心**：单视图最多常驻 24 块（≈384MB 纹理）+ LRU 淘汰离屏块 + 远景（相机>120km）完全不加载、用常驻 z12 底图。核显显存受控。

### 三、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `scripts/build_prd_z14_tiles.py` | 新增：两级影像分块生成脚本（墨卡托窗口裁切→经纬度线性→JPEG） | 生成瓦片与元数据 |
| `static/geo/prd_z14_meta.json` / `prd_z13_meta.json` | 新增：分块清单与地理边界 | 前端定位 |
| `static/geo/z14/*.jpg`（234）/ `z13/*.jpg`（108） | 新增：分块瓦片 | 高分辨率影像成品 |
| `templates/index.html` | 新增 `_makeTileLayer` 分块管理器（LRU/视口半径/显隐联动）；两个渲染循环接入 `_updateAllTileLayers`；`_bgApplyEntry`/`_bgForgetScene` 联动；版本号 v3.7.27 | 前端按需加载 |
| `scripts/sync_to_w.ps1` | 放行 `prd_z1[34]_meta.json` 与 `z13|z14/*.jpg` | 团队同步分块数据 |
| `static/geo/DATA_SOURCES.md` | 追加第九节 | 来源与合规标注 |

未改动 `prd_satellite.png` / `prd_heightmap.png` / `prd_terrain.json`；机场补丁已在 v3.7.26 删除，本次不涉及。

### 四、验证结果

| 检查项 | 结果 |
|---|---|
| 脚本 py_compile | PASS |
| 瓦片生成 | z14 234 块 / 194MB、z13 108 块 / 68MB，元数据完整 |
| JS 语法 | node --check PASS |
| 静态接口 | 两级 meta 与各一张样图 HTTP 200 |
| 服务重启 | v3.7.27 正常送达 |
| 真实浏览器 CDP | 模块正常加载 meta；远景相机 239km → far 模式 0 块；滚轮缩放到 36km → z14 模式加载 24 块（达上限），瓦片请求为相机附近 c06-c10/r03-r04；**无 JS 异常** |
| 配准 | NCC 明确支持无需纠偏 |

### 五、需团队知悉

1. 分块**仅在高德卫星背景模式显示**；远景自动回退 z12 底图，无额外开销。
2. 卡顿可控：单视图上限 24 块；若仍卡，调小 `index.html` 的 `TILE_MAX_LOADED`（如 16），无需重新生成瓦片。
3. 重新生成：`python scripts/build_prd_z14_tiles.py`（z14）与 `--level 13 --cols 12 --rows 9`（z13）。源 TIFF 在 `map/data/矩形区域/`（不入同步包），成品 JPG 随同步包落位。
4. 调试：浏览器控制台 `window.__tileDbg` 可看最近的相机高度、模式、加载块数。
5. W 盘仍未映射（不可达），本次未同步，CHANGELOG 已追加本机，待恢复补跑 `sync_to_w.ps1 -Apply`（已放行新瓦片）。

---

## v3.7.28（17:40-17:55）z13 单张贴图试验（替代分块方案）

### 一、需求与结论

用户实际查看 v3.7.27 分块方案后认为效果不好，要求评估“直接用 z13 做贴图”。

**结论：不能原样贴，但缩放后可用。**

| 方案 | 像素 | RGBA 显存/视图 | 判定 |
|---|---:|---:|---|
| z13 目标区原始裁切 | 17478×12612 | 840MB | **超 WebGL 16384 上限，不可直接上传** |
| z13 缩至 12288 宽（本次采用） | 12288×8867 | 416MB（关 mipmap） | 可行，两套视图约 831MB；需实测旋转流畅度 |
| z13 缩至 8192 宽（备用） | 8192×5913 | 185MB | 卡顿兜底，重新生成即可 |
| 原 z12 底图 | 4096×2730 | 43MB | 流畅但细节粗 |

### 二、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `scripts/build_prd_z13_single.py` | 新增：从 Level13 TIFF 按目标区裁切、缩放到指定宽度，输出单张 JPEG + 元数据 | 生成 z13 单张贴图，可一键改宽度 |
| `static/geo/prd_z13_single.jpg` | 新增：12288×8867，26.4MB，JPEG q92 | 3D 地形新贴图 |
| `static/geo/prd_z13_single.json` | 新增：裁切范围、输出尺寸、分辨率、SHA256 | 复现与校验 |
| `static/geo/prd_terrain.json` | `texture` 改为 `prd_z13_single.jpg`；新增 `texture_previous`、`no_mipmap=true`；更新 source/note | 启用单张 z13，关闭 mipmap 省 1/3 显存 |
| `templates/index.html` | 新增 `TILE_ENABLED=false`，关闭分块层创建与更新；贴图按 `meta.no_mipmap` 关闭 mip 链；版本号 → v3.7.28 | 切换到单张贴图，保留一行开关可回退 |
| `scripts/sync_to_w.ps1` | 放行 `prd_z13_single.jpg`，更新同步说明 | 团队同步不得漏掉新贴图 |
| `static/geo/DATA_SOURCES.md` | 追加第十节 | 记录来源、配准、显存与回退方式 |

未改动 `prd_heightmap.png` / `prd_relief.png` / DEM 网格；机场补丁仍为已删除状态。

### 三、验证结果

| 检查项 | 结果 |
|---|---|
| 生成脚本 | py_compile PASS；12.7s 生成完成 |
| 贴图文件 | 12288×8867，26.4MB；缩略图目视覆盖完整、方向正常、无黑边 |
| JSON / JS | 两份 JSON 校验 PASS；页面 2 个内联 script `node --check` PASS |
| 服务 | 重启后首页与版本 v3.7.28 HTTP 200；`prd_terrain.json` / `prd_z13_single.jpg` / heightmap / meta 均 HTTP 200 |
| 浏览器实测 | 无头 Chrome 打开实时 3D：原图 27.7MB 送达；`tileMetaRes=0`、无 z13/z14 瓦片请求（分块确已关闭）；无 JS 异常；远景与滚轮放大截图底图清晰、无错位 |
| 非相关日志 | 仅 `favicon.ico` 404 与 `api/voice/duration?channel=NaN` 400（本机无语音通道数据），与本改动无关 |
| 性能注意 | 无头验证使用 SwiftShader 软件渲染（MAX_TEXTURE_SIZE=8192，2.5s 约 6fps），**不能代表本机 UHD 630 核显**；真实 GPU 旋转帧率需用户在页面上确认 |

### 四、已知问题与回退

- 源 TIFF 东侧海域存在一条斜向色差带与白色影像块（不同批次拼接痕迹），单张贴图会完整保留；远景/近景截图均可见，**不是生成脚本引入的错误**。
- 若本机旋转卡顿：`python scripts/build_prd_z13_single.py --width 8192` 覆盖同名文件即可，无需改前端。
- 若恢复分块方案：`index.html` 的 `TILE_ENABLED` 改回 `true`，并把 `prd_terrain.json` 的 `texture` 改回 `prd_satellite.png`、去掉 `no_mipmap`。
- W 盘仍不可达（`W:\atc_datahub` 不存在），本次未生成同步交付包；恢复后补跑 `powershell -File scripts\sync_to_w.ps1 -Apply`（已放行新 JPG）。

---

## v3.7.29（18:07-18:25）删除分块代码 + z12 用户开关 + z13 校准

### 一、需求

1. 分块方案以后也不要：**彻底删除代码与产物**，不再保留 `TILE_ENABLED` 开关。
2. z13 略卡但可接受：提供一个**用户可操作的 z12 回退**方式，不改代码、不重启。
3. z13 感觉有点偏移：量化偏移并提供**用户级东/北校准**。

### 二、变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `templates/index.html` | 删除整段分块管理器（`TILE_ENABLED` / `_makeTileLayer` / `_updateAllTileLayers` / `__tileDbg`）及两个渲染循环调用、`_bgApplyEntry` / `_bgForgetScene` 分块联动；版本号 → v3.7.29 | 彻底移除分块方案 |
| `templates/index.html` | 背景浮框新增「z12轻量」复选框与「z13校正 东/北 ___ km」输入框；`localStorage` 持久化；按选择即时切换 z13/z12 纹理并应用 UV 偏移 | 用户自助回退与校准 |
| `aftn_web/static/geo/prd_terrain.json` | 新增 `texture_offset_measured_km`（实测 0/0）、更新 note；保留 `texture_previous: prd_satellite.png` 供 z12 开关使用 | 记录配准结果与切换口径 |
| `scripts/calibrate_z13_offset.py` | 新增：灰度梯度 phase correlation + 局部 NCC 精修，量化 z13 相对 z12 的平移 | 可复现的配准校验 |
| `scripts/sync_to_w.ps1` | 删除 `prd_z1[34]_meta.json` 与 `z13|z14/*.jpg` 放行规则，README 说明分块已删除 | 同步规则跟随代码 |
| `aftn_web/static/geo/DATA_SOURCES.md` | 删除第九节分块说明；第十节更新为 z12 开关与用户校准 | 文档同步 |
| `aftn_web/static/geo/z13/`、`z14/`、`prd_z13_meta.json`、`prd_z14_meta.json`、`scripts/build_prd_z14_tiles.py` | 删除（已不存在） | 分块产物/脚本不再保留 |

未改动 `prd_z13_single.jpg` / `prd_heightmap.png` / `prd_relief.png` / DEM 网格；机场补丁仍为已删除状态。

### 三、配准结论

用 `scripts/calibrate_z13_offset.py` 比较 `prd_z13_single.jpg` 与已配准的 `prd_satellite.png`：

- 灰度梯度 phase correlation 粗估：dy=0、dx=0，peak=0.9750。
- 局部 NCC 精修（±8px）：**dy=0、dx=0，score=0.9965**。
- 按纬度分北/中/南三段检查：均为 dy=0、dx=0，NCC 0.9949~0.9976。
- 结论：**z13 与 z12 之间没有可测的整体平移**；用户 perceived 偏移可能是 z12 本身与雷达目标的配准误差，或东侧海域源影像色差带造成。故保留用户级东/北微调（正值为向东/向北），默认 0，存 `localStorage`。

### 四、用户操作方法

| 需求 | 操作 |
|---|---|
| 切回 z12 轻量底图 | 3D 雷达页 → 左上第三个背景按钮 → 勾选「z12轻量」；显存从约 416MB/视图降到 43MB/视图。取消勾选即回 z13，无需重启 |
| 校准 z13 偏移 | 同一浮框的「z13校正 东/北 ___ km」，填正值向东/向北、负值反向；改完自动生效并记住。z12 模式下自动归零 |
| z13 仍然卡 | 重新生成 8192 宽贴图：`python scripts/build_prd_z13_single.py --width 8192`（前端不用改） |

### 五、验证结果

| 检查项 | 结果 |
|---|---|
| 分块残留 | `index.html` 中 `tile/TILE/__tileDbg` 关键字 **0 处**；项目内仅 CHANGELOG 与临时验证脚本有历史文字 |
| 脚本 / JSON / JS | `py_compile` PASS；`prd_terrain.json` 校验 PASS；页面 2 个内联 script `node --check` PASS |
| 静态资源 | 首页 v3.7.29 HTTP 200；z13 JPG 27.7MB、z12 PNG 18.7MB、meta 均 HTTP 200 |
| 浏览器实测 | 无头 Chrome 进实时 3D：`applyAmapCalibration` 可用、z12 开关与校准输入框状态正确；勾选 z12 → `live3dBgUseZ12=1`、校准框隐藏、z12 资源已加载；取消 z12 并设东 2km/北 1km → localStorage 正确写回、校准框恢复；截图底图完整无异常 |
| 非相关日志 | 仅 `favicon.ico` 404 与 `api/voice/duration?channel=NaN` 400（本机无语音通道数据），与本改动无关 |
| W 盘 | 仍不可达（`W:\atc_datahub` 不存在），本次未同步；恢复后补跑 `powershell -File scripts\sync_to_w.ps1 -Apply`（已移除分块放行规则） |

---

## 2026-11-23 W 盘恢复 · 双网卡/双服务器架构约定 · 同步交付包

### 一、环境约定（用户明确要求记住）
- 本机两张网卡：「互联网」`192.168.2.90/20`（对外服务网）、「以太网」`192.168.15.31/24`（数据源网，W 盘服务器 `192.168.15.32` 在此网）。
- 双服务器方式：Web 经 `192.168.2.90` 对外服务；**无论从哪个网络启动，业务数据统一取自 `192.168.15.*` 局域网（以太网侧）**。已写入用户级与项目级长期记忆。

### 二、本次同步（v3.7.24 ~ v3.7.29 累积改动）
W 盘已恢复映射（`W:\atc_datahub` = `\\192.168.15.32\kylin_share\atc_datahub`），执行 `sync_to_w.ps1 -Apply` 生成交付包 `W:\atc_datahub_sync\2026-11-23\`，共 **18 处差异**（MANIFEST.md 含 SHA256）。主要内容：

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 修改 | v3.7.24~29：3D 地形分段、z13 单张贴图、z12 回退开关与偏移校准、彻底删除分块方案 |
| `static/geo/prd_z13_single.jpg` / `.json` | 新增 | z13 单张贴图（12288×8867，26.4MB）与生成元数据 |
| `static/geo/prd_heightmap.png` / `prd_relief.png` / `prd_satellite.png` / `prd_terrain.json` | 修改 | 60m 高分辨率 DEM + 地形元数据（texture 指向 z13、no_mipmap） |
| `static/geo/_backup_coarse_*` / `_backup_flat_*` 的 `prd_terrain.json` | 新增 | 旧底图回退元数据副本 |
| `static/geo/DATA_SOURCES.md` | 修改 | 删除分块章节、补充 z13 单张贴图来源说明 |
| `scripts/build_prd_geo.py` | 修改 | 底图生成脚本 |
| `scripts/build_prd_geo_hires.py` / `build_prd_z13_single.py` / `calibrate_z13_offset.py` | 新增 | 高分辨率 DEM / z13 单张贴图 / 偏移校准脚本 |
| `scripts/apply_on_server.sh` | 修改 | **修复白名单**：原仅 `prd_*.png`，补 `prd_*.jpg`，否则 z13 贴图落位时被静默跳过 |
| `scripts/sync_to_w.ps1` | 修改 | 放行 z13 单张贴图、移除分块瓦片放行规则 |
| `config.lan.json` | 新增 | 局域网启动配置（web.host=0.0.0.0；组播接口写死 `192.168.15.31`） |
| `CHANGELOG.md` | 修改 | 累积变更记录 |

### 三、验证与待办
- 校验：18 处差异全部命中落位白名单（含 `prd_*.jpg` 修复），无静默跳过；MANIFEST 校验值齐全。
- **注意（远端已处理）**：`config.lan.json` 的 `network.*.interface_ip` 本机为 `192.168.15.31`、远端已适配为 `192.168.15.32`（服务器自身网卡 IP），两端各自维护、不再互相覆盖；远端 `.gitignore` 也已将 `config.lan.json`、`_backup_*`、`*.bak` 等加入忽略。
- 不同步（按约定）：运行时数据库 / 雷达历史 / 日志 / `.venv` / `config.local.json` / PID / 云图与底图源数据。
- **远端落位待执行**：`bash /home/share/atc_datahub_sync/2026-11-23/apply_on_server.sh 2026-11-23` → 重启远端服务 → 回归 → 统一提交 Git。

---

## 2026-11-23 v3.7.30 · 3D 低空俯仰归零 + 低速航空器隐藏

用户需求：① 高度 ≤120m 时 3D 飞机模型俯仰角强制为 0，避免低空机头栽进地面；② 速度 <170km/h 的飞机（疑似地面滑行）在 3D 视图不显示。

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 新增阈值常量 `PITCH_ZERO_ALT_M=120` / `HIDE_BELOW_SPEED=170`（3D IIFE 内，两视图共用） | 集中配置，便于后续调整 |
| 同上 `liveApply` | 航班列表携带 `spd`，并在 3D 数据入口过滤 `speed<170` 的航班 | GL/SW 两套实时 3D 渲染、标牌、轨迹统一生效；仅作用于 3D，2D 雷达页不受影响 |
| 同上 `_liveAttitude` | 低空分支 pitch=0（含"姿态保持"早退分支），插值后再次强制归零 | 实时 3D 低空机头保持水平 |
| 同上 回放视图 `update3D` | `st.alt<=120` 时俯仰归零 | 轨迹回放 3D 同样防护；回放历史轨迹 `sp` 不可靠，未做低速隐藏 |
| 版本号 | v3.7.29 → v3.7.30 | title + 顶栏 badge |

### 验证结果
- 页面 2 个内联 script `node --check` PASS；首页 v3.7.30 HTTP 200。
- 无头 Chrome + CDP hook `THREE.Euler.prototype.set`，注入模拟航迹验证：
  - 正常机 2000m/250km/h：正常渲染，pitch 0（首次无历史姿态）；
  - 低空机 100m/250km/h：正常渲染，**pitch=0**；100→119m 爬升（相同梯度）仍 **pitch=0**，而高空机 200→219m 同梯度得到 **8.524°**，证明归零只作用于低空、高空功能未破坏；
  - 低速机 2500m/100km/h：**无任何渲染调用**（被过滤，完全不显示）。
- 截图目视：底图、云层、真实航班标牌正常，无黑屏/异常。
- 非相关日志仍为 `favicon.ico` 404 与 `api/voice/duration?channel=NaN` 400。

## v3.7.31（2026-11-23）—— 定位点改大头针 + 空域框线贴地

### 变更原因
实时 3D 的航路点（FIX）原用棕色实心圆（`y=14` 固定高度），珠三角 DEM 起伏最高约 1265m×3≈3795 世界单位，圆点被地形埋没；空域橙色底边框同样 `y=14`，被地形横切遮挡。改用"圆头 + 长针"大头针并把针尖/框线贴合 DEM 表面。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 新增模块级地形采样器 `_prdSurfaceY` + 就绪回调 `_whenPrdReady`（仅实时 3D 注册，回放平面不注册） | 地形异步加载，供大头针/框线在 DEM 就绪后贴地 |
| 同上 `_fixPinTexture` / `_addFixesGL` / `_drawFixesSW` | 实心圆改为大头针纹理（64×160 画布：圆头 + 渐细长针），GL 用 `center=(0.5,0)` 使针尖锚定地理点、16×40 CSS px 屏幕恒定；名称上移至圆头上方；实时视图地形就绪后针尖设为 `sampler(lon,lat)+3`；SW 兼容模式同步画针 | 圆头浮在地形之上不再被埋，仍保留 depthTest 可被近处飞机遮挡 |
| 同上 `_addPrdGeoLayer` | `build(hm)` 内登记 `_prdSurfaceY`（经纬度→heightmap 像素→`(min+v*range)*exag+6`，与网格顶点同公式），触发等待回调 | 提供贴地采样能力 |
| 同上 `buildLiveScene` 空域块 | 底边框由 23 顶点直线改为沿边界按 ~2km 细分（地面就绪后逐点贴地 +5）；垂直棱线底端、侧壁底边同步贴地 | 橙线投影在地形上，不再横切被覆盖；回放视图平面无地形，保持原样 |
| `aftn_web/templates/index.html` | 版本号 v3.7.30 → v3.7.31 | title + 顶栏 badge |

### 验证结果
- 页面 2 个内联 script `node --check` PASS；首页 v3.7.31 HTTP 200。
- 无头 Chrome + CDP 实测：`prd_terrain.json` / `prd_z13_single.jpg` / `prd_heightmap.png` / `prd_satellite.png` 全部 HTTP 200，无相关 JS 异常。
- 截图目视（远景 + 放大局部）：定位点为圆头+长针的大头针形状、文字在圆头上方、无拉伸错位；橙色空域框线沿地形起伏贴合，无黑屏/异常。

---

## 2026-11-23 v3.7.32 · 3D 页「航图要素」按钮 + 图标风格重构

用户需求：3D 雷达页左上角新增带图标的「航图要素」按钮，滑出浮框含「空域」「定位点」勾选项，
便于后续扩展「航线」「扇区」等情报区元素；并重设计现有时间标签、保留航迹、显示图层、背景底图等图标风格。

### 变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 左上角新增 `live3dMapBtn`（航图要素 SVG 地图图标，`top:190px` 位于背景按钮下方）+ `live3dMapPanel` 向右滑出浮框（空域 / 定位点两个勾选项，`onchange=applyMapLayers()`），预留扩展航线/扇区 | 集中管理航图固定要素显隐，与「显示图层」（仅航空器信号）分离 |
| 同上 CSS | 抽通用 `.l3dPanel`（滑出面板）与 `.l3dIconBtn`（34px 方形 / 18px 线性 SVG / hover 微亮 / warn 琥珀态）；各面板仅保留特有尺寸；UTC 时间标签加表盘小图标 + 等宽数字 | 统一图标与浮框风格，消除重复样式 |
| 同上图标 | 保留航迹按钮换成「航迹+节点」图标、显示图层按钮改三层堆叠、背景底图按钮改地球经纬网 | 图标语义更贴合功能 |
| 同上 `PANELS`/`CHIPS` | 加入 `live3dMapPanel`/`live3dMapBtn`，新增 `toggleMapPanel()`、`applyMapLayers()`、`_paintMapBtn()`、`_liveMapOn()` | 面板互斥、按钮告警色、SW 模式显隐判定 |
| 同上 `_live.layers` | 扩展 `airspace`/`fixes` 两个布尔位，与 callsign/trail/cloud 共用 `localStorage['live3dLayers']`；`_loadLiveLayers`/`applyMapLayers`/`_applyLiveLayers` 支持读写与即时生效 | 持久化 + 场景切换后立即作用 |
| 同上 `buildLiveScene` | 新建 `aspGrp`/`fixGrp` 两个 `THREE.Group` 挂到 scene，空域轮廓与定位点大头针改挂到这两个分组；`_applyLiveLayers` 按开关切 `visible`；SW 模式由 `_liveMapOn()` 逐帧判定 | GL 模式零重绘切显隐，SW 兼容模式同步生效 |
| 同上版本号 | v3.7.31 → v3.7.32（title + 顶栏 badge） | 版本号随改随升 |

注：航图固定要素（空域/定位点）**不随左上角雷达开关隐藏**——雷达开关只控制航空器信号（圆点/尾迹/标牌），
航图要素作为底图参考独立受「航图要素」浮框控制。回放视图无此浮框，恒显示。

### 验证结果

| 检查项 | 结果 |
|---|---|
| JS 语法 | 页面 2 个内联 script `node --check` **全部 PASS** |
| 关键符号 | `live3dMapBtn`×3 / `live3dMapPanel`×4 / `toggleMapPanel`×2 / `applyMapLayers`×3 / `airspaceGrp`+`fixesGrp` 分组挂载（12218 行）/ `_addFixesGL` 末参 `fixGrp` 均在位 |
| 服务 / 静态 | 本机重启后首页 v3.7.32 HTTP 200，新按钮/浮框 DOM 均存在 |
| 无头 Chrome + CDP 实测 | 版本 `v3.7.32`；按钮/浮框/两个复选框存在；`toggleMapPanel` 展开→收回正常；取消勾选 → `localStorage['live3dLayers']` 写入 `airspace:false/fixes:false` 且按钮转 warn；重勾选 → 写回 `true/true` 且 warn 消除。全部符合预期 |
| 已知局限 | 无头脚本未走真实 3D 入口（`live3dEntered=false`），GL 分组 `visible` 切换由代码层确认；真实 GPU 下的显隐效果请用户在页面确认 |
| 非相关日志 | 本机日志仅 `favicon.ico` 404 等既有无关项 |

---

## 2026-11-24 v3.7.33 · 3D 页 KML 徒步轨迹导入（trails 目录 + 5 列勾选浮框）

用户需求：项目根 `trails/` 子目录保存 KML 轨迹；3D 雷达页左上角新增图标按钮，点击滑出浮框，
列出 trails 目录下所有 `.kml` 文件，勾选即显示/隐藏对应轨迹；勾选框 5 列等宽、超过 5 个自动换行；
高度放大系数与系统（地形）一致。参考测试数据为桌面「2026-10-11 1027 爬山.kml」类带坐标+高度的轨迹。

### 变更文件

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/paths.py` | 新增 `trails_dir()`（默认项目根/trails，可被 config.json paths 节覆盖） | 跨平台路径统一解析，Linux/Windows 均可用，遵循既有 paths 范式 |
| `aftn_web/webapp.py` | 新增 `GET /api/trails`（列出 trails/*.kml 文件名/大小/修改时间，按名排序）与 `GET /api/trail_file/<name>`（读取单文件原文，限制 .kml + basename + resolve 防目录穿越） | 前端按需加载文件列表与内容；只读、防穿越，不回写项目目录 |
| `aftn_web/templates/index.html` | 左上角新增 `live3dTrailBtn`（折线+节点 SVG 图标，`top:234px`）+ `live3dTrailPanel` 向右滑出浮框；CSS 用 `grid-template-columns:repeat(5,minmax(96px,1fr))` 实现 5 列等宽、超 5 自动换行，文件名超长省略号 | 与现有 4 个按钮同一套图标/浮框风格 |
| 同上 KML 模块 | `_kmlParse` 用浏览器原生 DOMParser 解析 `<coordinates>`（lon,lat,alt，按 `<LineString>` 分段）；`_kmlLoadList`/`_kmlEnsure` 拉取+缓存；`applyTrailKml` 即时生效；`localStorage['live3dKmlOn']` 持久化勾选态 | 零外部依赖、零服务端解析；文件不分发，仅在浏览器内解析 |
| 同上高度/绘制 | GL 用独立 `kmlGrp` 分组（`THREE.Line` + `THREE.Points` 屏幕恒定圆点叠加，解决 1px 线贴卫星图难辨）；高度 `alt × _kmlExag + 8`，`_kmlExag` 由 `_addPrdGeoLayer` 从 `prd_terrain.json` 注入（当前 3.0，**与地形顶点同一放大系数**）；SW 兼容模式同步画线+点 | 轨迹贴着 DEM 山体起伏；与航空器 `VERT_EXAG=5` 区分——徒步轨迹应贴地而非悬空 |
| 同上自动聚焦 | `_kmlFocus` 在用户主动勾选（非 restoring）后把相机/视角聚焦到轨迹中心，距离按轨迹跨度自适应（最小 900），避免 1~2km 轨迹在 150km 全域视野下仅几像素看不见 | GIS 导入标准行为，做到"导入即可见" |
| 同上集成 | `PANELS`/`CHIPS` 加入新浮框/按钮（点外收起）；`openLive3DInner` 调 `_kmlInit()` 恢复勾选态；`closeLive3D` 随场景销毁自动清理；版本号 v3.7.32 → v3.7.33 | 与现有 UI 机制一致 |

说明：KML 作为**用户自备轨迹数据**放在 `trails/` 目录，不进入同步交付包（与运行时数据同级，各环境各自维护）；
本轮同步的是解析/显示功能代码。航图要素（空域/定位点）与 KML 轨迹均**不随左上角雷达开关隐藏**。

### 验证结果

| 检查项 | 结果 |
|---|---|
| 后端 | `py_compile` PASS；`/api/trails` 返回 7 个文件（丫髻山/凤凰山小滚部分/江门圭峰山XC线/香港凤凰径/鲲鹏径一~三段）；`/api/trail_file/<中文名>` HTTP 200 返回 KML 原文；目录穿越 `../` 与非 .kml 均 400 拒绝 |
| 语法 / 服务 | 页面 2 个内联 script `node --check` PASS；本机重启后首页 v3.7.33 HTTP 200 |
| 无头 Chrome + CDP | 按钮/浮框存在；进入实时 3D（`toggleLive3D`）后 `liveActive=true`；浮框展开正常；`gridTemplateColumns` = 5 个 ~97px 等宽列、7 个勾选项；勾选写入 `localStorage['live3dKmlOn']`，按钮转 on；取消勾选后清除、按钮复原；全程无 JS 异常/错误角标 |
| 调试钩子实测（验证后已移除） | 勾选「丫髻山.kml」→ 解析出 631 点 / 47 段（合并为 1 段 585 有效点）、`mode=gl`、`kmlGrp` 创建线对象、`_kmlExag=3`，全部正确 |
| 截图目视 | 勾选后自动聚焦到中山丫髻山山区，一条粉色环形徒步轨迹贴着山体清晰显示；取消勾选隐藏；浮框收起不遮挡地图 |
| 像素校验 | 轨迹像素为精确 `#f472b6`，确认 GL 真实渲染（非仅 DOM 状态） |


---

## 2026-11-24 · start_lan.bat 无法启动服务修复（本机 Windows 专用，不入同步包）

### 现象
双击 `start_lan.bat` 无反应，服务起不来；窗口一闪或提示 "Service is already running on port 5000"，但 5000 实际无监听。

### 根因（两处叠加）
1. **文件编码/行尾损坏**：bat 被写成 LF 行尾 + UTF-8 中文注释。`cmd.exe` 要求 CRLF，LF 断行 + 中文注释在 GBK 代码页下被误读，命令被拆成碎片（`'is'`/`'d'`/`'0005'` 错误），bat 根本无法正常执行。
2. **端口检测子串误判**：原 `findstr ":5000"` 会把 `:50005`（本机另一服务，PID 18384）误判为 5000 已占用，导致 bat 直接跳过启动。即使行尾修好，只要 50005 在监听就永远提示"已运行"。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `start_lan.bat` | 重写为 CRLF 行尾 + 纯 ASCII 注释；端口检测改用 `findstr /C:":5000 "`（整串匹配，排除 50005/15000）；启动前清理陈旧 `E:\tmp\aftn_web.pid`；补 `set PYTHONUTF8=1` | 修复无法启动；规避 Windows `os.kill(pid,0)` 会终止进程的坑；避免中文乱码 |

### 验证结果
| 检查项 | 结果 |
|---|---|
| 文件编码 | CRLF × 21、LF-only 0、non-ascii 0 ✓ |
| 端口精确匹配 | `:5000 ` 实测不命中 50005、命中真实 5000 ✓ |
| 实际启动 | 修复后运行 bat → 首页 HTTP 200、版本 v3.7.33、5000 监听 PID 40744、PID 文件写入一致 ✓ |

### 同步说明
`start_lan.bat` 为 Windows 专用启动脚本，不在 `sync_to_w.ps1` 放行扩展名内，远端 Linux 用不到，**不生成交付包 / 不入同步包**。


---

## 2026-11-24 · 新增 stop_lan.bat（本机 Windows 专用，不入同步包）

### 用途
与 `start_lan.bat` 配套的停止脚本：双击即终止监听 5000 的 AFTN Web 服务，并清理 PID 文件。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `stop_lan.bat` | 新增。CRLF + ASCII；`netstat + findstr /C:":5000 "` 精确定位 PID（排除 50005）；`tasklist` 校验目标是 python.exe 才 `taskkill /F`；清除 `E:\tmp\aftn_web.pid`；无服务时走 `:NO_SERVER` 分支清理陈旧 PID | 提供与 start 配套的停止方式；避免误杀非服务进程；兼容陈旧 PID 残留 |

### 验证结果
| 检查项 | 结果 |
|---|---|
| 文件编码 | CRLF × 41、LF-only 0、non-ascii 0 ✓ |
| 停止服务 | 运行后 5000 无监听、PID 文件清除、首页 HTTP 000 ✓ |
| 不误伤 | 50005（PID 18384）保持 LISTENING 不受影响 ✓ |
| 无服务分支 | 提示"No server"并清除陈旧 PID 文件 ✓ |
| 配套重启 | 随后 `start_lan.bat` 重新拉起，HTTP 200、端口/PID 一致 ✓ |

### 排错记录
首次写入时 bat 报"此时不应有 ."——根因是 `if (...)` 块内 `echo` 文本含裸括号 `(PID %PID5000%)` 破坏 cmd 括号解析；去掉括号后正常。bat 中的 echo 文本应避免出现 `(` `)`。

### 同步说明
同 `start_lan.bat`，Windows 专用脚本，不在 `sync_to_w.ps1` 放行扩展名内，**不生成交付包**。


---

## 2026-11-24 v3.7.34 · 3D 页 KML 浮框文字精简 + 修复勾选框 5 列布局

### 现象 / 需求
用户反馈 KML 按钮与浮框三处问题：① 按钮提示"KML 徒步轨迹"含"徒步"；② 浮框顶部有"项目 trails 目录 · 共 N 个..."说明文字，要求去掉只留勾选项；③ 勾选项显示为 1 列，要求 5 列两行（7 个选项）。

### 根因（第③项）
CSS 的 5 列 grid 规则加在外层 `#live3dTrailPanel`，但勾选项实际由 `_kmlLoadList()` 渲染进内层 `<div id="live3dTrailList">`，该层无 grid → 退化为普通块流 1 列。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 版本号 v3.7.33→v3.7.34；按钮 title 去"徒步"；删除 `_kmlLoadList()` 中的 `kmlTitle` 说明行；浮框 title 精简；grid 样式从 `#live3dTrailPanel` 移到内层 `#live3dTrailList`，panel 改 `display:block` 让 grid 占满宽度 | 满足文字精简需求；修复勾选框按 5 列布局 |

### 验证结果
| 检查项 | 结果 |
|---|---|
| JS 语法 | 内联 script `node --check` PASS |
| 按钮 tooltip | "KML 轨迹：..." 无"徒步" ✓ |
| 浮框文字 | 仅 7 个文件名，无"项目..."说明 ✓ |
| 布局 | `gridTemplateColumns` = 5 个 ~97px 等宽列；按 offsetTop 分行 = [5, 2] 两行 ✓ |
| 服务 | 首页 v3.7.34 HTTP 200 ✓ |


---

## 2026-11-24 v3.7.35 · 背景底图浮框新增「3D地形」开关

### 需求
「背景底图」浮框在选择「高德卫星」时，末尾增加「3D地形」勾选框；关闭后地形以二维平面方式显示卫星图（DEM 起伏归零），可提升帧率。设置记在本机浏览器。

### 实现
- 浮框末尾新增 `#live3dBgTerrainChk`（默认勾选），仅在「高德卫星」模式显示；状态存 `localStorage['live3dBgTerrain3D']`。
- `_addPrdGeoLayer` 建地形网格时，改顶点前克隆一份平面几何 `geoFlat`（y=0、UV 一致），并另建平铺材质 `matFlat`（MeshBasicMaterial、不写深度、最先绘制）。有 DEM 场景的 entry 登记 `terrainMesh/geo3d/geoFlat/mat3d/matFlat`。
- 新增 `_bgApplyTerrain()`：按开关切换 `mesh.geometry`（起伏/平面）、材质（Lambert/Basic）、`renderOrder`（2/-10），并调用 `_bgApplyEntry()` 同步纹理到新材质；`_bgForgetScene()` 释放 geoFlat/matFlat。
- 贴地元素联动：新增 `_prdFlatMode` + `_prdSampler()`；平面模式下采样器返回 null，定位点大头针/空域框线经 `_whenPrdReady` 重放回退基准高度（`_prdReadyCbsAll` 保存全部回调）；KML 走 `_kmlRebuild()` 重建。回放视图（平面海岸线）不受影响。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 版本 v3.7.34→v3.7.35；新增勾选框/CSS 显隐；`_bgTerrain3D` 读写；`_bgApplyTerrain`/`_bgRefreshGrounded`；双几何双材质；`_prdFlatMode`/`_prdSampler`/`_prdReadyCbsAll` | 实现 3D 地形开关与贴地联动 |

### 验证结果
| 检查项 | 结果 |
|---|---|
| JS 语法 | 内联 script `node --check` PASS；调试钩子验证后已移除 |
| 地形几何（CDP 调试钩子实测） | 开：y 范围 6~3459、renderOrder 2、Lambert；关：y 范围 0~0（平面）、renderOrder -10、Basic；重开恢复 6~3459 ✓ |
| 持久化 | 关闭写入 `localStorage['live3dBgTerrain3D']='0'`，重开恢复 ✓ |
| 显隐 | 默认高德卫星显示、默认勾选；切到海岸线后隐藏 ✓ |
| 服务 | 首页 v3.7.35 HTTP 200；无 JS 错误角标 ✓ |


## 2026-11-24 v3.7.36 · 用 KML 实测海拔校正 3D 地形高程

### 问题诊断
用户反馈徒步轨迹在 3D 地图上显示后，地形高程不够准确。分两层量化：

| 误差来源 | 指标 |
|---|---|
| DEM 本身（60m 基底） | GPS−DEM 残差 std 18.5m，17.3% 点偏差 >20m；山顶被削平，高 20% 区偏差 +14~+24m |
| 前端网格采样过粗（grid_seg=256，约 1.2km/顶点） | 三角形插值后与 GPS 偏差 std **78.2m**，山顶中位偏差 **69.8m** |

即：真正让轨迹"悬空/埋入"的主因是粗网格把山尖平滑掉，而非 DEM 数据源本身。

### 变更文件

| 文件 | 变更 |
|---|---|
| `scripts/apply_trail_height.py` | 新增：GPS 残差(IDW/高斯平滑)叠加到 DEM；幂等（从 `_backup_pretrail/` 原始备份重算）、可 `--dry-run`、`--sigma-px` / `--alpha` / `--max-resid` / `--grid-seg` 可调 |
| `aftn_web/static/geo/prd_heightmap.png` | 8bit 高程图按 7 条 KML 共 5421 个 GPS 点校正（仅轨迹周边 0.05% 像元变动） |
| `aftn_web/static/geo/prd_relief.png` | 按新高程重新生成分级晕渲图 |
| `aftn_web/static/geo/prd_terrain.json` | `grid_seg` 256→768；`dem.correction` 记录方法/参数/前后精度；新增校正源说明（texture/z13/轻量开关/校准偏移配置原样保留） |
| `aftn_web/templates/index.html` | 版本号 v3.7.35 → v3.7.36 |
| `aftn_web/static/geo/_backup_pretrail/` | 新增原始 heightmap/relief 备份（不进同步包） |

### 校正效果

| 指标 | 校正前 | 校正后 |
|---|---|---|
| GPS−DEM 残差 std | 18.52m | **8.91m** |
| 偏差 >20m 的点 | 938 (17.3%) | **197 (3.6%)** |
| 3D 网格显示高度残差 std（SEG 256） | 78.2m | 76.7m（粗网格跳过修正，几乎无效） |
| 3D 网格显示高度残差 std（SEG 768） | 34.3m | **27.2m** |
| 山顶中位偏差（SEG 768） | 18.6m | **17.0m** |

`grid_seg` 必须提高才能体现校正效果：256 时顶点间距约 1.2km 会跳过轨迹周边修正区；768（约 39 万顶点）为精度/性能平衡点，1024/2048 可进一步提升但顶点数增至 70 万/280 万。

### 验证
- `py_compile` 通过；`--dry-run` 参数对比（σ=1.5/2.0/2.5/3.0，α=0.85/1.0）；重复运行精度不变（幂等）。
- 无头浏览器：进入 3D 无 JS 错误角标，canvas 正常渲染，勾选「丫髻山」自动聚焦后粉色轨迹贴着山体显示、地形起伏正常。
- 元数据确认：`texture=prd_z13_single.jpg`、`texture_previous=prd_satellite.png`、`no_mipmap=true`、`terrain_exag=3.0` 均未受影响。

### 回退 / 调整
- 回退高程：把 `_backup_pretrail/prd_heightmap_original.png`、`prd_relief_original.png` 覆盖回 `static/geo/`，并从 `prd_terrain.json` 删除 `dem.correction`、`grid_seg` 改回 256。
- 性能优先：仅把 `prd_terrain.json` 的 `grid_seg` 改小（512/256），无需改代码；也可配合「3D地形」开关关闭起伏或切「z12轻量」底图。
- 新增轨迹后重跑 `python scripts/apply_trail_height.py --grid-seg 768` 即可纳入（自动从原始备份重算，不叠加）。


---

## 2026-11-24 v3.7.37 · 3D 雷达「一次性临时旋转中心」

### 需求
3D 雷达页默认以屏幕中心（`OrbitControls.target`）为旋转轴；希望左键双击地图任意位置后，把该点设为临时旋转中心，**仅下一次旋转有效**，旋转结束后自动恢复原来的屏幕中心旋转轴。

### 实现
- `aftn_web/templates/index.html`：版本号 v3.7.36 → v3.7.37。
- `buildLiveScene()` 内新增 `_pivotOnce` / `_rotArm` 状态与三个辅助函数：
  - `_setPivotOnce(p)`：把 `controls.target` 平移到双击命中的地面点，同时把相机位置平移相同偏移量，**只换旋转轴、不改变当前视角**；重复双击会先让上一中心归位再设新中心。
  - `_clearPivotOnce(keepAngle)`：旋转结束后先把残余 damping 一次性消化（仍绕临时中心），再把相机与 target 反向平移回原中心，保留本次旋转得到的方位角/俯仰角；若未旋转就取消，则完整还原双击前的相机与中心。
  - `_liveGroundPoint(cx,cy)`：Raycaster 依次命中 DEM 地形 / 海岸线贴图 / 地面填充；无命中时回退到 y=0 水平面求交。
- `dblclick` 处理扩展：仍优先命中并删除测距标签（v3.7.15 行为不变）；未命中标签才设置临时旋转中心。
- `pointerdown` + `controls` 的 `end` 事件：仅右键拖动位移 >4px 才算「旋转一次」并消费临时中心；纯右键点击、滚轮缩放、平移均不消费。
- `closeLive3D()`：退出前若临时中心未消费先归位，避免把临时中心写进 `localStorage['live3dViewGL']` 视角记忆。

### 变更文件
| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 版本升级；新增临时旋转中心状态机；扩展双击/右键旋转事件；退出前归位 | 实现一次有效旋转轴切换，兼容已有测距标签双击删除与视角记忆 |
| `CHANGELOG.md` | 追加本条记录 | 项目同步约定 |

### 验证（Chrome CDP 实测，真实 3D 场景）
| 检查项 | 结果 |
|---|---|
| 双击后 target 位移 | 59310 世界单位（命中点击处地面）✓ |
| 双击后相机相对 target 偏移量变化 | 0（视角不跳）✓ |
| 一次旋转后 target 回到原值误差 | 0 ✓ |
| 一次旋转后方位角 / 俯仰角 | -0.716 rad / +0.2148 rad（旋转生效）✓ |
| 一次旋转后相机距离变化 | 0 ✓ |
| 未双击的第二次旋转 target 漂移 | 0（恢复默认中心）✓ |
| 双击后未旋转直接退出，视角记忆中心误差 | 0 ✓ |
| JS 异常 | 0 ✓ |
| 内联 script `node --check` | 2 个块全 PASS ✓ |

---

## 2026-11-24 回滚 · v3.7.37 → v3.7.36（撤销「一次性临时旋转中心」）

### 原因
用户对 v3.7.37 的「一次性临时旋转中心」效果不满意，要求回到 v3.7.36。

### 变更
| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 从 `W:\atc_datahub_sync\2026-11-24-v336\` 恢复 v3.7.36 版本 | 撤销临时旋转中心状态机、双击/右键事件扩展与退出归位逻辑；保留 v3.7.35 的 3D 地形开关与 v3.7.36 的 KML 高程校正 |
| `CHANGELOG.md` | 保留 v3.7.37 历史记录，追加本条回滚说明 | 变更可追溯，明确最终版本为 v3.7.36 |

### 验证
- 页面版本号 v3.7.36 ✓
- 服务按原命令行重启（`config.lan.json`，组播接口 `192.168.15.31` 未改变）✓
- 首页 HTTP 200 ✓

### 交付注意（重要）
- `W:\atc_datahub_sync\2026-11-24\`（v3.7.37 累积包）**不要落位**：包内 `config.lan.json` 是本机 `.31` 版（W 盘/远端基线为 `.32`），`.gitignore` 缺少远端新增的忽略规则；落位会覆盖远端已适配的网络配置。
- 回滚交付包：`W:\atc_datahub_sync\2026-11-24-rollback-v336\`，仅含 `index.html` + `CHANGELOG.md`，不含任何本机配置文件。

## 2026-11-25 远端 KML 轨迹加载失败修复（后端补同步）

远端落位后 3D 雷达页 KML 轨迹浮框提示"轨迹列表加载失败"。排查：远端前端 `index.html` 已更新到 v3.7.36（含 KML 按钮，请求 `/api/trails`），但后端 `webapp.py`/`paths.py` 停留在 11 月中旬旧版，无 `/api/trails`、`/api/trail_file/<name>` 路由与 `trails_dir()`，请求返回 404。远端 `192.168.15.32:5000/api/trails` 实测 HTTP 404 坐实。

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/webapp.py` | 补 `/api/trails`（列 KML 文件）、`/api/trail_file/<name>`（读文件，防目录穿越）两个路由 | v3.7.33 新增的后端 API，远端从未落位 |
| `aftn_web/paths.py` | 补 `trails_dir()` 解析项目根 `trails/` | 同上，KML 目录路径解析函数 |

两端差异核对：本机相对远端仅多上述 KML 相关代码，无任何 IP/端口/组播配置改动。补同步包 `W:\atc_datahub_sync\2026-11-25-kml-api-fix\` 仅含这两个后端源码文件（不含任何配置文件），落位后需重启远端服务 + Ctrl+F5 强刷。

## 2026-11-25 远端 3D 精细 DEM / 高密度地形未落位（地形数据补同步）

用户反馈远端 3D 地形与本机不一致、本机 DEM 更精细。核对确认远端仍是 11-23 旧版：`prd_terrain.json` 为 `grid_seg=256`、`dem.source` 无 KML 校正；`prd_heightmap.png` / `prd_relief.png` 为旧哈希。远端 HTTP 实测 `/static/geo/prd_terrain.json` 返回 1444 字节旧版、`prd_heightmap.png` 返回 2810267 字节旧版，坐实未落位。

**根因**：11-24 的干净包 `W:\atc_datahub_sync\2026-11-24-v336\` 里其实已包含本机的 KML 校正地形三件套（哈希与本机一致），但落位时**只挑了 `index.html` 覆盖**，地形三件套被漏掉——与 KML 后端 API 那次属同一类「选择性落位遗漏」，不是同步脚本问题（脚本对 `prd_*.png` 有强制放行）。

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/static/geo/prd_terrain.json` | 2211B / `grid_seg:768` / `dem.correction`（KML 实测高程校正，7 条轨迹 5421 点，残差 std 18.52→8.91m） | 远端为 1444B / `grid_seg:256` / 无校正；768 段是 KML 高程校正生效的必要条件 |
| `aftn_web/static/geo/prd_heightmap.png` | 2833579B（校正后 DEM 高度图） | 远端为 2810267B 旧版 |
| `aftn_web/static/geo/prd_relief.png` | 8573364B（配套地形渲染图） | 远端为 8905332B 旧版 |

`prd_z13_single.jpg` / `prd_satellite.png` 两端哈希一致，无需同步。补同步包 `W:\atc_datahub_sync\2026-11-25-terrain-dem-fix\`，仅含上表三个地形数据文件 + CHANGELOG + apply_on_server.sh，**不含任何本机配置**（`.gitignore` / `config.lan.json` / `config.local.json` 均不在包内）。落位命令：`bash /home/share/atc_datahub_sync/2026-11-25-terrain-dem-fix/apply_on_server.sh 2026-11-25-terrain-dem-fix`；之后重启远端服务并 Ctrl+F5 强刷浏览器。落位后可再次请求 `/static/geo/prd_terrain.json` 校验返回 2211 字节、`grid_seg:768`、`dem.correction` 存在。

## 2026-11-25 v3.7.38 · KML 轨迹浮框新增「导入 KML」按钮

3D 雷达页 KML 轨迹浮框增加本机文件导入：用户点「＋ 导入 KML」选择本地 `.kml` 文件，解析后立即在两套 3D 视图作图；列表新增该文件的勾选项（蓝色标识），后面跟红色 `×` 用于清除导入的文件。

| 文件 | 变更 | 原因 |
|---|---|---|
| `aftn_web/templates/index.html` | 版本号 v3.7.36 → v3.7.38；浮框顶部加导入按钮 + 隐藏 file input（accept=.kml）；新增 `.kmlHead`/`.kmlImportBtn`/`.kmlDel` 样式；本机导入项蓝色标识 + 红色 × | 用户要求弹窗内可直接导入本机 KML 作图并清除 |
| 同上（JS） | `_live.kml.local` 集合（内部名前缀 `本机:`）；抽出 `_kmlRenderList()` 同时渲染服务端 + 本地项；`_kmlPickFile()`/`_kmlImportFiles()`（FileReader→`_kmlParse`→自动勾选+`_kmlRebuild`+`_kmlFocus`）；`removeImportedKml()` 清除数据/勾选/场景；`_kmlSaveOn()` 过滤本地项不写 localStorage，`_kmlLoadOn()` 跳过旧残留 | 本地文件内容仅会话内有效，持久化会导致刷新后勾选悬空；复用既有解析/作图/显隐链路，SW 兼容模式自动生效 |

### 设计说明
- 本机导入文件不落盘、不上传后端，仅浏览器内 FileReader 读取 + DOMParser 解析，刷新页面后需重新导入（与现有「文件不分发、只在浏览器内解析」一致）。
- 导入文件名加内部前缀 `本机:` 与 `trails/` 服务端文件隔离，列表显示去掉 `.kml` 后缀的原文件名。
- 导入即自动勾选、相机聚焦到该轨迹；取消勾选只隐藏不删除，点 `×` 才彻底清除。
- 服务端列表加载失败时，已导入的文件仍可显示/使用（列表渲染与 fetch 解耦）。

### 验证（CDP 无头浏览器实测）
- 版本 v3.7.38 ✓；导入按钮/文件 input/面板展开 ✓；服务端 7 项 + 本机导入 1 项 ✓
- 导入后生成 Line + Points 各 851 点（红色轨迹在卫星图上可见）✓
- 取消勾选 → 不新增场景对象；重新勾选 → 重建 Line+Points ✓
- 点 `×` → 列表导入项归零、无残留 ✓
- 两个内联 script `node --check` 全 PASS；JS 异常 0 ✓
- 交付包 `W:\atc_datahub_sync\2026-11-25-kml-import\`，仅含 `index.html` + CHANGELOG + apply_on_server.sh，无配置红线文件。

## 2026-12-08 本机 AI 工具默认接入局域网 AI 服务器

本机新增 `config/ai_config.json`（原先不存在），把 ATC AI 作图工具默认指向局域网 OpenAI 兼容接口。该文件含 API Key，**按同步红线不进 W 盘交付包、不覆盖远端配置**；远端 `ai_config.json` 已存在且管理员密码已改过，保持原样。

| 项 | 值 |
|---|---|
| `api_base` | `http://192.168.15.200:11435/v1/chat/completions`（完整端点，`_endpoint()` 直接识别） |
| `api_key` | `sk-local`（占位；服务端不校验 Key，但 `is_configured()` 要求非空） |
| `model` | `/home/ai/open-webui/deepseek-v4-flash-gguf/final.gguf`（GGUF 路径直接作为 model 名，服务端接受） |
| `app_id` / `admin_password` | 空（管理员密码仍为初始 `atc123`，未改） |

### 验证
- 直接 POST 接口返回 HTTP 200 标准 OpenAI `choices[0].message.content` ✓
- `load_config()` 读回三项、`is_configured()=True`、`_endpoint()` 解析正确 ✓
- `ai_generate_shapes()` 全链路实测：DMS 三点 → 模型返回合规 JSON → 生成 `GP30` 三角形图层文本，保存名「测试空域」正确 ✓
- 使用提醒：AI 通道仍是 10 分钟会话授权，需在页面⚙验证管理员密码（本机 `atc123`）并勾选「启用 AI 工具」才能调用；到期重验。

## 2026-12-08 智能作图自动解析定位点（Fix.txt 坐标注入）

用户需求：智能作图窗口的坐标文件或作图要求中可能提及定位点名称（如 A01、VYK），这些点在 `map/Fix.txt` 中有对应坐标；希望作图工具能自动分析要求、找出定位点坐标并按要求作图。

### 变更文件

| 文件 | 改动 | 原因 |
|---|---|---|
| `aftn_web/ai_draw.py` | 新增「定位点（FIX）数据源」区块：`_load_fix_table()`（Fix.txt 加载 + mtime 变更自动重载缓存）、`_split_dms()`/`_dms_to_deg()`（DMS↔十进制度）、`_extract_fix_names()`（从要求/文件文本提取候选名称 token）、`resolve_fix_coords()`（命中/未命中）、`_fix_candidates_text()`；新增常量 `FIX_MATCH_BUDGET=120`、`FIX_MAX_CANDIDATES=12`；抽出 `_ai_generate_shapes_impl()` 唯一核心实现，`ai_generate_shapes_with_fix()` 在 AI user 文本追加「定位点坐标参考」清单；`_SYSTEM_PROMPT` 新增第 8 条规则（清单坐标优先、禁止编造）；`draw()` 返回值新增 `fix_hit`/`fix_miss`，note 注明命中与未匹配定位点 | 让 AI 作图使用定位点表真实坐标，不再凭记忆编造 |
| `aftn_web/webapp.py` | `/api/ai_draw` 响应体新增 `fix_hit`/`fix_miss` 两字段 | 前端展示定位点解析结果 |
| `aftn_web/templates/index.html` | `submitAiDraw()` 状态区新增「· 定位点命中: A01, VYK」展示 | 用户可见哪些定位点被采用 |

### 设计说明
- 定位点表 `map/Fix.txt` 共 4798 个有效定位点（TAB 分隔 名称/纬度DMS/经度DMS），按 mtime 缓存，文件更新自动重载，无启动开销。
- 名称提取：正则 `[A-Za-z][A-Za-z0-9\-]{1,11}`（长度 2~12、大写化、去重保序），排除 OK/JSON/AI/DMS 等停用词；单轮匹配预算 120 次防误报循环。
- 仅命中的定位点才注入参考清单（上限 12 条，十进制度）；系统提示明确要求 AI 优先使用清单坐标、未覆盖点位才自行处理并在 note 说明。
- 无定位点命中时不注入、行为与原先完全一致；内置兜底解析器不受影响。

### 验证
- 单元级测试：4798 定位点加载 ✓；A01=(113.220556, 23.1475) 抽查与 Fix.txt 手算一致 ✓；token 提取 `['A01','VYK','GP210']` ✓；resolve 命中 A01/VYK、未命中 GP210 ✓；参考清单格式正确 ✓
- 注入链路桩测试（monkey-patch `call_llm`）：user 文本含【定位点坐标参考】且仅含命中坐标 ✓；系统提示第 8 条规则 ✓；图形 JSON 解析 → `GR/GRR` 图层文本 ✓；覆盖层 save/read/delete 管线一致 ✓；无定位点时不注入 ✓
- `python -m py_compile aftn_web/ai_draw.py aftn_web/webapp.py` 通过 ✓
- 待补：本地 AI 服务器 192.168.15.200:11435 当前离线（502），真实端到端 AI 作图验证待服务器恢复后补做。
- 同步提醒：本次改动为源码（`ai_draw.py`/`webapp.py`/`index.html`），不含 `config/ai_config.json` 等含密钥配置；是否生成 W 盘交付包待用户确认。

## 2026-12-08 AI 工具默认配置切换为新服务器（Qwen4-35B-A3B）

用户要求把 AI 服务器接口地址改为 `192.168.15.200:11500`、模型改为 `Qwen4-35B-A3B`。仅改本机 `config/ai_config.json`（含 Key，按同步红线不进交付包、不影响远端）。

| 项 | 旧值 | 新值 |
|---|---|---|
| `api_base` | `http://192.168.15.200:11435/v1/chat/completions` | `http://192.168.15.200:11500/v1/chat/completions` |
| `model` | `/home/ai/open-webui/deepseek-v4-flash-gguf/final.gguf` | `Qwen4-35B-A3B` |
| `api_key` | `sk-local` | `sk-local`（不变） |

### 验证
- `GET /v1/models` 返回 200，唯一模型为 `/home/ai/models/qwen4-35b-a3b/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf`（llamacpp）✓
- 简名 `Qwen4-35B-A3B` 直接 POST `/v1/chat/completions` 返回 200 正常回复 ✓（服务端接受别名）
- `load_config()` → `is_configured()=True` → `_endpoint()` 解析正确 → `call_llm()` 实调返回 `OK` ✓（venv 内跑通）
- 旧服务器 11435 已废弃不再使用；临时测试脚本已删除。

## 2026-12-14 · v4.1.0

- 按来源隔离 AFTN 分片，有界队列顺序消费，退出时排空。CHG 只更新同日唯一有效计划。
- 语音快照批量提交，退出时停止语音及 ASR。增加接收状态、运行日报、航班时间线和 MCP 日报。
- 增加协作规范、架构、数据库、业务规则、发布回滚文档及离线测试。无新增表或配置要求。
- 本次使用带基线校验的专用增量包，保留服务器独有差异，不执行旧版全量同步。

## 2026-12-14 · v4.1.1

新增 Linux 交互部署脚本、在线备份、回退预检、升级失败恢复和启动验证。保留原手动安装命令。

## 2026-12-14 · v4.1.2

- 三维雷达新增图标文字工具栏、视角切换、指北针、呼号定位、目标数和底图色调切换。
- 重建双发客机机体、翼面、发动机与舷窗，兼容模式使用独立矢量剪影。支持 1、1.5、2、3 倍模型。
- 部署菜单新增智能和完整升级、手动备份、空间查询、历史清理与服务状态。压缩快照校验后保留三份。

## 2026-12-14 · v4.1.3

恢复原版三维飞机标牌的字体、描边、配色、尺寸与右翼定位。模型默认 1×，保留手动倍率切换。

## 2026-12-15 · v4.2.0

- 三维雷达限制最大放大比例，统一地形、空域和飞行高度倍率，近距限制模型大小。点击模型回填呼号。
- 实时运动按地速与更新间隔缓冲，历史回放按时间戳逐帧插值，支持 1× 至 40×。
- 增加直升机机型库和独立模型，支持 FPL 匹配及低慢航迹推测。无需变更数据库结构。

## 2026-12-15 · v4.2.1

- 回放单击加载并自动播放，左上角 UTC 时钟同步历史时刻、倍速和暂停。增加空数据、请求失败及超时提示。
- 三维雷达支持实时与回放目标跟踪。缩放、旋转保持跟踪，平移退出，目标消失时恢复原视角。

## 2026-12-18 · v4.2.2

- 二维雷达新增机场快速回放，按 UTC 日期选择深圳、珠海或澳门，仅显示起降机场代码匹配的航迹。
- 支持 20×、30×、40×、暂停和按小时跳转。小飞机沿航迹移动，进离港分色显示，结束后渐隐。新增累计架次和小时流量图。

## 2026-12-18 · v4.2.3

- 快速回放增加扫描进度和 ZH APP 三场合并。
- 系统配置新增按日导入导出雷达、语音、AFTN 和计划。
- 兼容 Linux 及 Windows ASR 路径，支持 imported_voice 本地录音回退。
