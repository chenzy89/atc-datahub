#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""量化 z13 单张贴图相对已配准 z12 底图 (prd_satellite.png) 的平移偏移。

用灰度梯度图做 phase correlation + 局部 NCC 精修，输出：
  - 低分辨率像素偏移 dx/dy（dx>0 表示 z13 内容需向右/东移才能贴合 z12）
  - 换算成公里与纹理 UV offset（direct 可写入 prd_terrain.json）

用法：
    python scripts/calibrate_z13_offset.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
ROOT = Path(__file__).resolve().parent.parent
GEO = ROOT / "aftn_web" / "static" / "geo"
Z13 = GEO / "prd_z13_single.jpg"
Z12 = GEO / "prd_satellite.png"
SIZE = (1024, 683)
BOUNDS = (112.0, 21.5, 115.0, 23.5)


def load_gray(path: Path) -> np.ndarray:
    im = Image.open(path).convert("L").resize(SIZE, Image.LANCZOS)
    return np.asarray(im, dtype=np.float32)


def gradient(a: np.ndarray) -> np.ndarray:
    """ Sobel 近似：突出海岸线/道路，弱化云雾与大面积色块。 """
    gx = np.diff(a, axis=1, prepend=a[:, :1]) + np.diff(a, axis=1, append=a[:, -1:])
    gy = np.diff(a, axis=0, prepend=a[:1, :]) + np.diff(a, axis=0, append=a[-1:, :])
    g = np.hypot(gx, gy)
    return (g - g.mean()) / (g.std() + 1e-6)


def phase_shift(a: np.ndarray, b: np.ndarray):
    """返回 (dy, dx)，满足 a(y,x) ≈ b(y-dy, x-dx) / np.roll(b, (dy,dx))。"""
    fa = np.fft.rfft2(a)
    fb = np.fft.rfft2(b)
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-12
    corr = np.fft.irfft2(r, s=a.shape)
    py, px = np.unravel_index(np.argmax(corr), corr.shape)
    dy = py - a.shape[0] if py > a.shape[0] // 2 else py
    dx = px - a.shape[1] if px > a.shape[1] // 2 else px
    return int(dy), int(dx), float(corr[py, px])


def ncc(a: np.ndarray, b: np.ndarray, dy: int, dx: int) -> float:
    """只用重叠区算 Pearson 相关系数；dy/dx 同 phase_shift 约定。"""
    h, w = a.shape
    y0, y1 = max(0, dy), min(h, h + dy)
    x0, x1 = max(0, dx), min(w, w + dx)
    if y1 - y0 < 32 or x1 - x0 < 32:
        return -1.0
    aa = a[y0:y1, x0:x1]
    bb = b[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    aa = aa - aa.mean()
    bb = bb - bb.mean()
    den = np.sqrt((aa * aa).sum() * (bb * bb).sum())
    return float((aa * bb).sum() / den) if den > 0 else -1.0


def main():
    if not Z13.exists() or not Z12.exists():
        raise SystemExit("缺少 prd_z13_single.jpg 或 prd_satellite.png")

    a = gradient(load_gray(Z13))   # 待校准
    b = gradient(load_gray(Z12))   # 参考

    dy0, dx0, peak = phase_shift(a, b)
    print("phase correlation 粗估: dy=%d dx=%d peak=%.4f" % (dy0, dx0, peak))

    best = (-2.0, dy0, dx0)
    for dy in range(dy0 - 8, dy0 + 9):
        for dx in range(dx0 - 8, dx0 + 9):
            v = ncc(a, b, dy, dx)
            if v > best[0]:
                best = (v, dy, dx)
    score, dy, dx = best

    lat_c = (BOUNDS[1] + BOUNDS[3]) / 2
    span_e_w = (BOUNDS[2] - BOUNDS[0]) * 111320 * math.cos(math.radians(lat_c))
    span_n_s = (BOUNDS[3] - BOUNDS[1]) * 110540
    east_km = dx * span_e_w / SIZE[0] / 1000
    north_km = dy * span_n_s / SIZE[1] / 1000

    print("NCC 精修最佳: dy=%d dx=%d score=%.4f" % (dy, dx, score))
    print("换算: 东移 %.3f km, 北移 %.3f km" % (east_km, north_km))
    print("建议 prd_terrain.json: texture_offset_km = {east: %.3f, north: %.3f}" % (east_km, north_km))
    print("建议 UV offset: u=%.6f v=%.6f" % (-east_km * 1000 / span_e_w, -north_km * 1000 / span_n_s))

    out = GEO.parent.parent.parent / "data" / "z13_offset_calibration.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "reference": "prd_satellite.png",
        "target": "prd_z13_single.jpg",
        "lowres_size": list(SIZE),
        "dy_px": dy, "dx_px": dx,
        "east_km": round(east_km, 3), "north_km": round(north_km, 3),
        "ncc": round(score, 4),
        "uv_offset_u": round(-east_km * 1000 / span_e_w, 6),
        "uv_offset_v": round(-north_km * 1000 / span_n_s, 6),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("结果写入:", out)


if __name__ == "__main__":
    main()
