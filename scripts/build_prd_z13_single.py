#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 Level13 源影像生成一张可贴到 3D 地形上的单张底图。

说明
----
z13 源 TIFF 裁切到目标区后约 17476×12612，宽度超过 WebGL 常见的
16384 纹理上限，不能原样上传。默认把宽度缩到 12288（仍远细于现有
4096 宽 prd_satellite.png），关闭 mipmap 后单视图 RGBA 显存约 436MB。
如核显卡顿，可把 --width 改为 8192 重新生成并覆盖同名文件。

输出与现有 prd_satellite.png 使用同一 WGS84 经纬度线性配准，无需 GCJ 纠偏。

用法
----
    python scripts/build_prd_z13_single.py
    python scripts/build_prd_z13_single.py --width 8192
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # z13 TIFF 超过 Pillow 默认解压炸弹阈值

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BOUNDS = (112.0, 21.5, 115.0, 23.5)  # west, south, east, north
MERC = 20037508.34


def ll2m(lon: float, lat: float):
    """WGS84 经纬度 -> Web Mercator 米。"""
    x = lon / 180.0 * MERC
    y = math.log(math.tan((90.0 + lat) * math.pi / 360.0)) / math.pi * MERC
    return x, y


def read_tfw(path: Path):
    """返回 (像素宽, 左上角墨卡托 X, 左上角墨卡托 Y)。"""
    v = [float(x) for x in path.read_text().split()]
    if len(v) < 6:
        sys.exit("tfw 格式错误：%s" % path)
    return v[0], v[4], v[5]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", type=int, default=13, choices=(13,))
    ap.add_argument("--bounds", nargs=4, type=float, default=list(DEFAULT_BOUNDS))
    ap.add_argument("--width", type=int, default=12288, help="输出贴图宽度（必须 <= 16384，默认 12288）")
    ap.add_argument("--quality", type=int, default=92, help="JPEG 质量（默认 92）")
    ap.add_argument("--out", default=None, help="输出文件名（默认 prd_z13_single.jpg）")
    args = ap.parse_args()

    if args.width > 16384:
        sys.exit("--width 不能超过 16384（WebGL MAX_TEXTURE_SIZE 上限）")

    west, south, east, north = args.bounds
    src_dir = ROOT / "map" / "data" / "矩形区域" / ("Level%d" % args.level)
    tif = src_dir / "矩形区域.tif"
    tfw = src_dir / "矩形区域.tfw"
    if not tif.exists() or not tfw.exists():
        sys.exit("缺少源数据：%s / %s" % (tif, tfw))

    out_path = ROOT / "aftn_web" / "static" / "geo" / (args.out or "prd_z13_single.jpg")
    meta_path = out_path.with_suffix(".json")

    t0 = time.time()
    a, e, f = read_tfw(tfw)
    im = Image.open(tif).convert("RGB")
    iw, ih = im.size
    print("源影像   : Level%d %dx%d (%.1f MB), 像素 %.3fm" % (
        args.level, iw, ih, tif.stat().st_size / 1048576, a))

    # 源 bbox（墨卡托米 -> 经纬度），确认覆盖目标区
    def m2ll(x, y):
        return x / MERC * 180.0, math.degrees(2 * math.atan(math.exp(y / 6378137.0)) - math.pi / 2)

    nw = m2ll(e, f)
    se = m2ll(e + iw * a, f - ih * a)
    print("源范围   : %.4f~%.4fE / %.4f~%.4fN" % (nw[0], se[0], se[1], nw[1]))
    print("目标区   : %.2f~%.2fE / %.2f~%.2fN" % (west, east, south, north))
    if not (nw[0] <= west and se[0] >= east and se[1] <= south and nw[1] >= north):
        sys.exit("源影像未完整覆盖目标区，请检查 --bounds")

    mx_w, my_n = ll2m(west, north)
    mx_e, my_s = ll2m(east, south)
    px0 = max(0, int(math.floor((mx_w - e) / a)))
    px1 = min(iw, int(math.ceil((mx_e - e) / a)))
    py0 = max(0, int(math.floor((f - my_n) / a)))
    py1 = min(ih, int(math.ceil((f - my_s) / a)))
    if px1 <= px0 or py1 <= py0:
        sys.exit("目标区裁切结果为空")

    crop_w, crop_h = px1 - px0, py1 - py0
    out_w = int(args.width)
    out_h = max(2, int(round(crop_h * out_w / crop_w)))
    print("裁切像素 : (%d,%d)-(%d,%d) = %dx%d" % (px0, py0, px1, py1, crop_w, crop_h))
    print("输出贴图 : %dx%d" % (out_w, out_h))
    print("显存估算 : %.0f MB/视图（RGBA，未计 mipmap；关闭 mipmap 后两套视图约 %.0f MB）" % (
        out_w * out_h * 4 / 1048576, out_w * out_h * 8 / 1048576))

    crop = im.crop((px0, py0, px1, py1))
    if crop.size != (out_w, out_h):
        crop = crop.resize((out_w, out_h), Image.LANCZOS)
    crop.save(out_path, "JPEG", quality=args.quality, optimize=True, progressive=True)

    # 目标区实际经纬度跨度下，每像素大致地面分辨率（取中心纬度）
    mid_lat = (south + north) / 2.0
    mx0, _ = ll2m(west, mid_lat)
    mx1, _ = ll2m(east, mid_lat)
    my0, _ = ll2m(west, south)
    _, my1 = ll2m(west, north)
    res_x = (mx1 - mx0) / out_w
    res_y = (my1 - my0) / out_h

    meta = {
        "zoom": args.level,
        "mode": "single_texture",
        "bounds": {"west": west, "south": south, "east": east, "north": north},
        "source_pixels": [crop_w, crop_h],
        "output_pixels": [out_w, out_h],
        "source_resolution_m": round(a, 3),
        "output_resolution_m": round((res_x + res_y) / 2, 3),
        "crop_box": [px0, py0, px1, py1],
        "quality": args.quality,
        "crs": "WGS84 经纬度线性（与 prd_satellite.png 一致，无需 GCJ 纠偏）",
        "note": "单张贴图试验版；原 z13 宽 17476 超过 16384 纹理上限，故按宽度缩放。"
                "影像版权归原服务方，内部开发/测试用途，生产部署请替换为授权数据后重新生成。",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sha256": sha256(out_path),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print("完成   : %s (%.1f MB)" % (out_path, out_path.stat().st_size / 1048576))
    print("元数据 : %s" % meta_path)
    print("耗时   : %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
