#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""珠三角离线卫星影像 + DEM 高程 3D 地形生成器（atc_datahub 3D 雷达视图配套）。

用途
----
把「合规来源、在开发机下载」的 DEM 高程数据与卫星影像瓦片，转换成
前端 3D 视图直接读取的离线资源（运行时零外网请求，适合空管内網部署）：

    aftn_web/static/geo/prd_heightmap.png   8bit 灰度高程
    aftn_web/static/geo/prd_relief.png     高程分级 + 山体晕渲（无卫星图时的底图）
    aftn_web/static/geo/prd_satellite.png  卫星影像（可选）
    aftn_web/static/geo/prd_terrain.json   地理配准元数据

数据来源与合规要求见 aftn_web/static/geo/DATA_SOURCES.md。
本脚本不内置、不请求任何地图服务密钥；影像瓦片由 fetch_prd_satellite.py
从合规来源下载到本地后离线使用。省略 --dem 时生成平面卫星底图（不伪造高程）。

依赖
----
    pip install Pillow numpy
    pip install rasterio        # 仅当 DEM 为 GeoTIFF 时需要

用法示例
--------
    # 只有 DEM，生成 3D 地形 + 晕渲底图
    python scripts/build_prd_geo.py --dem data/ASTGTM_N22E113.tif \
        --bounds 112.0 21.5 115.0 23.5 --size 512

    # DEM + 天地图影像瓦片目录（z/x/y.png，自行用合法 tk 下载）
    python scripts/build_prd_geo.py --dem data/ASTGTM_N22E113.tif \
        --tiles data/img_w_tiles --zoom 10 --size 512

    # DEM 是已裁好的灰度 PNG（需指定像素值对应的高程范围）
    python scripts/build_prd_geo.py --dem data/height.png \
        --dem-bounds 112.0 21.5 115.0 23.5 --dem-min 0 --dem-max 1200

    # 无 DEM：只生成平面卫星底图（配合 fetch_prd_satellite.py 下载的离线影像）
    python scripts/build_prd_geo.py \
        --satellite data/prd_tiles/amap/mosaic_wgs84.png --size 1024
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError as exc:  # pragma: no cover
    sys.exit("缺少依赖：%s\n请先执行 pip install Pillow numpy" % exc)

DEFAULT_BOUNDS = (112.0, 21.5, 115.0, 23.5)  # west, south, east, north（珠三角）
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "aftn_web" / "static" / "geo"

# 高程分级配色（海 → 平原 → 丘陵 → 山地）
STOPS = [0.00, 0.02, 0.15, 0.45, 0.75, 1.00]
COLORS = [
    (12, 32, 58), (20, 58, 86), (58, 100, 76),
    (120, 132, 92), (160, 148, 116), (225, 228, 232),
]


def _read_tfw(path: Path):
    """读取 ESRI world file 的 6 个系数：a, b, c, d, e, f。不存在返回 None。"""
    tfw = path.with_suffix(path.suffix + "w")  # .tif -> .tifw（兼容）
    if not tfw.exists():
        tfw = path.with_suffix(".tfw")          # 常见写法
    if not tfw.exists():
        return None
    try:
        v = [float(x) for x in tfw.read_text(encoding="utf-8", errors="ignore").split()]
        return v if len(v) >= 6 else None
    except Exception:
        return None


def _mercator_to_lonlat(x, y):
    """Web Mercator 米 → WGS84 经纬度。"""
    lon = x / 20037508.34 * 180.0
    lat = math.degrees(2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2)
    return lon, lat


def _lonlat_to_mercator(lon, lat):
    x = lon / 180.0 * 20037508.34
    y = 6378137.0 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return x, y


def crop_mercator_tif(path: Path, bounds, width):
    """裁切 Web Mercator 投影的 GeoTIFF 影像到经纬度 bounds，返回 RGB 图像。

    依赖 .tfw 世界文件提供左上角原点与像素分辨率（高德矩形下载目录的标准产物）。
    Pillow 直接解码 GeoTIFF，与瓦片拼接路径独立，原 --tiles/--satellite 行为不变。
    """
    Image.MAX_IMAGE_PIXELS = None               # 影像 1.7 亿像素，放开解压炸弹阈值
    im = Image.open(path).convert("RGB")
    tfw = _read_tfw(path)
    if not tfw:
        sys.exit("Web Mercator 影像缺少 .tfw 世界文件，无法地理配准：%s" % path)
    a, _b, _c, d, e, f = tfw[:6]                 # d 通常为负值（向北在上）
    w, h = im.size
    west, south, east, north = bounds
    mx0, my_top = _lonlat_to_mercator(west, north)
    mx1, my_bot = _lonlat_to_mercator(east, south)
    col0, col1 = (mx0 - e) / a, (mx1 - e) / a
    row0, row1 = (my_top - f) / d, (my_bot - f) / d
    box = (int(round(col0)), int(round(row0)), int(round(col1)), int(round(row1)))
    box = (max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3]))
    if box[2] <= box[0] or box[3] <= box[1]:
        sys.exit("影像与输出 bounds 无交集：%s" % (box,))
    crop = im.crop(box)
    out_h = max(1, int(width * (north - south) / (east - west)))
    return crop.resize((width, out_h), Image.LANCZOS)


def read_dem(path: Path, dem_bounds, dem_min, dem_max):
    """返回 (float32 高程数组, 覆盖范围, 高程下限, 高程上限)。"""
    if path.suffix.lower() in (".tif", ".tiff"):
        # 优先 rasterio（原路径，Linux 生产行为不变）；缺失时回退 Pillow 读经纬度 float GeoTIFF
        try:
            import rasterio
        except ImportError:
            rasterio = None
        if rasterio is not None:
            with rasterio.open(path) as ds:
                arr = ds.read(1).astype(np.float32)
                nodata = ds.nodata
                if nodata is not None:
                    arr[arr == nodata] = np.nan
                b = ds.bounds
                bounds = (b.left, b.bottom, b.right, b.top)
                if ds.crs is not None and ds.crs.to_epsg() not in (4326, None):
                    if dem_bounds is None:
                        sys.exit("该 GeoTIFF 非经纬度投影，请用 --dem-bounds 指定其经纬度范围")
                    bounds = dem_bounds
        else:
            # Pillow 回退：仅支持 EPSG:4326 单波段（mode F/I）；投影数据请用 rasterio
            Image.MAX_IMAGE_PIXELS = None
            im = Image.open(path)
            if im.mode not in ("F", "I", "I;16", "L"):
                sys.exit("Pillow 回退仅支持单波段高程 GeoTIFF（mode F/I/L），当前 mode=%s；"
                         "其他投影请安装 rasterio" % im.mode)
            arr = np.asarray(im, dtype=np.float32)
            tfw = _read_tfw(path)
            if tfw:
                a, _b, _c, d, e, f = tfw[:6]
                h, w = arr.shape
                bounds = (e, f + h * d, e + w * a, f)
            elif dem_bounds:
                bounds = dem_bounds
            else:
                sys.exit("GeoTIFF 缺少 .tfw 且未指定 --dem-bounds，无法确定高程范围")
        valid = arr[np.isfinite(arr)]
        if valid.size == 0:
            sys.exit("DEM 中没有有效高程值")
        lo = float(np.nanmin(valid)) if dem_min is None else dem_min
        hi = float(np.nanmax(valid)) if dem_max is None else dem_max
        arr = np.nan_to_num(arr, nan=lo)
        return arr, bounds, lo, hi

    im = Image.open(path).convert("L")
    arr = np.asarray(im, dtype=np.float32)
    if dem_bounds is None:
        sys.exit("灰度 PNG 需用 --dem-bounds west south east north 指定覆盖范围")
    lo = 0.0 if dem_min is None else dem_min
    hi = 1200.0 if dem_max is None else dem_max
    # 8bit 像素值线性映射到高程
    return arr / 255.0 * (hi - lo) + lo, dem_bounds, lo, hi


def crop_to_bounds(arr, src_bounds, dst_bounds, width):
    """按经纬度裁切并重采样，返回 (2D 数组, 输出高度)。"""
    sw, ss, se, sn = src_bounds
    dw, ds, de, dn = dst_bounds
    h, w = arr.shape
    x0 = (dw - sw) / (se - sw) * w
    x1 = (de - sw) / (se - sw) * w
    y0 = (sn - dn) / (sn - ss) * h          # 北在上
    y1 = (sn - ds) / (sn - ss) * h
    box = (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))
    im = Image.fromarray(arr, mode="F")
    # 超出源范围时先扩展画布，避免黑边
    if box[0] < 0 or box[1] < 0 or box[2] > w or box[3] > h:
        pad = max(-box[0], -box[1], box[2] - w, box[3] - h) + 2
        canvas = Image.new("F", (w + 2 * pad, h + 2 * pad), float(np.nanmin(arr)))
        canvas.paste(im, (pad, pad))
        im = canvas
        box = tuple(v + pad for v in box)
    out_h = max(1, int(width * (dn - ds) / (de - dw)))
    crop = im.crop(box).resize((width, out_h), Image.BILINEAR)
    return np.asarray(crop, dtype=np.float32), out_h


def make_relief(norm):
    """高程分级 + 西北方向山体晕渲，返回 RGB uint8 数组。"""
    flat = norm.ravel()
    rgb = np.stack([np.interp(flat, STOPS, [c[i] for c in COLORS]) for i in range(3)], axis=1)
    rgb = rgb.reshape(norm.shape[0], norm.shape[1], 3)
    gy, gx = np.gradient(norm.astype(np.float32))
    # 法向 (-gx, -gy, 1)，光源西北偏上
    nx, ny, nz = -gx * 6.0, gy * 6.0, np.ones_like(gx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = 0.60, -0.45, 0.66
    shade = np.clip((nx * lx + ny * ly + nz * lz) * inv, 0.35, 1.15)
    rgb = np.clip(rgb * shade[:, :, None], 0, 255).astype(np.uint8)
    return rgb


def lonlat_to_tile(lon, lat, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(max(-85.0, min(85.0, lat)))
    y = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n
    return x, y


def mosaic_tiles(tiles_dir: Path, z: int, bounds, width):
    """把本地 XYZ 瓦片（z/x/y.png）按 Web 墨卡托拼成与 bounds 对齐的大图。"""
    west, south, east, north = bounds
    fx0, fy_bottom = lonlat_to_tile(west, south, z)
    fx1, fy_top = lonlat_to_tile(east, north, z)
    x0, x1 = math.floor(fx0), math.floor(fx1)
    y0, y1 = math.floor(fy_top), math.floor(fy_bottom)
    if (x1 - x0 + 1) * (y1 - y0 + 1) > 4000:
        sys.exit("瓦片数量过多（>4000），请降低 --zoom 或缩小 --bounds")
    W, H = (x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256
    canvas = Image.new("RGB", (W, H), (10, 22, 40))
    found = 0
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            p = tiles_dir / str(z) / str(x) / ("%d.png" % y)
            if p.exists():
                try:
                    tile = Image.open(p).convert("RGB")
                    canvas.paste(tile, ((x - x0) * 256, (y - y0) * 256))
                    found += 1
                except Exception:
                    pass
    if not found:
        return None
    left, right = (fx0 - x0) * 256, (fx1 - x0) * 256
    top, bottom = (fy_top - y0) * 256, (fy_bottom - y0) * 256
    crop = canvas.crop((int(left), int(top), int(right), int(bottom)))
    out_h = max(1, int(width * (north - south) / (east - west)))
    return crop.resize((width, out_h), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser(description="生成珠三角离线 DEM 地形 / 卫星影像资源")
    ap.add_argument("--dem", help="DEM GeoTIFF 或 8bit 灰度 PNG；省略则生成平面贴图（需配合 --satellite/--tiles）")
    ap.add_argument("--dem-bounds", nargs=4, type=float, metavar=("W", "S", "E", "N"),
                    help="DEM 覆盖范围（PNG 必填）")
    ap.add_argument("--dem-min", type=float, help="高程下限（米），GeoTIFF 可自动推断")
    ap.add_argument("--dem-max", type=float, help="高程上限（米），GeoTIFF 可自动推断")
    ap.add_argument("--bounds", nargs=4, type=float, default=list(DEFAULT_BOUNDS),
                    metavar=("W", "S", "E", "N"), help="输出范围，默认 112 21.5 115 23.5")
    ap.add_argument("--size", type=int, default=512, help="高度图宽度（默认 512）")
    ap.add_argument("--tiles", help="本地 XYZ 瓦片根目录（z/x/y.png），不请求网络")
    ap.add_argument("--zoom", type=int, default=10, help="瓦片层级（默认 10）")
    ap.add_argument("--satellite", help="已与 bounds 对齐的卫星影像大图（替代 --tiles）")
    ap.add_argument("--satellite-geotiff",
                    help="Web Mercator 投影的 GeoTIFF 影像（需同名 .tfw），按 bounds 自动裁切（替代 --tiles/--satellite）")
    ap.add_argument("--terrain-exag", type=float, default=1.0, help="地形高度放大倍数")
    ap.add_argument("--source", default="", help="数据来源说明，写入元数据")
    ap.add_argument("--out", default=str(OUT_DIR), help="输出目录")
    args = ap.parse_args()

    bounds = tuple(args.bounds)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 无 DEM 时生成「零高程」平面贴图：不伪造地形起伏，仍可完整显示卫星影像。
    flat = args.dem is None
    if flat:
        if not (args.satellite or args.tiles):
            sys.exit("未提供 DEM 时必须同时给出 --satellite 或 --tiles（否则没有可显示的底图）")
        out_h = max(1, int(args.size * (bounds[3] - bounds[1]) / (bounds[2] - bounds[0])))
        norm = np.zeros((out_h, args.size), dtype=np.float32)
        dmin = dmax = 0.0
        dem_label = "none（无 DEM，平面贴图，不伪造高程）"
    else:
        dem_path = Path(args.dem)
        if not dem_path.exists():
            sys.exit("DEM 文件不存在：%s" % dem_path)
        arr, src_bounds, dmin, dmax = read_dem(
            dem_path, tuple(args.dem_bounds) if args.dem_bounds else None,
            args.dem_min, args.dem_max)
        grid, out_h = crop_to_bounds(arr, src_bounds, bounds, args.size)
        norm = np.clip((grid - dmin) / max(1e-6, dmax - dmin), 0, 1)
        dem_label = dem_path.name
    hm8 = (norm * 255).astype(np.uint8)
    Image.fromarray(hm8, mode="L").save(out / "prd_heightmap.png")
    Image.fromarray(make_relief(norm), mode="RGB").save(out / "prd_relief.png")

    texture = None
    if args.satellite_geotiff:
        p = Path(args.satellite_geotiff)
        if not p.exists():
            sys.exit("Web Mercator 影像不存在：%s" % p)
        im = crop_mercator_tif(p, bounds, args.size)
        im.save(out / "prd_satellite.png")
        texture = "prd_satellite.png"
    elif args.satellite:
        p = Path(args.satellite)
        if p.exists():
            im = Image.open(p).convert("RGB").resize((args.size, out_h), Image.LANCZOS)
            im.save(out / "prd_satellite.png")
            texture = "prd_satellite.png"
    elif args.tiles:
        im = mosaic_tiles(Path(args.tiles), args.zoom, bounds, args.size)
        if im is not None:
            im.save(out / "prd_satellite.png")
            texture = "prd_satellite.png"

    meta = {
        "bounds": {"west": bounds[0], "south": bounds[1], "east": bounds[2], "north": bounds[3]},
        "crs": "EPSG:4326",
        "dem": {"width": args.size, "height": out_h, "min_m": round(dmin, 2),
                "max_m": round(dmax, 2), "flat": flat, "source": dem_label},
        "heightmap": "prd_heightmap.png",
        "relief": "prd_relief.png",
        "texture": texture,
        "terrain_exag": args.terrain_exag,
        "source": args.source or ("卫星影像离线底图（无 DEM，平面）" if flat
                                  else "DEM: %s" % dem_label),
        "note": "离线生成，运行时不访问外网；卫星影像须来自合规来源并保留授权与来源标注",
    }
    (out / "prd_terrain.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print("输出目录 : %s" % out)
    print("高度图   : %d x %d，高程 %.1f ~ %.1f m%s" %
          (args.size, out_h, dmin, dmax, "（平面，无 DEM）" if flat else ""))
    print("晕渲底图 : prd_relief.png")
    print("卫星影像 : %s" % (texture or "未提供（前端将使用晕渲底图）"))
    print("元数据   : prd_terrain.json")
    print("完成后刷新 3D 雷达视图即可生效；删除 prd_terrain.json 可回退海岸线。")


if __name__ == "__main__":
    main()
