#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从 map/China.txt（1:100 万中国地图，GP19 多边形块）中提取
「广东省 + 香港 + 澳门（含海岛）」陆地轮廓，产出：

  1. gd_hk_mo_land.geojson      矢量原始多边形（WGS84，已按取景框裁剪）
  2. gd_hk_mo_land.json         Web 精简格式 {bounds, polys:[[[lon,lat],...]]}
  3. gd_hk_mo_land_mask.png     纯 alpha 陆地掩膜（陆地=不透明，海=透明）
  4. gd_hk_mo_land_texture.png  成品贴图：陆地填充 + 只描真实海岸线（不含省界）
  5. gd_hk_mo_bounds.json       地理配准参数（贴图 ↔ 经纬度 ↔ 米）

数据格式（map/China.txt）：
  GP19<TAB>名称<TAB>0<TAB>0<TAB>点数<TAB>1     ← 一个多边形块的块头
  GPP <TAB>dd,mm,ss.ssN<TAB>ddd,mm,ss.ssE<TAB>序号
  文件共 938 个块：Nation0..Nation936 + XinJiang/Jilin/LiaoNing（省界按 1:100 万）。

用法：
  python3 scripts/extract_china_coast.py                # 默认取景框
  python3 scripts/extract_china_coast.py --width 8192   # 指定贴图宽度
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MAP_FILE = BASE_DIR / "map" / "China.txt"
OUT_DIR = BASE_DIR / "aftn_web" / "static" / "geo"

# 取景框：广东全省 + 港澳 + 全部海岛，四周留一点余量
DEFAULT_BOUNDS = (109.40, 19.90, 117.45, 25.65)   # west, south, east, north

LON0_REF = 22.8          # 贴图等距圆柱投影的参考纬度（用于米/度换算）


# ── 解析 ────────────────────────────────────────────────────
def dms_to_dec(s: str) -> float:
    """'113,32,45.6E' -> 113.546000"""
    s = s.strip().upper().replace("\ufeff", "")
    hemi, body = s[-1], s[:-1]
    d, m, sec = body.split(",")
    v = int(d) + int(m) / 60.0 + float(sec) / 3600.0
    return -v if hemi in ("S", "W") else v


def parse_china(path: Path):
    """返回 [(name, [(lon,lat), ...]), ...]"""
    blocks, cur = [], None
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            p = line.split("\t")
            tag = p[0]
            if tag.startswith("GP") and tag != "GPP":
                cur = {"name": p[1] if len(p) > 1 else "", "pts": []}
                blocks.append(cur)
            elif tag == "GPP" and cur is not None:
                cur["pts"].append((dms_to_dec(p[2]), dms_to_dec(p[1])))   # (lon, lat)
    return [(b["name"], b["pts"]) for b in blocks if len(b["pts"]) >= 3]


# ── 几何 ────────────────────────────────────────────────────
def clip_bbox(pts, bounds):
    """Sutherland–Hodgman：把多边形裁到矩形取景框内（矩形是凸的，算法成立）。"""
    w, s, e, n = bounds
    out = list(pts)
    for axis, val, keep_greater in ((0, w, True), (0, e, False), (1, s, True), (1, n, False)):
        if not out:
            return []
        src, out = out, []
        prev = src[-1]
        for cur in src:
            pv, cv = prev[axis], cur[axis]
            pin = pv >= val if keep_greater else pv <= val
            cin = cv >= val if keep_greater else cv <= val
            if cin:
                if not pin:                       # 由外入内：插入交点
                    t = (val - pv) / (cv - pv)
                    out.append((prev[0] + t * (cur[0] - prev[0]),
                                prev[1] + t * (cur[1] - prev[1])))
                out.append(cur)
            elif pin:                             # 由内出外：插入交点
                t = (val - pv) / (cv - pv)
                out.append((prev[0] + t * (cur[0] - prev[0]),
                            prev[1] + t * (cur[1] - prev[1])))
            prev = cur
    return out if len(out) >= 3 else []


def area_km2(pts, lat_ref):
    """以质心为原点的鞋带公式（避免大坐标导致的精度损失）。"""
    if len(pts) < 3:
        return 0.0
    kx = 111.320 * math.cos(math.radians(lat_ref))
    ky = 110.574
    ring = pts + [pts[0]]
    x0 = sum(p[0] for p in pts) / len(pts)
    y0 = sum(p[1] for p in pts) / len(pts)
    s = 0.0
    for i in range(len(ring) - 1):
        x1, y1 = (ring[i][0] - x0) * kx, (ring[i][1] - y0) * ky
        x2, y2 = (ring[i + 1][0] - x0) * kx, (ring[i + 1][1] - y0) * ky
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


# ── 栅格化（掩膜 + 海岸线）───────────────────────────────────
def render_mask(polys, bounds, width, ss=2, height=None):
    """把多边形栅格化成 8bit 掩膜，超采样 ss 倍后 Lanczos 缩小，边缘平滑。"""
    from PIL import Image, ImageDraw

    w, s, e, n = bounds
    latm = (s + n) / 2.0
    ratio = (bounds[3] - bounds[1]) * 110.574 / ((bounds[2] - bounds[0]) * 111.320 * math.cos(math.radians(latm)))
    W, H = width * ss, int(round(width * ss * ratio))
    img = Image.new("L", (W, H), 0)
    drw = ImageDraw.Draw(img)
    sx = W / (e - w)
    sy = H / (n - s)

    def to_px(pt):
        return ((pt[0] - w) * sx, (n - pt[1]) * sy)      # 行 0 = 最北

    for ring in polys:
        drw.polygon([to_px(p) for p in ring], fill=255)

    if ss > 1:
        img = img.resize((width, int(round(width * ratio))), Image.LANCZOS)
    return img


def mask_to_coastline(mask, thick=2):
    """掩膜 -> 海岸线（仅陆地与海洋的交界，不含多边形内部界线）。"""
    import numpy as np
    from PIL import Image

    a = (np.asarray(mask) > 127)
    pad = np.zeros((a.shape[0] + 2, a.shape[1] + 2), dtype=bool)
    pad[1:-1, 1:-1] = a
    edge = a & ~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:])
    for _ in range(max(0, thick - 1)):                    # 膨胀到指定粗细
        p = np.zeros((edge.shape[0] + 2, edge.shape[1] + 2), dtype=bool)
        p[1:-1, 1:-1] = edge
        edge = (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:] | edge)
    return Image.fromarray((edge * 255).astype(np.uint8), "L")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=4096, help="贴图宽度（像素）")
    ap.add_argument("--bounds", type=float, nargs=4, default=None,
                    metavar=("W", "S", "E", "N"))
    ap.add_argument("--fill", default="#d6dae0", help="陆地填充色（与 3D 页现有灰白陆地一致）")
    ap.add_argument("--fill-alpha", type=int, default=210, help="陆地填充透明度 0-255（210≈0.82，同 3D 页）")
    ap.add_argument("--coast", default="#38bdf8", help="海岸线颜色（与 3D 页岸线青色一致）")
    args = ap.parse_args()

    bounds = tuple(args.bounds) if args.bounds else DEFAULT_BOUNDS
    w, s, e, n = bounds

    print("[1/5] 解析 %s ..." % MAP_FILE.name)
    blocks = parse_china(MAP_FILE)
    print("      共 %d 个多边形块" % len(blocks))

    picked, total_pts = [], 0
    for name, pts in blocks:
        lons = [p[0] for p in pts]
        lats = [p[1] for p in pts]
        if max(lons) < w or min(lons) > e or max(lats) < s or min(lats) > n:
            continue
        ring = clip_bbox(pts, bounds)
        if len(ring) >= 3:
            picked.append((name, ring))
            total_pts += len(ring)
    print("      落入取景框 %d 块 / %d 点（裁剪后）" % (len(picked), total_pts))
    if not picked:
        raise SystemExit("[x] 没有多边形落入取景框")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # ① GeoJSON
    feats = []
    for name, ring in picked:
        feats.append({
            "type": "Feature",
            "properties": {"name": name, "points": len(ring),
                           "area_km2": round(area_km2(ring, (s + n) / 2), 2)},
            "geometry": {"type": "Polygon",
                         "coordinates": [[[round(x, 6), round(y, 6)] for x, y in ring + [ring[0]]]]},
        })
    gj = {"type": "FeatureCollection",
          "name": "gd_hk_mo_land",
          "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
          "source": "atc_datahub/map/China.txt (GP19 blocks, 1:1000000)",
          "bounds": list(bounds),
          "features": feats}
    (OUT_DIR / "gd_hk_mo_land.geojson").write_text(
        json.dumps(gj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ② Web 精简格式
    web = {"bounds": list(bounds),
           "polys": [[[round(x, 6), round(y, 6)] for x, y in ring] for _, ring in picked]}
    (OUT_DIR / "gd_hk_mo_land.json").write_text(
        json.dumps(web, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # ③ 掩膜 + ④ 成品贴图
    print("[2/5] 栅格化掩膜（%d px 宽）..." % args.width)
    mask = render_mask([r for _, r in picked], bounds, args.width)
    mask.save(OUT_DIR / "gd_hk_mo_land_mask.png", optimize=True)

    print("[3/5] 提取海岸线并合成贴图 ...")
    coast = mask_to_coastline(mask, thick=max(1, args.width // 2048))

    from PIL import Image
    fill_rgb = tuple(int(args.fill[i:i + 2], 16) for i in (1, 3, 5)) + (max(0, min(255, args.fill_alpha)),)
    coast_rgb = tuple(int(args.coast[i:i + 2], 16) for i in (1, 3, 5))

    tex = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    land_layer = Image.new("RGBA", mask.size, fill_rgb)
    tex.paste(land_layer, (0, 0), mask)                       # 陆地填充（alpha=mask）
    coast_layer = Image.new("RGBA", mask.size, coast_rgb + (255,))
    tex.paste(coast_layer, (0, 0), coast)                     # 海岸线叠在上面
    tex.save(OUT_DIR / "gd_hk_mo_land_texture.png", optimize=True)

    # ⑤ 地理配准参数
    m_lon = 111.320 * math.cos(math.radians((s + n) / 2)) * 1000.0
    m_lat = 110.574 * 1000.0
    meta = {
        "source": "atc_datahub/map/China.txt",
        "crs": "EPSG:4326",
        "bounds": {"west": w, "south": s, "east": e, "north": n},
        "size": {"width": tex.size[0], "height": tex.size[1]},
        "meters_per_degree": {"lon": round(m_lon, 2), "lat": round(m_lat, 2)},
        "plane_meters": {"width": round((e - w) * m_lon, 1), "height": round((n - s) * m_lat, 1)},
        "uv": {"u_min": 0.0, "u_max": 1.0, "v_min": 0.0, "v_max": 1.0,
               "note": "图片第 0 行 = 北边界；three.js PlaneGeometry 的 v=1 在顶部，需 v = 1 - (lat-s)/(n-s)"},
        "polygons": len(picked),
        "points": total_pts,
    }
    (OUT_DIR / "gd_hk_mo_bounds.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[4/5] 输出：")
    for f in sorted(OUT_DIR.glob("gd_hk_mo_*")):
        print("      %-28s %8.1f KB" % (f.name, f.stat().st_size / 1024))
    print("[5/5] 取景框 lon %.2f~%.2f, lat %.2f~%.2f, 贴图 %dx%d"
          % (w, e, s, n, tex.size[0], tex.size[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
