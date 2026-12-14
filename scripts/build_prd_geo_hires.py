#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""珠三角高分辨率 DEM 地形资源生成器（atc_datahub 3D 视图配套）。

用途
----
从开发机离线下载的高分辨率 DEM 生成 3D 视图直接读取的离线资源：
    aftn_web/static/geo/prd_heightmap.png   8bit 灰度高程
    aftn_web/static/geo/prd_relief.png     高程分级 + 山体晕渲底图
    aftn_web/static/geo/prd_terrain.json   地理配准元数据（含 grid_seg）

数据源（由 fetch 脚本从合规来源下载，运行时零外网请求）
----
    广东高程/广东省.tif.ovr   EPSG:4326 60m 金字塔，覆盖全省（基底）
    香港高程/香港特别行政区.TIF  EPSG:4326 30m，港澳局部增强
    澳门高程/澳门特别行政区.tif  EPSG:4326 30m，港澳局部增强

nodata(-999) 与异常低值(< -50m) 视为海面，填 0。港澳数据仅在有效像元覆盖基底。

依赖：Pillow + numpy（无需 rasterio / GDAL，适配本机受限环境；Linux 生产不运行本脚本）。

用法：
    python scripts/build_prd_geo_hires.py
    python scripts/build_prd_geo_hires.py --grid-seg 192   # 前端网格分段（性能/精度权衡）
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError as exc:  # pragma: no cover
    sys.exit("缺少依赖：%s\n请先执行 pip install Pillow numpy" % exc)

Image.MAX_IMAGE_PIXELS = None

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "aftn_web" / "static" / "geo"
DEM_DIR = ROOT / "map" / "data" / "DEM"

# 输出目标范围（经纬度，W/S/E/N）与 heightmap 宽度
DEFAULT_BOUNDS = (112.0, 21.5, 115.0, 23.5)
DEFAULT_SIZE = 4096

# 高程分级配色（与 build_prd_geo.py 保持一致）
STOPS = [0.00, 0.02, 0.15, 0.45, 0.75, 1.00]
COLORS = [
    (12, 32, 58), (20, 58, 86), (58, 100, 76),
    (120, 132, 92), (160, 148, 116), (225, 228, 232),
]

NODATA = -999
MIN_VALID = -50          # 低于此值视为异常（海域/填充伪值）


def read_tif(path: Path) -> np.ndarray:
    """读取单波段 GeoTIFF 为 int16 数组（Pillow 解码，适配 mode I/I;16S）。"""
    if not path.exists():
        sys.exit("DEM 文件不存在：%s" % path)
    im = Image.open(path)
    if im.mode not in ("I", "I;16", "I;16S", "L", "F"):
        sys.exit("不支持的 DEM mode=%s（%s）；本脚本仅处理单波段整型高程" % (im.mode, path))
    return np.asarray(im, dtype=np.int16)


def tif_georef(path: Path, fallback_tfw: Path | None = None):
    """返回 (origin_lon, origin_lat, px_size)。优先读同名 .tfw，否则用 fallback。"""
    tfw = None
    for cand in (path.with_suffix(".tfw"), path.with_suffix(".TFw"),
                 path.with_suffix(".tifw"), fallback_tfw):
        if cand and cand.exists():
            tfw = cand
            break
    if tfw:
        v = [float(x) for x in tfw.read_text(encoding="utf-8", errors="ignore").split()]
        if len(v) >= 6:
            return v[4], v[5], abs(v[0])
    sys.exit("DEM 缺少 .tfw 世界文件，无法确定配准：%s" % path)


def resample_with_mask(arr: np.ndarray, out_w: int, out_h: int):
    """双线性重采样， nodata 用 0 代替并同步生成有效掩膜，避免插值把 -999 扩散。"""
    valid = (arr != NODATA) & (arr >= MIN_VALID)
    a = np.where(valid, arr, 0).astype(np.float32)
    m = valid.astype(np.float32)
    ai = np.asarray(Image.fromarray(a, mode="F").resize((out_w, out_h), Image.BILINEAR)).copy()
    mi = np.asarray(Image.fromarray(m, mode="F").resize((out_w, out_h), Image.BILINEAR)).copy()
    return ai, mi


def place_dem(arr: np.ndarray, origin: tuple, px: float, bounds,
              out_w: int, out_h: int, out_px: float):
    """把一份 DEM 按地理配准放置到 out_w×out_h 输出网格，返回 (grid, mask) 或 (None, None)。

    输出网格左上角 = bounds 西北角，向右/向下每像素 out_px 度。
    源 DEM 的有效地理范围与其相交部分被双线性重采样到对应子窗口。
    """
    west, south, east, north = bounds
    h, w = arr.shape
    # 源 DEM 覆盖范围（地理）
    src_w, src_e = origin[0], origin[0] + w * px
    src_n, src_s = origin[1], origin[1] - h * px
    # 相交地理范围
    ix_w, ix_e = max(west, src_w), min(east, src_e)
    ix_n, ix_s = min(north, src_n), max(south, src_s)
    if ix_e <= ix_w or ix_n <= ix_s:
        return None, None
    # 输出网格中的子窗口像素坐标
    dx0 = int(round((ix_w - west) / out_px))
    dx1 = int(round((ix_e - west) / out_px))
    dy0 = int(round((north - ix_n) / out_px))
    dy1 = int(round((north - ix_s) / out_px))
    dx0, dy0 = max(0, dx0), max(0, dy0)
    dx1, dy1 = min(out_w, dx1), min(out_h, dy1)
    if dx1 <= dx0 or dy1 <= dy0:
        return None, None
    # 源图中对应的子窗口（按地理反算，多取 1 像素余量保证覆盖）
    sx0 = max(0, int(np.floor((ix_w - src_w) / px)) - 1)
    sx1 = min(w, int(np.ceil((ix_e - src_w) / px)) + 1)
    sy0 = max(0, int(np.floor((src_n - ix_n) / px)) - 1)
    sy1 = min(h, int(np.ceil((src_n - ix_s) / px)) + 1)
    if sx1 <= sx0 or sy1 <= sy0:
        return None, None
    g, m = resample_with_mask(arr[sy0:sy1, sx0:sx1], dx1 - dx0, dy1 - dy0)
    full_g = np.zeros((out_h, out_w), dtype=np.float32)
    full_m = np.zeros((out_h, out_w), dtype=np.float32)
    full_g[dy0:dy1, dx0:dx1] = g
    full_m[dy0:dy1, dx0:dx1] = m
    return full_g, full_m


def overlay(base: np.ndarray, base_mask: np.ndarray, grid: np.ndarray, mask: np.ndarray):
    """把 src 的有效像元叠加到 base（仅 mask>0.5 处覆盖，改变 base 与 mask）。"""
    if grid is None:
        return
    take = mask > 0.5
    base[take] = grid[take]
    base_mask[take] = 1.0


def make_relief(norm: np.ndarray) -> np.ndarray:
    """高程分级 + 西北向山体晕渲，返回 RGB uint8 数组。"""
    flat = norm.ravel()
    rgb = np.stack([np.interp(flat, STOPS, [c[i] for c in COLORS]) for i in range(3)], axis=1)
    rgb = rgb.reshape(norm.shape[0], norm.shape[1], 3)
    gy, gx = np.gradient(norm.astype(np.float32))
    nx, ny, nz = -gx * 6.0, gy * 6.0, np.ones_like(gx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = 0.60, -0.45, 0.66
    shade = np.clip((nx * lx + ny * ly + nz * lz) * inv, 0.35, 1.15)
    return np.clip(rgb * shade[:, :, None], 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description="生成珠三角高分辨率 DEM 地形资源")
    ap.add_argument("--bounds", nargs=4, type=float, default=list(DEFAULT_BOUNDS),
                    metavar=("W", "S", "E", "N"), help="输出经纬度范围")
    ap.add_argument("--size", type=int, default=DEFAULT_SIZE, help="heightmap 宽度（默认 4096）")
    ap.add_argument("--grid-seg", type=int, default=256, help="前端地形网格分段（默认 256）")
    ap.add_argument("--terrain-exag", type=float, default=3.0, help="地形高度放大倍数")
    ap.add_argument("--out", default=str(OUT_DIR), help="输出目录")
    args = ap.parse_args()

    bounds = tuple(args.bounds)
    west, south, east, north = bounds
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # 基底：广东 .ovr（60m）。.ovr 无独立 tfw，用主图 .tfw 原点 + 2×像素尺寸。
    ovr = DEM_DIR / "广东高程" / "广东省.tif.ovr"
    main_tif = DEM_DIR / "广东高程" / "广东省.tif"
    base_arr = read_tif(ovr)
    origin_main, _lat_main, px_main = tif_georef(main_tif)
    base_px = px_main * 2.0                     # ovr 是主图的 1/2 分辨率
    base_origin = (origin_main, _lat_main)      # ovr 与主图左上角相同
    out_w = args.size
    out_h = max(1, int(round(args.size * (north - south) / (east - west))))
    out_px = (east - west) / out_w              # 输出网格每像素度数
    grid, mask = place_dem(base_arr, base_origin, base_px, bounds, out_w, out_h, out_px)
    if grid is None:
        sys.exit("基底 DEM 与输出范围无交集")
    print("基底 DEM : %s  原点=%s  像素=%.6f°  输出=%dx%d" %
          (ovr.name, base_origin, base_px, out_w, out_h))

    # 局部增强：香港、澳门 30m，有效像元覆盖基底
    extras = [
        (DEM_DIR / "香港高程" / "香港特别行政区.TIF", None),
        (DEM_DIR / "澳门高程" / "澳门特别行政区.tif", None),
    ]
    sources = ["广东 DEM 金字塔 60m（全省基底）"]
    for tif, tfw in extras:
        if not tif.exists():
            print("跳过缺失 DEM：%s" % tif)
            continue
        arr = read_tif(tif)
        org = tif_georef(tif, tfw)
        g, m = place_dem(arr, (org[0], org[1]), org[2], bounds, out_w, out_h, out_px)
        overlay(grid, mask, g, m)
        sources.append("%s 30m（局部增强）" % tif.stem)
        print("增强 DEM : %s  原点=(%.6f,%.6f) 像素=%.6f° 覆盖像元=%d" %
              (tif.name, org[0], org[1], org[2],
               int((m > 0.5).sum()) if m is not None else 0))

    # 无效区（海域）填 0（海平面），计算真实高程范围
    grid = np.where(mask > 0.5, grid, 0).astype(np.float32)
    dmin = 0.0
    dmax = float(np.nanmax(grid))
    print("高程范围 : %.1f ~ %.1f m（海域填 0）" % (dmin, dmax))

    norm = np.clip((grid - dmin) / max(1e-6, dmax - dmin), 0, 1)
    hm8 = (norm * 255).astype(np.uint8)
    Image.fromarray(hm8, mode="L").save(out / "prd_heightmap.png")
    Image.fromarray(make_relief(norm), mode="RGB").save(out / "prd_relief.png")

    meta = {
        "bounds": {"west": west, "south": south, "east": east, "north": north},
        "crs": "EPSG:4326",
        "dem": {
            "width": out_w, "height": out_h,
            "min_m": round(dmin, 2), "max_m": round(dmax, 2),
            "flat": False, "source": "广东省.tif.ovr + 香港/澳门 30m",
        },
        "heightmap": "prd_heightmap.png",
        "relief": "prd_relief.png",
        "texture": "prd_satellite.png",
        "terrain_exag": args.terrain_exag,
        "grid_seg": args.grid_seg,
        "source": "DEM: " + "; ".join(sources) + "；海域 nodata 填 0；离线生成",
        "note": "离线生成，运行时不访问外网；卫星影像须来自合规来源并保留授权与来源标注",
    }
    (out / "prd_terrain.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("输出     : heightmap %dx%d, relief, prd_terrain.json (grid_seg=%d)" %
          (out_w, out_h, args.grid_seg))
    print("完成。刷新 3D 雷达视图生效；删除 prd_terrain.json 可回退海岸线。")


if __name__ == "__main__":
    main()
