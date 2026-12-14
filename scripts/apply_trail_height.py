#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 trails/*.kml 的 GPS 实测海拔校正 3D 地形高程（prd_heightmap.png）。

背景
----
3D 地形的高度来自 60m/30m DEM，山脊尖顶被网格平滑，实测徒步轨迹 GPS 海拔在
山顶普遍高出 DEM 10~25m。本脚本把 GPS 点当作控制点，计算残差（GPS-DEM），
栅格化 + 高斯平滑后叠加到 DEM，使轨迹经过的山体更贴近实测。

设计要点
--------
* 不重跑 build_prd_geo_hires.py：那会把 prd_terrain.json 的 texture 重置为 z12，
  丢失 z13 单张贴图 / 轻量开关 / 校准偏移等配置。本脚本只改 heightmap/relief 并
  在 meta 里追加 correction 说明，其余字段原样保留。
* 幂等：首次把原始 heightmap/relief 备份到 static/geo/_backup_pretrail/，
  之后每次都从备份重算，重复运行不会叠加校正；新增轨迹后重跑即可纳入。
* 局部：每个轨迹只在其 bbox 外扩 3σ 的窗口内平滑叠加，不扰动无关区域。
* 保守：残差裁剪到 ±max_resid（默认 60m），剔除 GPS 跳点；海域保持 0 不动。

依赖：Pillow + numpy（Linux 生产不运行本脚本）。

用法：
    python scripts/apply_trail_height.py --dry-run          # 只报告，不写文件
    python scripts/apply_trail_height.py                    # 实际应用
    python scripts/apply_trail_height.py --sigma-px 3 --alpha 0.8
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None

ROOT = Path(__file__).resolve().parent.parent
GEO = ROOT / "aftn_web" / "static" / "geo"
TRAILS = ROOT / "trails"
BACKUP = GEO / "_backup_pretrail"
META_PATH = GEO / "prd_terrain.json"
HM_PATH = GEO / "prd_heightmap.png"
RELIEF_PATH = GEO / "prd_relief.png"

STOPS = [0.00, 0.02, 0.15, 0.45, 0.75, 1.00]
COLORS = [
    (12, 32, 58), (20, 58, 86), (58, 100, 76),
    (120, 132, 92), (160, 148, 116), (225, 228, 232),
]


def read_kml(path: Path):
    """返回 [(lon, lat, alt), ...]。解析所有 <coordinates>，空格分隔的 lon,lat,alt。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    pts = []
    for block in re.findall(r"<coordinates>(.*?)</coordinates>", text, re.S):
        for tok in block.split():
            p = tok.split(",")
            if len(p) < 3:
                continue
            try:
                pts.append((float(p[0]), float(p[1]), float(p[2])))
            except ValueError:
                pass
    return pts


def sample_bilinear(grid: np.ndarray, fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    """双线性采样。grid 为 float32 [H,W]，fx/fy 为像素浮点坐标（同形状）。"""
    h, w = grid.shape
    x0 = np.clip(np.floor(fx).astype(np.int32), 0, w - 2)
    y0 = np.clip(np.floor(fy).astype(np.int32), 0, h - 2)
    tx = np.clip(fx - x0, 0, 1).astype(np.float32)
    ty = np.clip(fy - y0, 0, 1).astype(np.float32)
    return (grid[y0, x0] * (1 - tx) * (1 - ty) + grid[y0, x0 + 1] * tx * (1 - ty) +
            grid[y0 + 1, x0] * (1 - tx) * ty + grid[y0 + 1, x0 + 1] * tx * ty)


def gauss_blur(a: np.ndarray, sigma: float) -> np.ndarray:
    """可分离高斯卷积（镜像边界），sigma 单位为像素。"""
    r = max(1, int(np.ceil(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    p = np.pad(a, ((r, r), (r, r)), mode="edge")
    h, w = a.shape
    tmp = np.zeros_like(a)
    for i in range(2 * r + 1):
        tmp += k[i] * p[i:i + h, r:r + w]
    q = np.pad(tmp, ((0, 0), (r, r)), mode="edge")
    out = np.zeros_like(a)
    for i in range(2 * r + 1):
        out += k[i] * q[:, i:i + w]
    return out


def make_relief(norm: np.ndarray) -> np.ndarray:
    flat = norm.ravel()
    rgb = np.stack([np.interp(flat, STOPS, [c[i] for c in COLORS]) for i in range(3)], axis=1)
    rgb = rgb.reshape(norm.shape[0], norm.shape[1], 3)
    gy, gx = np.gradient(norm.astype(np.float32))
    nx, ny, nz = -gx * 6.0, gy * 6.0, np.ones_like(gx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    lx, ly, lz = 0.60, -0.45, 0.66
    shade = np.clip((nx * lx + ny * ly + nz * lz) * inv, 0.35, 1.15)
    return np.clip(rgb * shade[:, :, None], 0, 255).astype(np.uint8)


def ensure_backup():
    """首次运行备份原始资源；返回应当作为校正基线的文件路径。"""
    BACKUP.mkdir(parents=True, exist_ok=True)
    base_hm = BACKUP / "prd_heightmap_original.png"
    base_relief = BACKUP / "prd_relief_original.png"
    if not base_hm.exists():
        shutil.copy2(HM_PATH, base_hm)
        print("备份原始 heightmap -> %s" % base_hm)
    if not base_relief.exists():
        shutil.copy2(RELIEF_PATH, base_relief)
    return base_hm, base_relief


def main():
    ap = argparse.ArgumentParser(description="用 KML 实测海拔校正 3D 地形高程")
    ap.add_argument("--sigma-px", type=float, default=2.0,
                    help="残差平滑半径（像素，默认 2.0 ≈ 150m；输出网格约 75m/px）")
    ap.add_argument("--alpha", type=float, default=1.0,
                    help="校正强度 0~1（默认 1.0 完全采信 GPS）")
    ap.add_argument("--max-resid", type=float, default=60.0,
                    help="单残差裁剪阈值米（默认 60，剔除 GPS 跳点）")
    ap.add_argument("--grid-seg", type=int, default=None,
                    help="同时设置前端网格分段（如 768/1024）。注意：grid_seg=256 时"
                         "顶点间距约 1.2km，校正效果会被粗网格跳过，建议 >=768")
    ap.add_argument("--dry-run", action="store_true", help="只报告统计，不写文件")
    args = ap.parse_args()

    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    b, dm = meta["bounds"], meta["dem"]
    west, south, east, north = b["west"], b["south"], b["east"], b["north"]
    dmin, dmax = float(dm["min_m"]), float(dm["max_m"])
    base_hm, base_relief = ensure_backup()

    hm8 = np.asarray(Image.open(base_hm), dtype=np.uint8)
    H, W = hm8.shape
    assert (W, H) == (int(dm["width"]), int(dm["height"])), "heightmap 尺寸与 meta 不符"
    dem = hm8.astype(np.float32) / 255.0 * (dmax - dmin) + dmin

    def to_px(lons, lats):
        fx = (lons - west) / (east - west) * (W - 1)
        fy = (north - lats) / (north - south) * (H - 1)
        return fx, fy

    files = sorted(TRAILS.glob("*.kml"))
    if not files:
        sys.exit("trails 目录没有 .kml 文件")

    corr_sum = np.zeros((H, W), dtype=np.float32)
    w_sum = np.zeros((H, W), dtype=np.float32)
    report = []
    before_all, after_all = [], []

    for f in files:
        pts = read_kml(f)
        if not pts:
            continue
        arr = np.asarray(pts, dtype=np.float64)
        lons, lats, alts = arr[:, 0], arr[:, 1], arr[:, 2]
        fx, fy = to_px(lons, lats)
        dem_v = sample_bilinear(dem, fx, fy)
        resid = np.clip(alts - dem_v, -args.max_resid, args.max_resid).astype(np.float32)
        before_all.append(alts - dem_v)

        # 双线性栅格化残差与权重到 heightmap 网格
        rs = np.zeros((H, W), dtype=np.float32)
        cs = np.zeros((H, W), dtype=np.float32)
        x0 = np.clip(np.floor(fx).astype(np.int32), 0, W - 2)
        y0 = np.clip(np.floor(fy).astype(np.int32), 0, H - 2)
        tx = (fx - x0).astype(np.float32)
        ty = (fy - y0).astype(np.float32)
        for dx, dy, wgt in ((0, 0, (1 - tx) * (1 - ty)), (1, 0, tx * (1 - ty)),
                            (0, 1, (1 - tx) * ty), (1, 1, tx * ty)):
            np.add.at(rs, (y0 + dy, x0 + dx), resid * wgt)
            np.add.at(cs, (y0 + dy, x0 + dx), wgt)

        # 仅在轨迹 bbox 外扩 3σ 的窗口内平滑叠加
        pad = int(np.ceil(3 * args.sigma_px)) + 2
        wx0, wx1 = max(0, int(x0.min()) - pad), min(W, int(x0.max()) + pad + 2)
        wy0, wy1 = max(0, int(y0.min()) - pad), min(H, int(y0.max()) + pad + 2)
        brs = gauss_blur(rs[wy0:wy1, wx0:wx1], args.sigma_px)
        bcs = gauss_blur(cs[wy0:wy1, wx0:wx1], args.sigma_px)
        smooth = np.where(bcs > 0.05, brs / np.maximum(bcs, 1e-6), 0).astype(np.float32)
        wt = (1 - np.exp(-bcs)).astype(np.float32)
        corr_sum[wy0:wy1, wx0:wx1] += args.alpha * smooth * wt
        w_sum[wy0:wy1, wx0:wx1] += wt

        report.append((f.name, len(pts), float(np.median(resid)),
                       float(resid.std()), (wx1 - wx0, wy1 - wy0)))

    corr = np.where(w_sum > 1e-6, corr_sum / np.maximum(w_sum, 1e-6), 0).astype(np.float32)
    new_dem = np.clip(dem + corr, 0, dmax).astype(np.float32)

    # 校正后重新采样全部 GPS 点，验证残差改善
    for f in files:
        pts = read_kml(f)
        if not pts:
            continue
        arr = np.asarray(pts, dtype=np.float64)
        fx, fy = to_px(arr[:, 0], arr[:, 1])
        after_all.append(arr[:, 2] - sample_bilinear(new_dem, fx, fy))

    before = np.concatenate(before_all)
    after = np.concatenate(after_all)

    print("\n=== 逐轨迹残差（GPS-DEM，裁剪前统计）===")
    for name, n, med, std, win in report:
        print("  %-22s n=%4d  med=%7.1fm  std=%6.1fm  窗口=%dx%d" %
              (name, n, med, std, win[0], win[1]))
    print("\n=== 全体 %d 点校正前后 ===" % len(before))
    print("  校正前: mean %7.2f  med %7.2f  std %6.2f  |r|>20m %5d (%.1f%%)" %
          (before.mean(), np.median(before), before.std(),
           (np.abs(before) > 20).sum(), 100 * (np.abs(before) > 20).mean()))
    print("  校正后: mean %7.2f  med %7.2f  std %6.2f  |r|>20m %5d (%.1f%%)" %
          (after.mean(), np.median(after), after.std(),
           (np.abs(after) > 20).sum(), 100 * (np.abs(after) > 20).mean()))
    print("  高程变化范围: %.1f ~ %.1f m；变化像素 %d (%.2f%%)" %
          (corr.min(), corr.max(), (np.abs(corr) > 0.5).sum(),
           100 * (np.abs(corr) > 0.5).mean()))

    if args.dry_run:
        print("\n[dry-run] 未写文件")
        return

    norm = np.clip((new_dem - dmin) / max(1e-6, dmax - dmin), 0, 1)
    out_hm = (norm * 255).astype(np.uint8)
    Image.fromarray(out_hm, mode="L").save(HM_PATH)
    Image.fromarray(make_relief(norm), mode="RGB").save(RELIEF_PATH)

    prev = dm.get("correction")
    src = str(dm.get("source", ""))
    if "KML 实测高程校正" not in src:
        dm["source"] = src + " + KML 实测高程校正"
    if args.grid_seg:
        old_seg = meta.get("grid_seg")
        meta["grid_seg"] = args.grid_seg
        print("网格分段 grid_seg: %s -> %d" % (old_seg, args.grid_seg))
    dm["correction"] = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "method": "GPS 轨迹残差(IDW/高斯平滑)叠加到 DEM，仅轨迹周边生效",
        "sigma_px": args.sigma_px, "alpha": args.alpha, "max_resid_m": args.max_resid,
        "trails": [r[0] for r in report], "points": int(len(before)),
        "resid_std_before_m": round(float(before.std()), 2),
        "resid_std_after_m": round(float(after.std()), 2),
        "baseline": "_backup_pretrail/prd_heightmap_original.png",
        "previous": ({"date": prev.get("date"),
                      "resid_std_after_m": prev.get("resid_std_after_m")} if prev else None),
    }
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n已写入: %s, %s, %s" % (HM_PATH.name, RELIEF_PATH.name, META_PATH.name))
    print("刷新 3D 雷达视图生效（强制刷新缓存）。运行本脚本可随时重算/纳入新轨迹。")


if __name__ == "__main__":
    main()
