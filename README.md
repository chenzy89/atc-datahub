# ATC 综合数据中心 v4.2.3

平台汇集 AFTN、CAT062 雷达、航迹回放、语音与 ASR、气象云图和流量统计。基础 Web 服务使用 Flask 和 SQLite。按现场配置启用各数据源，语音、地图和 AI 等可选功能需要对应的依赖及数据文件。

## v4.2.3 使用入口

右上角系统配置经管理员验证后可选择 AI 工具或数据导入导出。按 UTC 日期勾选雷达历史、语音及 ASR 索引、AFTN 报文（接收日）、飞行计划（DOF），导出 ZIP。仅导入可信平台的完整数据包，重复记录以导入数据为准。导入前备份数据库、雷达历史和 imported_voice 目录，优先选择已完成接收的日期。

语音播放兼容 Windows 和 Linux ASR 索引，按 asr-cmdwav 后的相对路径查找 /mnt/asr-cmdwav，挂载不可用时查找项目 imported_voice 下的录音。快速回放新增扫描进度和 ZH APP 珠海进近（三场合并）。

在「雷达地图」选择「快速回放」，按 UTC 日期和机场（ZGSZ、ZGSD、VMMC）查询全天历史航迹。仅显示起降机场代码匹配的目标。系统从首个匹配航迹开始播放，支持 20×、30×、40× 切换、暂停、拖动进度和点击小时柱跳转。金色代表进港，银白色代表离港。目标结束后航迹按回放时间淡出 10 分钟。累计架次仅统计当前回放中已到达对应时间的航迹。

在雷达地图中打开 3D。左侧选择图层、航图与轨迹，右侧切换正北、俯视、斜视或全域。WebGL 模式可在暗色和原色影像间切换。飞机标牌沿用原版无底框双行样式。地图最大放大至 1:50000，超过 1:200000 后模型停止放大。高程倍率 1×、2×、3× 同步作用于地形、空域和飞行高度。顶部数量为筛选后的目标数，更新延迟表示前端未及时取得新响应。

点击飞机或输入完整呼号后点击「跟踪」，相机从后上方跟随目标。滚轮缩放、右键旋转时保持跟踪，左键平移退出并保留当前视角。目标消失或点击「退出跟踪」会恢复原视角。

选择 UTC 起始时间和时长，点击一次 ▶ 即可。左上角显示历史起始时间和加载状态，数据就绪后自动播放。时钟随倍速、暂停和进度跳转同步更新。

实时模型根据地速和换点间隔缓冲播放，显示可能落后数秒。历史回放按时间戳逐帧插值。直升机使用独立小型模型，标牌 H? 表示低慢航迹推测，不能作为机型确认依据。机型库见 [helicopters.json](aftn_web/helicopters.json)，补充代码放入 additional，重启服务后生效。

Linux 交付目录内运行 `/usr/bin/python3 deploy.py`，菜单支持预检、升级和回退，详见 [部署说明](DEPLOYMENT.md)。

- 首页点击「运行日报」或打开 [/operations](/operations)。默认按 UTC 当日查询，输入完整呼号查看同日各航段、起降时间、航路和移交点。支持浏览器打印或另存为 PDF。
- GET `/api/aftn_health` 返回当前进程接收指标。查看距最后收包秒数、队列深度与丢弃计数。处理线程存活不能证明组播正常。
- MCP 工具 `daily_flight_report` 接受 day 和可选 callsign。例如 `{"day":"2026-12-14","callsign":"TEST1"}`。报表由本机 SQL 生成，不调用外部模型。
- 升级前阅读 [部署与回滚](DEPLOYMENT.md)。开发前阅读 [协作规范](AGENTS.md)、[架构](ARCHITECTURE.md)、[数据库](DATABASE.md) 和 [业务规则](BUSINESS_RULES.md)。
- 离线验证命令为 `python -m unittest discover -s tests -v`。请在独立环境中运行，不要在生产机启动第二个接收进程。

## AFTN 基础功能

- **UDP 网络接收** — 监听组播/单播 UDP 报文，接收 AFTN 电报
- **多报文类型解析** — 支持 FPL（飞行计划）、DEP（起飞报）、ARR（落地报）、DLA（延误报）
- **SQLite 本地存储** — 原始报文与解析结果持久化存储，无需额外数据库服务
- **Web 查询界面** — 支持按航班号、起降机场、执飞日、应答机、机型等条件组合查询
- **REST API** — 提供 JSON API 接口，便于二次开发或对接其他系统

## 系统要求

- Python >= 3.8
- Linux / macOS / Windows（支持 Python 和 UDP 组播即可）

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置

编辑 `config.json`：

```json
{
  "system_name": "ATC AFTN WebHub",
  "network": {
    "aftn": {
      "bind_host": "0.0.0.0",
      "port": 31031,
      "multicast_group": "229.31.31.31",
      "interface_ip": "172.50.100.76"
    }
  },
  "database": {
    "path": "./data/aftn.db"
  },
  "web": {
    "host": "0.0.0.0",
    "port": 5000
  }
}
```

| 配置项 | 说明 |
|--------|------|
| `bind_host` | UDP 绑定地址，通常为 `0.0.0.0` |
| `port` | UDP 接收端口，默认 `31031` |
| `multicast_group` | 组播地址，留空则不加入组播 |
| `interface_ip` | 加入组播的网卡 IP，需根据实际网络填写 |
| `database.path` | SQLite 数据库文件路径 |
| `web.port` | Web 服务端口，默认 `5000` |

### 3. 启动

```bash
python3 -m aftn_web -c config.json --log-dir ./logs
```

按 `Ctrl+C` 终止。

**后台运行 / 重启（推荐用脚本，v3.6.0 起支持 `-r`）**：

```bash
bash start_aftn.sh                    # 启动（未运行才启动；已在运行则提示退出）
bash start_aftn.sh -r                 # 重启：先优雅停止、等端口释放，再启动（改模板后必须用这个）
bash start_aftn.sh -s                 # 停止
bash start_aftn.sh -t                 # 查看状态（端口 / PID / 当前页面版本）
```

`-r` 会轮询等待 5000 端口真正释放（最多 30s）再启动，避免旧进程优雅退出（约 2~4s）期间误判"仍在运行"而不重启。

> ⚠️ **不要手工 `echo $! > /tmp/aftn_web.pid`**。PID 文件是应用的互斥锁，由应用自己写入与删除；手工写入会让下一次启动被判定为"进程已运行"而直接退出。

**不要用 `pkill -f aftn_web && bash start_aftn.sh` 这种写法**：`pkill` 是异步的，`start_aftn.sh` 可能在旧进程还没退完时做端口检查从而跳过启动，最终服务全停（v3.6.0 前的脚本踩过这个坑，现已修复）。

### 4. 访问

- Web 页面：`http://<本机IP>:5000/`
- API 端点：`http://<本机IP>:5000/api/`

## 项目结构

```
atc_aftn_web/
├── aftn_web/
│   ├── __init__.py         # 包信息
│   ├── __main__.py         # 启动入口
│   ├── config.py            # 配置加载
│   ├── models.py            # 数据模型
│   ├── database.py          # SQLite 数据库层
│   ├── parser.py            # AFTN 报文解析器
│   ├── receiver.py          # UDP 接收器
│   ├── webapp.py            # Flask Web 应用
│   └── templates/
│       └── index.html       # 前端查询页面
├── config.json              # 配置文件
├── requirements.txt         # Python 依赖
├── pyproject.toml           # 项目元数据
└── README.md                # 本文档
```

## API 接口

### 统计信息

```
GET /api/stats
```

返回示例：

```json
{
  "total_flight_plans": 120,
  "by_type": { "FPL": 80, "DEP": 25, "ARR": 14, "DLA": 1 }
}
```

### 查询飞行计划

```
GET /api/flight_plans
```

支持以下查询参数（均为可选）：

| 参数 | 说明 |
|------|------|
| `callsign` | 航班号（模糊匹配） |
| `adep` | 起飞机场四字码（模糊匹配） |
| `adest` | 目的地机场四字码（模糊匹配） |
| `dof` | 执飞日期（ISO 格式，如 `2026-05-07`） |
| `ssr` | 应答机码（模糊匹配） |
| `aircraft_type` | 机型（模糊匹配） |
| `source_message_type` | 报文类型：FPL / DEP / ARR / DLA |
| `keyword` | 综合关键词（匹配航班号/机场/航路） |
| `limit` | 每页条数（默认 100，最大 500） |
| `offset` | 分页偏移 |

返回示例：

```json
{
  "total": 1,
  "records": [
    {
      "id": 1,
      "callsign": "CSN101",
      "adep": "ZGOW",
      "adest": "ZGGG",
      "ssr": "A2431",
      "aircraft_type": "B738",
      "flight_rules": "I",
      "route": "A461 IDUPA W22 GLN",
      "dof": "2026-05-07",
      "etd": "2026-05-07 13:30:00",
      "atd": "2026-05-07 13:45:00",
      "eta": "2026-05-07 14:20:00",
      "ata": "2026-05-07 14:18:00",
      "source_message_type": "ARR",
      "raw_message_text": "(ARR-CSN101-...)",
      "created_at": "2026-05-07 06:00:00",
      "updated_at": "2026-05-07 06:30:00"
    }
  ]
}
```

### 飞行计划详情

```
GET /api/flight_plans/<id>
```

### 机场进离场航迹

```
GET /api/airport_tracks?airport=ZGGG&date=2026-06-17
```

| 参数 | 说明 |
|------|------|
| `airport` | 机场四字码（需存在于 `config/airport_airspace.json`） |
| `date` | 执行日期（UTC，ISO 格式） |

返回机场空域配置、当天进场/离场架次统计，以及每条航迹裁剪到 `display_radius_km` 范围内的点（`lt`/`ln`/`fl`/`ts`）。

### 查询原始 AFTN 报文

```
GET /api/aftn_messages?message_type=FPL&limit=50
```

## AFTN 报文格式

### 支持的报文类型

系统支持解析以下 ICAO 标准 AFTN 报文：

| 类型 | 说明 | 示例 |
|------|------|------|
| FPL | 飞行计划 | `(FPL-CSN101-IS-B738/M-SDE2E3FGHIJ5J15WXY/LB1-ZGOW1330-N0480F300 A461 IDUPA W22 GLN-ZGGG0020-REG/B5600 DOF/260507)` |
| DEP | 起飞报 | `(DEP-CSN101-ZGOW1203-ZGGG)` |
| ARR | 落地报 | `(ARR-CSN101-ZGOW-ZGGG1458)` |
| DLA | 延误报 | `(DLA-CSN101-ZGOW1500-ZGGG)` |

### 接收数据格式

系统同时支持以下两种输入格式：

**格式一：纯 AFTN 文本**

直接在 UDP 包 payload 中发送括号包围的报文：

```
(FPL-CSN101-IS-...)
```

**格式二：JSON 包裹（推荐）**

通过组播/单播发送 JSON 格式数据：

```json
{
  "UtcTime": "2026-05-07 03:56:35",
  "MessageType": "",
  "MessageText": "RDX2627 070356 FF ZGJDADTM ... (FPL-CSN101-ZGOW1330-...)"
}
```

`MessageText` 中的 AFTN 报文会被自动提取和解析。

## 数据库

使用 SQLite 存储，数据文件路径由 `config.json` 中的 `database.path` 指定。

### 主要表结构

**aftn_messages** — 原始 AFTN 报文

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INTEGER | 主键 |
| raw_text | TEXT | 原始报文全文 |
| message_type | TEXT | 报文类型 |
| message_text | TEXT | 提取的核心报文内容 |
| utc_time | TEXT | 报文 UTC 时间 |
| received_at | TEXT | 接收时间 |

**flight_plans** — 解析后的飞行计划

| 字段 | 类型 | 说明 |
|------|------|
| id | INTEGER | 主键 |
| callsign | TEXT | 航班号 |
| adep | TEXT | 起飞机场 |
| adest | TEXT | 目的地机场 |
| ssr | TEXT | 应答机码 |
| aircraft_type | TEXT | 机型 |
| flight_rules | TEXT | 飞行规则（I/V） |
| route | TEXT | 航路信息 |
| dof | TEXT | 执飞日期 |
| etd / atd | TEXT | 预计/实际起飞时间 |
| eta / ata | TEXT | 预计/实际落地时间 |
| raw_message_text | TEXT | 原始报文全文 |

## 数据保留策略与维护排程

由**外部配置文件 `config/retention.json`** 控制（不固化在代码里，改完无需重启：清理线程每小时重读一次，当日到点即生效）。

| 配置项 | 默认 | 说明 |
|---|---|---|
| `cleanup_enabled` | true | 是否启用每日过期数据清理 |
| `aftn_messages_days` | 90 | AFTN 报文（aftn_messages）保留天数 |
| `radar_history_days` | 90 | 雷达航迹历史文件（data/radar_history/*.jsonl.gz）保留天数 |
| `flight_tracks_days` | 180 | 航迹回放表（flight_tracks）保留天数 |
| `asr_text_days` | 180 | 语音识别文本（asr_text）保留天数 |
| `clean_hour_bj` | 2 | 每日清理执行时间（北京时整点） |
| `vacuum_enabled` | true | 是否启用每日 VACUUM 收缩数据库 |
| `vacuum_hour_bj` | 4 | VACUUM 执行时间（北京时整点） |
| `vacuum_min_free_mb` | 4 | 空闲页不足此值(MB)时跳过 VACUUM，避免无意义整库重写 |

示例（`config/retention.json`）：

```json
{
  "cleanup_enabled": true,
  "aftn_messages_days": 90,
  "radar_history_days": 90,
  "flight_tracks_days": 180,
  "asr_text_days": 180,
  "clean_hour_bj": 2,
  "vacuum_enabled": true,
  "vacuum_hour_bj": 4,
  "vacuum_min_free_mb": 4
}
```

说明：

- 清理按各表的日期字段删除超过保留期的数据（`aftn_messages.received_at` / `asr_text.received_at` / `flight_tracks.dof` / 雷达历史文件名日期）。
- SQLite 删除记录**不会自动收缩文件**，因此每天在 `vacuum_hour_bj` 执行一次 `VACUUM` 真正释放空间。
- 单个文件缺失、JSON 损坏或字段值非法时会自动回退到内置默认值并记录告警，不影响程序运行。

## 雷达航迹历史（回放数据）

- 存储位置：`data/radar_history/radar_YYYYMMDD.jsonl.gz`，每天一个文件，多成员 gzip JSONL（缓冲 5 秒 / 200 条刷盘，尾部不完整成员自动跳过，crash-safe）。
- 每条记录即一帧原始航迹点（字段缩写见 `aftn_web/radar_history.py`）：`ts` 时间 / `cs` 呼号 / `ss` 二次代码 / `lt`/`ln` 经纬度 / `fl` 高度 / `hd` 航向 / `sp` 速度 / `ap`/`ad` 起降地 / `rw` 跑道 / `fp` 飞行程序 / `cf` CFL 许可高度(米) / `si` 扇区索引。
- **CFL 前向保持**：CAT062 计划块的 CFL 并非每帧都带，若按帧原样存储，回放时绝大多数帧会显示 `0000`。因此写入时按呼号做「有值才覆盖、否则沿用最后已知值」（与实时 `fdr_store` 行为一致）；同一呼号超过 30 分钟无更新则丢弃保持值（防呼号复用串值），跨日自动清空。真·雷达未提供 CFL 的架次仍为 `0`。

## 机场进离场航迹（按空域识别）

飞行计划页新增「广州进离场」「惠州进离场」按钮：选择日期后，把当天所有航迹中**曾进入机场空域圆柱体**的航班画在一张图上，进场/离场用不同色系、同日高度用颜色深浅表示。

- 识别条件：航迹任一点同时满足「距机场中心 ≤ `radius_km`」且「高度 ≤ `ceiling_m`」，即视为该机场进离场航班；进/离场优先按飞行计划的 `adep`/`adest` 判断，计划缺失时按进入空域前后的高度变化推断。
- 配置文件：**`config/airport_airspace.json`**，改完刷新页面即生效（后端每次请求重读，无需重启）。

| 配置项 | 说明 |
|---|---|
| `name` | 机场显示名称 |
| `center.lat` / `center.lon` | 机场中心点（十进制度） |
| `radius_km` | 识别空域半径（公里） |
| `ceiling_m` | 识别空域高度上限（米） |
| `display_radius_km` | 图上绘制范围半径（公里，默认 60） |
| `color_scale_m` | 高度配色上限（米，默认 3000，超出按最高色显示） |

默认已配置广州白云（ZGGG，6 km / 300 m）和惠州平潭（ZGHZ，8 km / 500 m）。地图支持滚轮缩放、按住拖动。

数据取自 **`data/radar_history/radar_YYYYMMDD.jsonl.gz`**（`flight_tracks` 只保存深圳终端区航班，不含广州/惠州）。首次查询某个日期需要扫描当天雷达历史，约 10–30 秒；结果缓存到 `data/airport_tracks/YYYY-MM-DD.json.gz`，之后同一日期秒开（当天缓存 30 分钟后自动重建）。可查询范围受雷达历史保留天数（默认 90 天）限制。

## 气象云量（cloud_cover）

- **指标**：把云图 PNG 上固定区域 `(550,280)-(780,380)` 裁出后重新压成 PNG 的字节数（KB）作为“云量代理”（云多→细节多→KB 大）；每小时对本小时全部云图（约每 6 分钟一张）取平均。
- **入库**：`cloud_cover(date, hour, avg_kb, count, level, created_at)`（`data/aftn.db`），只存统计值，**图片不入库**。`level` = 把 avg_kb 按阈值分 0–11 级。
- **数据源**：`/mnt/WXMap/<MMDD>/HHmm.PNG`（目录/文件名均为北京时，入库自动转 UTC）。挂载见上文 fstab（按需 automount）。
- **补扫提速（v2.3.13）**：补全/启动扫描时**先按名称换算目标小时，已入库的不再下载/裁剪**：
  - 某目录 24 个小时都已在库 → 连列目录都省掉（零共享盘访问，月视图补全从分钟级 → 毫秒级）
  - 部分缺失 → 只处理缺的小时；`当前小时/上一小时` 始终刷新（云图整点内仍会陆续到）
  - 前端月视图改为**先渲染已入库数据，再后台补全**，打开即出图
- **可选取样**：`config.json` 的 `cloud_cover.sample_per_hour`（默认 `0`=全部；设为如 `2` 则每小时只取前 2 张参与平均）——首次补全新历史时能再快 ~90%，代价是均值略粗。

## 自重启接口（v3.6.0）

改模板/代码后不必登录宿主机手工重启：

```bash
curl -X POST http://127.0.0.1:5000/api/system/restart
# → {"ok": true, "port": 5000, "msg": "重启中，约 3~5 秒后恢复"}
```

- 仅接受**本机回环**调用（`127.0.0.1`/`::1`），远程访问返回 403。
- 实现：派生一个脱离当前进程的 `/bin/sh`，轮询等 5000 端口释放（最多 30s，若期间已被别的实例占用则直接退出防双开），再按 `start_aftn.sh` 同方式 `nohup python3 -m aftn_web ...` 拉起新实例；本进程 0.6s 后 `os._exit(0)`。
- 新实例的标准输出追加到 `logs/restart.log`，异常排查看这里。
- 注意：退出是硬退出，正在写入的 SQLite 事务可能回滚；建议避开整点 AFTN 高峰，或先用页面确认无人在录入。

## 开机自启（systemd）

创建服务文件 `/etc/systemd/system/atc-aftn-web.service`：

```ini
[Unit]
Description=ATC AFTN WebHub
After=network.target

[Service]
Type=simple
User=<你的用户名>
WorkingDirectory=/home/share/atc_aftn_web
ExecStart=/home/<用户名>/.pyenv/shims/python3 -m aftn_web -c /home/share/atc_aftn_web/config.json --log-dir /home/share/atc_aftn_web/logs
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

启用服务：

```bash
sudo systemctl daemon-reload
sudo systemctl enable atc-aftn-web
sudo systemctl start atc-aftn-web
sudo systemctl status atc-aftn-web
```

## License

MIT
