# 广东省 + 港澳陆地海岸线数据（含海岛）

来源：`map/China.txt`（1:100 万中国地图，GP19 多边形块，共 938 块）
提取脚本：`scripts/extract_china_coast.py`（可重复构建）
取景框：lon 109.40~117.45，lat 19.90~25.65（广东全省 + 香港 + 澳门 + 全部海岛，含少量周边内陆）

## 文件清单

| 文件 | 说明 |
|---|---|
| `gd_hk_mo_land_texture.png` | **成品地面贴图** 4096×3152：陆地灰白填充(alpha 210) + 青色海岸线，海洋全透明 |
| `gd_hk_mo_land_mask.png` | 纯陆地掩膜（陆地不透明白色、海洋透明），可自行着色/当 alphaMap |
| `gd_hk_mo_land.geojson` | 矢量原始多边形（WGS84，已按取景框裁剪，含省界，234 块 / 10393 点） |
| `gd_hk_mo_land.json` | Web 精简格式 `{bounds, polys:[[[lon,lat],...]]}` |
| `gd_hk_mo_bounds.json` | 地理配准参数（取景框、米/度、平面尺寸、UV 说明） |

## 3D 轨迹图接入（three.js，替换现有 coastAdj 画布方案）

```js
// 世界坐标约定：原点 = 取景框中心
var B = {west:109.4, south:19.9, east:117.45, north:25.65};
var M_LON = 102640.62, M_LAT = 110574.0;
var extW   = (B.east - B.west) * M_LON;      // 826257 米
var ground = (B.north - B.south) * M_LAT;    // 635801 米
var lon0 = (B.west + B.east) / 2, lat0 = (B.south + B.north) / 2;
// 经纬度 → 世界坐标：x = (lon-lon0)*M_LON ; z = -(lat-lat0)*M_LAT

new THREE.TextureLoader().load('/static/geo/gd_hk_mo_land_texture.png', function(tex) {
  tex.anisotropy = 4;
  var land = new THREE.Mesh(
    new THREE.PlaneGeometry(extW, ground),
    new THREE.MeshBasicMaterial({map: tex, transparent: true, depthWrite: false}));
  land.rotation.x = -Math.PI / 2;
  land.position.y = 1.2;
  land.renderOrder = 2;
  scene.add(land);
});
```

要点：贴图第 0 行 = 北边界，`PlaneGeometry` 旋转 -90° 后 v=1 在 -z（北）方向，
直接可用，无需翻转。若想自己控制颜色，改用 `gd_hk_mo_land_mask.png` 作 `alphaMap`。

矢量方式（沿用现有"画进 canvas"管线）：`fetch('/static/geo/gd_hk_mo_land.json')`
取 `polys` 按 `[lon,lat]` 画填充即可；注意该 JSON 为原始多边形，含省界，
只想要"纯海岸线"请用贴图或掩膜。

## 重新生成 / 调整

```bash
python3 scripts/extract_china_coast.py                          # 默认 4096 宽
python3 scripts/extract_china_coast.py --width 8192             # 更高清
python3 scripts/extract_china_coast.py --bounds 113.3 21.9 114.6 22.8   # 自定义取景框（珠三角）
python3 scripts/extract_china_coast.py --fill "#d6dae0" --fill-alpha 210 --coast "#38bdf8"
```

依赖：Python3 + Pillow（栅格化）。数据源变化（China.txt 更新）后重跑即可幂等覆盖。
