#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""珠三角离线卫星影像下载 + WGS84 配准（atc_datahub 3D 雷达视图配套）。

合规说明
--------
* 影像只取自国内合规地图服务白名单：
    - amap       高德卫星影像公开瓦片（style=6，无需 key，GCJ-02 坐标系）
    - tianditu   天地图 img_w（CGCS2000 ≈ WGS84，需单位自行申请的 tk）
  不使用 Google / Apple / Bing 海外版 / Mapbox / OSM 境外瓦片 / Esri 等
  无国内测绘资质的第三方源。
* 本脚本不内置、不写入文件、不打印任何密钥。--tk 仅在本进程内存中拼接 URL。
* 产物只落在本机磁盘，前端运行时零外网请求。
* 批量缓存影像前请确认对应平台服务条款；正式/生产部署请使用本单位授权的
  影像数据，并保留审图号与来源标注。地理信息数据不得擅自转让或公开传播。

用法
----
    # 默认：高德公开卫星瓦片，z=10，输出 1024px 宽
    python scripts/fetch_prd_satellite.py

    # 更清晰（瓦片数约 4 倍）
    python scripts/fetch_prd_satellite.py --zoom 11 --size 1536

    # 单位已申请天地图 tk 时改用无偏移影像（tk 只在命令行临时传入）
    python scripts/fetch_prd_satellite.py --provider tianditu --tk <本单位密钥>

产物
----
    data/prd_tiles/<provider>/<z>/<x>/<y>.png   原始瓦片（本地离线存档，可复现）
    aftn_web/static/geo/prd_satellite.png       WGS84 配准的大图，交给
                                                build_prd_geo.py --satellite 使用
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError as exc:  # pragma: no cover
    sys.exit("缺少依赖：%s\n请先执行 pip install Pillow numpy" % exc)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOUNDS = (112.0, 21.5, 115.0, 23.5)  # west, south, east, north（珠三角）
BG = (10, 22, 40)
PI = math.pi
GCJ_A = 6378245.0
GCJ_EE = 0.00669342162296594323
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
      "AppleWebKit/537.36 atc_datahub-offline-tiles/1.0")


# --------------------------------------------------------------------------
# GCJ-02 加偏（公开算法，向量化）。目标：把 WGS84 采样点换算到高德瓦片所在的
# GCJ-02 坐标，再从瓦片 mosaic 中取色，使输出大图与本系统的 WGS84 航迹对齐。
# --------------------------------------------------------------------------
def _transform_lat(x, y):
    r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y
    r += 0.2 * np.sqrt(np.abs(x))
    r += (20.0 * np.sin(6.0 * x * PI) + 20.0 * np.sin(2.0 * x * PI)) * 2.0 / 3.0
    r += (20.0 * np.sin(y * PI) + 40.0 * np.sin(y / 3.0 * PI)) * 2.0 / 3.0
    r += (160.0 * np.sin(y / 12.0 * PI) + 320.0 * np.sin(y * PI / 30.0)) * 2.0 / 3.0
    return r


def _transform_lon(x, y):
    r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y
    r += 0.1 * np.sqrt(np.abs(x))
    r += (20.0 * np.sin(6.0 * x * PI) + 20.0 * np.sin(2.0 * x * PI)) * 2.0 / 3.0
    r += (20.0 * np.sin(x * PI) + 40.0 * np.sin(x / 3.0 * PI)) * 2.0 / 3.0
    r += (150.0 * np.sin(x / 12.0 * PI) + 300.0 * np.sin(x / 30.0 * PI)) * 2.0 / 3.0
    return r


def wgs84_to_gcj02(lon, lat):
    x, y = lon - 105.0, lat - 35.0
    dlat, dlon = _transform_lat(x, y), _transform_lon(x, y)
    rad = lat / 180.0 * PI
    magic = 1.0 - GCJ_EE * np.sin(rad) ** 2
    sq = np.sqrt(magic)
    dlat = dlat * 180.0 / ((GCJ_A * (1.0 - GCJ_EE)) / (magic * sq) * PI)
    dlon = dlon * 180.0 / (GCJ_A / sq * np.cos(rad) * PI)
    inside = (lon >= 73.66) & (lon <= 135.05) & (lat >= 3.86) & (lat <= 53.55)
    return np.where(inside, lon + dlon, lon), np.where(inside, lat + dlat, lat)


def lonlat_to_tile(lon, lat, z):
    """Web 墨卡托浮点瓦片坐标（支持标量或数组）。"""
    n = 2 ** z
    fx = (lon + 180.0) / 360.0 * n
    latr = np.radians(np.clip(lat, -85.0, 85.0))
    fy = (1.0 - np.log(np.tan(latr) + 1.0 / np.cos(latr)) / PI) / 2.0 * n
    return fx, fy


def tile_url(provider, z, x, y, tk):
    if provider == "amap":
        s = (x + y) % 4 + 1
        return ("https://webst%02d.is.autonavi.com/appmaptile"
                "?style=6&x=%d&y=%d&z=%d" % (s, x, y, z))
    s = (x + y) % 8
    return ("https://t%d.tianditu.gov.cn/img_w/wmts?SERVICE=WMTS&REQUEST=GetTile"
            "&VERSION=1.0.0&LAYER=img&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles"
            "&TILEMATRIX=%d&TILEROW=%d&TILECOL=%d&tk=%s" % (s, z, y, x, tk))


def tile_range(bounds, z, provider, pad=1):
    """按输出经纬度范围求所需瓦片编号，四边各多留一张以覆盖 GCJ-02 偏移。"""
    west, south, east, north = bounds
    lons = np.linspace(west, east, 33)
    lats = np.linspace(south, north, 33)
    lon, lat = np.meshgrid(lons, lats)
    if provider == "amap":
        lon, lat = wgs84_to_gcj02(lon, lat)
    fx, fy = lonlat_to_tile(lon, lat, z)
    return (int(math.floor(float(fx.min()))) - pad,
            int(math.floor(float(fx.max()))) + pad,
            int(math.floor(float(fy.min()))) - pad,
            int(math.floor(float(fy.max()))) + pad)


def build_opener():
    proxy = (os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
             or os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY"))
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def fetch_one(job, opener, delay, refresh):
    z, x, y, path, url = job
    if (not refresh) and path.exists() and path.stat().st_size > 100:
        return "cached", x, y, ""
    last = ""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with opener.open(req, timeout=20) as resp:
                data = resp.read()
            if len(data) < 500:
                raise ValueError("响应过小 %d B（可能是空白/错误瓦片）" % len(data))
            im = Image.open(io.BytesIO(data)).convert("RGB")
            path.parent.mkdir(parents=True, exist_ok=True)
            im.save(path, "PNG")
            time.sleep(delay)            # 控制节奏，避免短时间大量请求
            return "ok", x, y, ""
        except Exception as exc:
            last = str(exc)
            time.sleep(0.4 * (attempt + 1))
    return "fail", x, y, last


def bilinear(arr, px, py):
    """从 mosaic RGB 数组按浮点坐标双线性采样。"""
    h, w = arr.shape[:2]
    ix = np.floor(px).astype(np.int32)
    iy = np.floor(py).astype(np.int32)
    dx = (px - ix).astype(np.float32)[..., None]
    dy = (py - iy).astype(np.float32)[..., None]

    def get(xx, yy):
        return arr[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)].astype(np.float32)

    c00, c10 = get(ix, iy), get(ix + 1, iy)
    c01, c11 = get(ix, iy + 1), get(ix + 1, iy + 1)
    out = (c00 * (1 - dx) * (1 - dy) + c10 * dx * (1 - dy)
           + c01 * (1 - dx) * dy + c11 * dx * dy)
    valid = (px >= 0) & (px < w - 1) & (py >= 0) & (py < h - 1)
    out[~valid] = np.array(BG, dtype=np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description="下载珠三角合规卫星瓦片并生成离线配准大图")
    ap.add_argument("--provider", choices=("amap", "tianditu"), default="amap",
                    help="影像源，默认高德公开卫星瓦片（无需密钥）")
    ap.add_argument("--tk", default="", help="天地图 tk，仅本进程使用，不写入任何文件")
    ap.add_argument("--bounds", nargs=4, type=float, default=list(DEFAULT_BOUNDS),
                    metavar=("W", "S", "E", "N"), help="输出范围，默认 112 21.5 115 23.5")
    ap.add_argument("--zoom", type=int, default=10, help="瓦片层级（默认 10）")
    ap.add_argument("--size", type=int, default=1024, help="输出大图宽度（默认 1024）")
    ap.add_argument("--tiles-dir", default=str(ROOT / "data" / "prd_tiles"),
                    help="瓦片存档根目录")
    ap.add_argument("--out", default=str(ROOT / "aftn_web" / "static" / "geo" / "prd_satellite.png"))
    ap.add_argument("--workers", type=int, default=4, help="并发下载线程数")
    ap.add_argument("--delay", type=float, default=0.08, help="每张瓦片下载后的间隔秒数")
    ap.add_argument("--refresh", action="store_true", help="忽略本地缓存，强制重新下载")
    args = ap.parse_args()

    if args.provider == "tianditu" and not args.tk:
        sys.exit("天地图 img_w 需要 tk：请在官方开放平台申请后以 --tk 传入"
                 "（脚本不会保存密钥）。或改用默认的高德公开瓦片。")

    bounds = tuple(args.bounds)
    west, south, east, north = bounds
    z = args.zoom
    x0, x1, y0, y1 = tile_range(bounds, z, args.provider)
    total = (x1 - x0 + 1) * (y1 - y0 + 1)
    if total > 2000:
        sys.exit("瓦片数量 %d 过多，请降低 --zoom 或缩小 --bounds" % total)

    tiles_root = Path(args.tiles_dir) / args.provider
    jobs = []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            jobs.append((z, x, y, tiles_root / str(z) / str(x) / ("%d.png" % y),
                         tile_url(args.provider, z, x, y, args.tk)))

    print("影像源   : %s%s" % (args.provider,
          "（GCJ-02，输出已纠偏到 WGS84）" if args.provider == "amap" else "（CGCS2000）"))
    print("范围     : %.2f~%.2f E / %.2f~%.2f N, z=%d" % (west, east, south, north, z))
    print("瓦片     : x %d~%d, y %d~%d, 共 %d 张 -> %s" % (x0, x1, y0, y1, total, tiles_root))
    print("下载中…")

    opener = build_opener()
    stat = {"ok": 0, "cached": 0, "fail": 0}
    failures = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = [pool.submit(fetch_one, j, opener, args.delay, args.refresh) for j in jobs]
        for fut in as_completed(futs):
            kind, x, y, err = fut.result()
            stat[kind] += 1
            if kind == "fail":
                failures.append("(%d,%d) %s" % (x, y, err[:80]))
    print("  新下载 %d / 命中缓存 %d / 失败 %d" % (stat["ok"], stat["cached"], stat["fail"]))
    for f in failures[:8]:
        print("    失败瓦片:", f)
    if stat["ok"] + stat["cached"] == 0:
        sys.exit("没有任何可用瓦片，请检查网络或 --provider / --tk 设置")

    # 拼 mosaic
    mw, mh = (x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256
    mosaic = np.empty((mh, mw, 3), dtype=np.uint8)
    mosaic[:] = np.array(BG, dtype=np.uint8)
    for zz, x, y, path, _ in jobs:
        if path.exists():
            try:
                im = Image.open(path).convert("RGB")
                if im.size != (256, 256):
                    im = im.resize((256, 256), Image.LANCZOS)
                mosaic[(y - y0) * 256:(y - y0 + 1) * 256,
                       (x - x0) * 256:(x - x0 + 1) * 256] = np.asarray(im)
            except Exception:
                pass

    # WGS84 配准重采样（与前端 PlaneGeometry 的经纬度线性网格一致）
    ow = args.size
    oh = max(1, int(round(ow * (north - south) / (east - west))))
    lon = west + (np.arange(ow, dtype=np.float64) + 0.5) / ow * (east - west)
    lat = north - (np.arange(oh, dtype=np.float64) + 0.5) / oh * (north - south)
    lon, lat = np.meshgrid(lon, lat)
    if args.provider == "amap":
        lon, lat = wgs84_to_gcj02(lon, lat)
    fx, fy = lonlat_to_tile(lon, lat, z)
    px = (fx - x0) * 256 - 0.5
    py = (fy - y0) * 256 - 0.5
    rgb = bilinear(mosaic, px, py)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, "RGB").save(out, "PNG", optimize=True)
    print("输出大图 : %s  (%d x %d, %.2f MB)" % (out, ow, oh, out.stat().st_size / 1048576))

    info = {
        "provider": args.provider,
        "zoom": z,
        "bounds": {"west": west, "south": south, "east": east, "north": north},
        "crs": "EPSG:4326（WGS84，已做 GCJ-02 纠偏）" if args.provider == "amap"
               else "CGCS2000（≈WGS84）",
        "tile_count": total,
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "note": ("仅本地离线存档，运行时不访问外网；影像版权归原服务方所有，"
                 "正式部署请使用本单位授权数据并确认服务条款、审图号与来源标注"),
    }
    (tiles_root / "SOURCE.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("来源记录 : %s" % (tiles_root / "SOURCE.json"))
    print("下一步   : python scripts/build_prd_geo.py --satellite %s --size %d" % (out, ow))


if __name__ == "__main__":
    main()
