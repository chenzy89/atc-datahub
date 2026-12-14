"""统一路径解析模块 — 解决跨平台（Linux/Windows）硬编码路径问题

路径优先级（从高到低）：
1. config.json 的 "paths" 配置节（通过 configure() 注入，可覆盖任意子路径）
2. 环境变量 ATC_DATAHUB_ROOT（指定项目根目录）
3. 自动探测：本项目 aftn_web 包的上一级目录（即 config.json 所在的项目根）
   —— 项目整体拷贝到 Windows 任意位置后无需任何配置即可工作。

用法：
    from . import paths
    map_dir = paths.map_dir()
    fdr_json = paths.config_dir() / "FDRG.json"
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aftn_web.paths")

# ---------------------------------------------------------------
# 包自身位置：aftn_web/paths.py → 上一级即项目根（config.json 所在处）
# ---------------------------------------------------------------
_PACKAGE_DIR = Path(__file__).resolve().parent
_AUTO_ROOT = _PACKAGE_DIR.parent

# configure() 注入的 paths 配置节（None 表示未配置）
_paths_cfg: Optional[dict] = None

# 解析结果缓存
_cached: dict[str, Path] = {}


def configure(paths_cfg: dict | None) -> None:
    """由 config.load_config() 调用，注入 config.json 的 "paths" 配置节"""
    global _paths_cfg, _cached
    _paths_cfg = dict(paths_cfg) if isinstance(paths_cfg, dict) else None
    _cached = {}  # 配置变更后清空缓存
    if _paths_cfg:
        logger.info("paths 配置节已加载: %s", _paths_cfg)


def _resolve(key: str, default_rel: str) -> Path:
    """按优先级解析某个子路径，结果缓存"""
    if key in _cached:
        return _cached[key]

    p: Path | None = None
    # 1) config.json paths 节
    if _paths_cfg and _paths_cfg.get(key):
        p = Path(str(_paths_cfg[key])).expanduser()
        if not p.is_absolute():
            p = project_root() / p
    # 2) 默认：项目根 + 相对路径
    if p is None:
        p = project_root() / default_rel

    p = Path(p)
    _cached[key] = p
    return p


def project_root() -> Path:
    """项目根目录（config.json 所在目录）"""
    if "project_root" in _cached:
        return _cached["project_root"]

    p: Path | None = None
    # 1) config.json paths 节的 project_root
    if _paths_cfg and _paths_cfg.get("project_root"):
        p = Path(str(_paths_cfg["project_root"])).expanduser()
    # 2) 环境变量
    if p is None:
        env = os.environ.get("ATC_DATAHUB_ROOT")
        if env:
            p = Path(env).expanduser()
    # 3) 自动探测：aftn_web 包的上一级
    if p is None:
        p = _AUTO_ROOT
        # 校验：目录下应存在 config.json（防止包被单独拷走）
        if not (p / "config.json").exists():
            found = _search_config_json()
            if found:
                p = found.parent
            else:
                logger.warning(
                    "未在 %s 找到 config.json，且自动搜索失败，仍使用 %s 作为项目根", p, p
                )

    p = Path(p).resolve()
    _cached["project_root"] = p
    return p


def _search_config_json() -> Path | None:
    """从包位置向上逐级搜索 config.json（最多 5 级）"""
    cur = _PACKAGE_DIR
    for _ in range(5):
        cur = cur.parent
        cand = cur / "config.json"
        if cand.exists():
            return cand
    return None


# ---------------------------------------------------------------
# 各子路径（均可被 config.json paths 节覆盖）
# ---------------------------------------------------------------

def map_dir() -> Path:
    """地图 txt 文件目录"""
    return _resolve("map_dir", "map")


def config_dir() -> Path:
    """静态配置文件目录（FDRG.json、SectorInfo.txt 等）"""
    return _resolve("config_dir", "config")


def data_dir() -> Path:
    """运行数据目录（radar_history、airport_tracks 缓存等）"""
    return _resolve("data_dir", "data")


def cloud_map_dir() -> Path:
    """气象雷达回波图目录"""
    return _resolve("cloud_map_dir", "cloud_map")


def atc_display_root() -> Path:
    """ATC_Display 项目根（含 atc_display/cat062.py）
    默认取项目根的同级目录 ../ATC_Display，可在 paths 节配置"""
    return _resolve("atc_display_root", "../ATC_Display")


def trails_dir() -> Path:
    """3D 雷达 KML 徒步轨迹目录（默认项目根/trails，可在 config.json paths 节覆盖）"""
    return _resolve("trails_dir", "trails")
