"""Flask Web 应用 — API + 前端页面"""

from __future__ import annotations

import base64
import gzip
import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from flask import Flask, jsonify, render_template, request, Response, send_file

from .xlsx_writer import make_xlsx

from .config import AppConfig
from .database import Database
from .helicopters import classify_tracks
from .fdr_store import FDRStore
from .models import FlightPlan
from . import paths

logger = logging.getLogger("aftn_web.webapp")


from .radar_history import RadarHistoryStore
from .asr_receiver import AsrReceiver
from .voice_receiver import VoiceReceiver, SECTOR_CHANNELS, SECTOR_ALL_CHANNELS, SECTOR_MERGE_RULES


# v3.6.9 3D 雷达视图数据筛选区域的默认值（config/trail3d.json 的 "area" 覆盖）
_TRAIL3D_AREA_DEFAULT = {
    "lat_min": 21.5, "lat_max": 23.5,
    "lon_min": 112.0, "lon_max": 115.0,
    "alt_min_m": 30.0, "alt_max_m": 6000.0,
}


def _trail3d_area(raw) -> dict:
    """解析 config/trail3d.json 的 area 块；缺失/非法回落到默认值（经纬度单位为度，高度为米）"""
    area = dict(_TRAIL3D_AREA_DEFAULT)
    if not isinstance(raw, dict):
        return area
    for k in area:
        try:
            v = float(raw.get(k, area[k]))
        except (TypeError, ValueError):
            continue
        if v == v and abs(v) != float("inf"):          # 排除 NaN / inf
            area[k] = v
    # 区域不成立（上限不大于下限）时整块回落到默认值，避免前端取景退化
    if area["lat_min"] >= area["lat_max"] or area["lon_min"] >= area["lon_max"] or area["alt_min_m"] >= area["alt_max_m"]:
        logger.warning("config/trail3d.json 的 area 非法（上限须大于下限），已使用默认区域 %s", _TRAIL3D_AREA_DEFAULT)
        return dict(_TRAIL3D_AREA_DEFAULT)
    return area


def _trail3d_top(raw) -> float:
    """v3.7.3 终端空域几何顶高（米）：缺失/非法回落 4500（原 4800）。
    仅影响 3D 空域体侧壁/顶线/棱线，不影响 area.alt_max_m 的雷达目标筛选。"""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return 4500.0
    return v if (v == v and 0 < v < float("inf")) else 4500.0


def create_app(config: AppConfig, db: Database, fdr_store: FDRStore | None = None, radar_history_store: RadarHistoryStore | None = None, voice_receiver: VoiceReceiver | None = None, asr_receiver: AsrReceiver | None = None) -> Flask:
    _RADAR_MAP_VERSION = "v0.1"
    _config_file = config.config_file
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).parent / "templates"),
    )

    # ── 页面 ──────────────────────────────────────────────────

    from .reports import register
    register(app, db)

    @app.route("/")
    def index():
        return render_template("index.html")

    # ── 系统自重启（v3.6.0）────────────────────────────────────
    # 改模板/代码后无需登录宿主机手工重启：派生一个脱离当前进程的 shell，
    # 等 5000 端口释放后按 start_aftn.sh 同样方式拉起新实例，本进程随即退出。
    # 仅允许本机回环调用（防被远程随意重启）。
    @app.route("/api/system/restart", methods=["GET", "POST"])
    def api_system_restart():
        if request.remote_addr not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return jsonify({"ok": False, "error": "仅允许本机调用"}), 403
        import os
        import os as _os
        import shlex
        import subprocess as _sp
        import sys as _sys
        import threading
        import time as _t

        proj = Path(str(_config_file)).resolve().parent
        log_dir = proj / "logs"
        port = int(getattr(getattr(config, "web", None), "port", 5000) or 5000)
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                # Windows：派生一个脱离控制台的 Python 助手进程，
                # 由它等待端口释放后再拉起新实例（无 shell，避免引号转义问题）
                _helper_src = (
                    "import os, socket, subprocess, sys, time\n"
                    "port, proj, exe, cfg, log_dir = sys.argv[1:6]\n"
                    "deadline = time.time() + 30\n"
                    "while time.time() < deadline:\n"
                    "    s = socket.socket()\n"
                    "    try:\n"
                    "        s.bind(('0.0.0.0', int(port))); s.close(); break\n"
                    "    except OSError:\n"
                    "        s.close(); time.sleep(0.2)\n"
                    "log = open(os.path.join(log_dir, 'restart.log'), 'ab')\n"
                    "subprocess.Popen([exe, '-m', 'aftn_web', '-c', cfg, '--log-dir', log_dir],\n"
                    "                 cwd=proj, stdout=log, stderr=log,\n"
                    "                 creationflags=0x00000008 | 0x00000200)\n"
                )
                _sp.Popen(
                    [_sys.executable, "-c", _helper_src,
                     str(port), str(proj), _sys.executable,
                     str(_config_file), str(log_dir)],
                    cwd=str(proj), stdin=_sp.DEVNULL,
                    stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                    creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | NEW_PROCESS_GROUP
                    close_fds=True,
                )
            else:
                # Linux/macOS：等旧进程释放端口后按 start_aftn.sh 同样方式拉起新实例
                cmd = (
                    "for i in $(seq 1 150); do ss -tln 2>/dev/null | grep -q ':%d ' || break; sleep 0.2; done; "
                    "ss -tln 2>/dev/null | grep -q ':%d ' && exit 0; "
                    "cd %s && nohup %s -m aftn_web -c %s --log-dir %s >> %s 2>&1 &"
                ) % (
                    port, port,
                    shlex.quote(str(proj)),
                    shlex.quote(_sys.executable),
                    shlex.quote(str(_config_file)),
                    shlex.quote(str(log_dir)),
                    shlex.quote(str(log_dir / "restart.log")),
                )
                _sp.Popen(["/bin/sh", "-c", cmd], cwd=str(proj), start_new_session=True,
                          stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, close_fds=True)
        except Exception as exc:  # noqa: BLE001
            logger.error("自重启派生失败: %s", exc)
            return jsonify({"ok": False, "error": "无法派生重启进程: %s" % exc}), 500
        logger.info("收到自重启请求（remote=%s），0.6s 后退出并拉起新实例", request.remote_addr)

        def _exit_soon() -> None:
            _t.sleep(0.6)
            _os._exit(0)          # 直接退出，让助手进程接管端口

        threading.Thread(target=_exit_soon, daemon=True).start()
        return jsonify({"ok": True, "port": port, "msg": "重启中，约 3~5 秒后恢复"})

    @app.route("/api/maplist")
    def api_maplist():
        """返回 maplist.txt 中定义的地图文件列表（含默认启用状态）"""
        map_dir = paths.map_dir()
        lst = map_dir / "maplist.txt"
        entries: list[dict] = []
        if lst.exists():
            for line in lst.read_text("utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                name = parts[0]
                enabled = True
                if len(parts) > 1:
                    enabled = parts[1].lower() == "true"
                entries.append({"name": name, "enabled": enabled})
        return jsonify(entries)

    @app.route("/api/map_file/<name>")
    def api_map_file(name: str):
        """读取 map 目录下 <name>.txt 地图文件"""
        import os
        safe = os.path.basename(name)
        filepath = paths.map_dir() / f"{safe}.txt"
        if not filepath.exists():
            return jsonify({"error": "file not found"}), 404
        for enc in ("utf-8-sig", "gbk", "utf-8"):
            try:
                with open(filepath, "r", encoding=enc) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue
        else:
            return jsonify({"error": "decode failed"}), 500
        return text, 200, {"Content-Type": "text/plain; charset=utf-8"}

    # ── KML 徒步轨迹（v3.7.33）：项目根 trails/ 下的 .kml 文件，供 3D 雷达页导入显示 ──
    @app.route("/api/trails")
    def api_trails():
        """列出 trails 目录下的 .kml 轨迹文件（按文件名排序，仅文件名，不含坐标数据）"""
        d = paths.trails_dir()
        entries: list[dict] = []
        if d.is_dir():
            for p in sorted(d.glob("*.kml"), key=lambda x: x.name):
                try:
                    st = p.stat()
                    entries.append({"name": p.name, "size": st.st_size, "mtime": st.st_mtime})
                except OSError:
                    continue
        return jsonify(entries)

    @app.route("/api/trail_file/<path:name>")
    def api_trail_file(name: str):
        """读取 trails 目录下指定 .kml 文件原文；限制在目录内，防目录穿越"""
        import os
        safe = os.path.basename(name)
        if not safe.lower().endswith(".kml"):
            return jsonify({"error": "only .kml files are allowed"}), 400
        d = paths.trails_dir()
        fp = d / safe
        # 解析后必须仍位于 trails 目录内（拒绝 ../ 穿越与符号链接逃逸）
        try:
            if fp.resolve().parent != d.resolve():
                return jsonify({"error": "invalid path"}), 400
        except OSError:
            pass
        if not fp.is_file():
            return jsonify({"error": "file not found"}), 404
        for enc in ("utf-8-sig", "utf-8", "gbk"):
            try:
                text = fp.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return jsonify({"error": "decode failed"}), 500
        return text, 200, {"Content-Type": "text/plain; charset=utf-8"}

    # ── AI 工具（v3.1.1；v3.1.2 增加管理员密码验证与启用开关）──
    import secrets
    import time as _time
    from . import ai_draw

    # 管理员验证通过后发放的短期 token（内存缓存，重启失效）
    _ai_tokens: dict = {}

    def _ai_auth_token() -> Optional[str]:
        return request.headers.get("X-AI-Token") or (request.get_json(silent=True) or {}).get("token")

    def _ai_token_valid() -> bool:
        tok = _ai_auth_token()
        if not tok:
            return False
        exp = _ai_tokens.get(tok)
        if not exp or exp < _time.time():
            _ai_tokens.pop(tok, None)
            return False
        return True

    def _ai_auth_error():
        return jsonify({"ok": False, "error": "管理员验证已过期或无效，请重新验证"}), 401

    @app.route("/api/ai_auth", methods=["POST"])
    def api_ai_auth():
        """管理员密码验证，通过后发放 10 分钟 token"""
        data = request.get_json(silent=True) or {}
        cfg = ai_draw.load_config()
        if not ai_draw.verify_admin_password(cfg, str(data.get("password") or "")):
            logger.info("ai_auth: 管理员密码验证失败 (remote=%s)", request.remote_addr)
            return jsonify({"ok": False, "error": "管理员密码错误"}), 401
        tok = secrets.token_hex(16)
        _ai_tokens[tok] = _time.time() + 600
        return jsonify({"ok": True, "token": tok})

    @app.route("/api/ai_config", methods=["GET", "POST"])
    def api_ai_config():
        """AI 工具配置：GET 返回脱敏配置；POST 需管理员 token（key 含 * 视为未修改）"""
        if request.method == "GET":
            cfg = ai_draw.load_config()
            return jsonify({
                "api_base": cfg.get("api_base", ""),
                "model": cfg.get("model", ""),
                "app_id": cfg.get("app_id", ""),
                "api_key_masked": ai_draw.mask_key(cfg.get("api_key", "")),
                "configured": ai_draw.is_configured(cfg),
                "ai_enabled": ai_draw.ai_session_active(),
                "ai_remaining": ai_draw.ai_session_remaining(),
                "using_default_password": not (cfg.get("admin_password") or "").strip(),
            })
        if not _ai_token_valid():
            return _ai_auth_error()
        data = request.get_json(silent=True) or {}
        cfg = ai_draw.load_config()
        for field in ("api_base", "model", "app_id"):
            if field in data:
                cfg[field] = str(data.get(field) or "").strip()
        key = str(data.get("api_key") or "").strip()
        if key and "*" not in key:  # 脱敏值（含****）不覆盖真实 key
            cfg["api_key"] = key
        # AI 启用 = 10 分钟会话授权（不落盘）：勾选保存即生效，到期自动关闭
        if data.get("ai_enabled"):
            ai_draw.grant_ai_session()
        else:
            ai_draw.revoke_ai_session()
        new_pwd = str(data.get("admin_password") or "").strip()
        if new_pwd and "*" not in new_pwd:
            if len(new_pwd) < 4:
                return jsonify({"ok": False, "error": "管理员密码至少 4 位"}), 400
            ai_draw.set_admin_password(cfg, new_pwd)
        ai_draw.save_config(cfg)
        return jsonify({"ok": True, "ai_remaining": ai_draw.ai_session_remaining()})

    @app.route("/api/ai_test", methods=["POST"])
    def api_ai_test():
        """AI 连通性测试（需管理员 token，且 AI 工具已启用）"""
        if not _ai_token_valid():
            return _ai_auth_error()
        data = request.get_json(silent=True) or {}
        cfg = ai_draw.load_config()
        if not ai_draw.ai_session_active():
            return jsonify({"ok": False,
                            "error": "AI 通道未启用或已过有效期（10 分钟），"
                                     "请重新验证管理员密码后勾选「启用 AI 工具」"})
        key = str(data.get("api_key") or "").strip()
        if key and "*" not in key:
            cfg["api_key"] = key
        for field in ("api_base", "model", "app_id"):
            if data.get(field):
                cfg[field] = str(data[field]).strip()
        if not ai_draw.is_configured(cfg):
            return jsonify({"ok": False, "error": "请先填写 API 地址、API Key 和模型名称"})
        try:
            reply = ai_draw.call_llm(cfg, "你是连通性测试助手。", "请只回复两个字：正常", timeout=30)
            return jsonify({"ok": True, "reply": reply[:50]})
        except ai_draw.AIDrawError as exc:
            return jsonify({"ok": False, "error": str(exc)})

    @app.route("/api/ai_draw", methods=["POST"])
    def api_ai_draw():
        """AI 作图：multipart 上传坐标文件 + 作图要求 + 可选保存名"""
        f = request.files.get("file")
        prompt = request.form.get("prompt", "").strip()
        name = request.form.get("name", "").strip()
        if f is None or not f.filename:
            return jsonify({"error": "请选择坐标文件"}), 400
        raw = f.read()
        if len(raw) > ai_draw.MAX_FILE_BYTES:
            return jsonify({"error": "文件过大（上限 512KB）"}), 400
        file_text = None
        for enc in ("utf-8-sig", "gbk", "utf-16"):
            try:
                file_text = raw.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        if file_text is None:
            file_text = raw.decode("utf-8", "replace")
        if not file_text.strip():
            return jsonify({"error": "文件内容为空"}), 400
        try:
            _cfg = ai_draw.load_config()
            result = ai_draw.draw(_cfg, file_text, prompt, name)
        except ai_draw.AIDrawError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({
            "ok": True,
            "name": result["name"],
            "shape_count": result["shape_count"],
            "engine": result["engine"],
            "note": result["note"],
            "ai_enabled": ai_draw.ai_session_active(),
            "ai_remaining": ai_draw.ai_session_remaining(),
            "fix_hit": result.get("fix_hit", []),
            "fix_miss": result.get("fix_miss", []),
        })

    @app.route("/api/overlays")
    def api_overlays():
        """AI 作图覆盖层列表"""
        return jsonify(ai_draw.list_overlays())

    @app.route("/api/overlay_file/<name>")
    def api_overlay_file(name: str):
        """读取覆盖层图层文本（与 map/*.txt 同格式）"""
        text = ai_draw.read_overlay(name)
        if text is None:
            return jsonify({"error": "file not found"}), 404
        return text, 200, {"Content-Type": "text/plain; charset=utf-8"}

    @app.route("/api/overlays/<name>", methods=["DELETE"])
    def api_overlay_delete(name: str):
        ok = ai_draw.delete_overlay(name)
        return jsonify({"ok": ok})


    # ── 雷达 FDR ──────────────────────────────────────────────

    @app.route("/api/radar_tracks")
    def api_radar_tracks():
        """返回当前 FDR 航迹列表（含位置）"""
        if fdr_store is None:
            return jsonify([])
        return jsonify(classify_tracks(db, fdr_store.get_tracks()))

    @app.route("/api/flight_info")
    def api_flight_info():
        """根据呼号+起降地查询完整飞行计划信息（雷达图弹出用）"""
        callsign = _req_str("callsign")
        adep = _req_str("adep")
        adest = _req_str("adest")
        if not callsign:
            return jsonify({"error": "callsign required"}), 400

        records = db.query_flight_plans(
            callsign=callsign,
            adep=adep,
            adest=adest,
            limit=5,
            offset=0,
        )
        if not records:
            # 降级：仅用呼号再查一次
            records = db.query_flight_plans(callsign=callsign, limit=5, offset=0)
        if not records:
            return jsonify({"error": "not found"}), 404

        # 选最新的（按 last_message_time）
        best = max(records, key=lambda r: r.get("last_message_time") or "")

        # 计算 EET
        eet_str = ""
        try:
            from datetime import datetime as _dt
            etd = best.get("etd")
            eta = best.get("eta")
            if etd and eta:
                if isinstance(etd, str): etd = _dt.fromisoformat(etd)
                if isinstance(eta, str): eta = _dt.fromisoformat(eta)
                minutes = int((eta - etd).total_seconds() / 60)
                eet_str = f"{minutes // 60:02d}:{minutes % 60:02d}"
        except Exception:
            pass

        return jsonify({
            "id": best["id"],
            "callsign": best.get("callsign", ""),
            "adep": best.get("adep", ""),
            "adest": best.get("adest", ""),
            "etd": _safe_dt(best.get("etd")),
            "atd": _safe_dt(best.get("atd")),
            "eta": _safe_dt(best.get("eta")),
            "ata": _safe_dt(best.get("ata")),
            "eet": eet_str,
            "aircraft_type": best.get("aircraft_type", ""),
            "route": best.get("route", ""),
            "handover_pt": best.get("handover_pt", ""),
            "radar_hp_detected": bool(best.get("radar_handover_pt", "")),
            "runway": best.get("runway", ""),
            "flight_procedure": best.get("flight_procedure", ""),
            "entry_time": best.get("entry_time", ""),
            "exit_time": best.get("exit_time", ""),
            "terminal_flight_time": best.get("terminal_flight_time", 0),
            "ssr": best.get("ssr", ""),
        })

    # ── 雷达历史回放 ──────────────────────────────────────────

    @app.route("/api/radar_history")
    def api_radar_history():
        """返回时间范围内的历史航迹点"""
        if radar_history_store is None:
            return jsonify([])
        ts_from = _req_str("from")
        ts_to = _req_str("to")
        callsign = _req_str("callsign")
        if not ts_from or not ts_to:
            return jsonify({"error": "from and to required"}), 400
        return jsonify(classify_tracks(db, radar_history_store.query(ts_from, ts_to, callsign), history=True))

    @app.route("/api/radar_time_range")
    def api_radar_time_range():
        """返回历史数据的时间范围"""
        if radar_history_store is None:
            return jsonify({"start": None, "end": None})
        start, end = radar_history_store.get_time_range()
        return jsonify({"start": start, "end": end})

    def _query_trail_pts(callsign, date_str):
        """按日期查询航迹点（含前一天回退与跨午夜扩展），返回 (pts_sorted, 实际date_str)"""
        ts_from = f"{date_str}T00:00:00.000Z"
        ts_to = f"{date_str}T23:59:59.000Z"

        # 查询主日期
        pts = radar_history_store.query(ts_from, ts_to, callsign)
        pts_sorted = sorted(pts, key=lambda p: p.get("ts", ""))

        # 主日期无数据时，尝试前一天（计划 DOF ≠ 航迹日期时有用）
        if not pts_sorted:
            try:
                prev_dt = datetime.strptime(date_str, "%Y-%m-%d") - timedelta(days=1)
                prev_date = prev_dt.strftime("%Y-%m-%d")
                prev_from = f"{prev_date}T00:00:00.000Z"
                prev_to = f"{prev_date}T23:59:59.000Z"
                prev_pts = radar_history_store.query(prev_from, prev_to, callsign)
                if prev_pts:
                    pts_sorted = sorted(prev_pts, key=lambda p: p.get("ts", ""))
                    date_str = prev_date  # 更新 date_str 为实际数据日期，用于后续跨日判断
            except Exception:
                pass

        # 检查是否需要扩展查询到次日（跨午夜航班）
        # 如果最后航迹点在 23:50 之后，自动查询次日 0-2 小时的数据
        extend_to_next = False
        if pts_sorted:
            last_ts = pts_sorted[-1].get("ts", "")
            if len(last_ts) >= 19:
                try:
                    last_h = int(last_ts[11:13])
                    last_m = int(last_ts[14:16])
                    if last_h == 23 and last_m >= 50:
                        extend_to_next = True
                except (ValueError, IndexError):
                    pass

        if extend_to_next:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=1)
                next_date = dt.strftime("%Y-%m-%d")
                next_from = f"{next_date}T00:00:00.000Z"
                next_to = f"{next_date}T01:00:00.000Z"  # 查凌晨 1 小时足矣
                next_pts = radar_history_store.query(next_from, next_to, callsign)
                pts_sorted.extend(next_pts)
                pts_sorted.sort(key=lambda p: p.get("ts", ""))
            except Exception:
                pass
        return pts_sorted, date_str

    @app.route("/api/flight_trail")
    def api_flight_trail():
        """返回指定航班号当天的全部历史航迹点（用于飞行计划页的轨迹图）
        对于跨午夜航班，自动扩展查询到次日（ATA 落在次日的情况）。
        """
        if radar_history_store is None:
            return jsonify([])
        callsign = _req_str("callsign")
        if not callsign:
            return jsonify({"error": "callsign required"}), 400
        date_str = _req_str("date") or datetime.utcnow().strftime("%Y-%m-%d")
        pts_sorted, _ = _query_trail_pts(callsign, date_str)
        return jsonify(pts_sorted)

    # ══════════════════════════════════════════════════════════
    # 航迹保存（flight_tracks 数据库查询）
    # ══════════════════════════════════════════════════════════

    @app.route("/api/flight_tracks")
    def api_flight_tracks():
        """查询已保存的航迹记录（替代原 CAT062 gzip 扫描方式）

        Query params:
            callsign: 呼号
            dof: 执行日期 (YYYY-MM-DD)
            adep: 起飞机场
            adest: 目的地机场
            track_type: ARRIVAL / DEPARTURE
        """
        callsign = _req_str("callsign")
        dof = _req_str("dof") or ""
        plan_date = _req_str("plan_date") or ""
        adep = _req_str("adep")
        adest = _req_str("adest")
        track_type = _req_str("track_type")

        from .database import query_flight_tracks
        # 有 plan_date 时：不按 dof 过滤，查该呼号所有航迹，再按日期范围筛选
        use_plan_date = bool(plan_date)  # 前端指定的计划日期（DOF）
        records = query_flight_tracks(
            db, callsign=callsign or "",
            dof="" if use_plan_date else dof,  # 有plan_date时跳过dof过滤，在下面按plan_date筛选
            adep=adep or "",
            adest=adest or "",
            track_type=track_type or "",
            limit=100,
        )
        # 返回时反序列化 points_json（v2.3.19 起兼容 gzip BLOB 格式）
        from .database import decode_points_json
        result = []
        for r in records:
            points = []
            try:
                points = json.loads(decode_points_json(r.get("points_json")) or "[]")
            except (json.JSONDecodeError, TypeError):
                pass
            # plan_date 过滤：航迹起点或终点落在 [plan_date, plan_date+1day] 范围内
            if use_plan_date:
                _start = r.get("start_time", "")
                _end = r.get("end_time", "")
                try:
                    from datetime import datetime as _ddt, timedelta as _td
                    pd = _ddt.strptime(plan_date, "%Y-%m-%d")
                    _range_start = pd.strftime("%Y-%m-%d")
                    # 检查 start_time 或 end_time 的日期是否在范围内
                    _s_date = _start[:10] if len(_start) >= 10 else ""
                    _e_date = _end[:10] if len(_end) >= 10 else ""
                    if _s_date != _range_start and _e_date != _range_start:
                        continue
                except Exception:
                    pass
            result.append({
                "id": r["id"],
                "callsign": r["callsign"],
                "track_type": r["track_type"],
                "adep": r["adep"],
                "adest": r["adest"],
                "dof": r["dof"],
                "points": points,
                "start_time": r["start_time"],
                "end_time": r["end_time"],
            })
        return jsonify(result)

    @app.route("/api/flight_tracks/batch", methods=["GET", "POST"])
    def api_flight_tracks_batch():
        """批量查询多个呼号的航迹（用于飞行计划页批量轨迹图）

        GET:  ?callsigns=CS1,CS2,... &dof=YYYY-MM-DD（选填）
        POST: JSON body: {"callsigns": ["CS1","CS2",...], "dof": "YYYY-MM-DD"}
        """
        if request.method == "POST":
            body = request.get_json(silent=True) or {}
            callsigns = body.get("callsigns", [])
            dof = body.get("dof", "") or ""
            if not isinstance(callsigns, list):
                callsigns = []
        else:
            cs_str = _req_str("callsigns")
            if not cs_str:
                return jsonify([])
            callsigns = [c.strip() for c in cs_str.split(",") if c.strip()]
            dof = _req_str("dof") or ""

        if not callsigns:
            return jsonify([])

        from .database import query_flight_tracks_by_callsigns, decode_points_json
        records = query_flight_tracks_by_callsigns(db, callsigns, dof)
        result = []
        for r in records:
            points = []
            try:
                points = json.loads(decode_points_json(r.get("points_json")) or "[]")
            except (json.JSONDecodeError, TypeError):
                pass
            result.append({
                "id": r["id"],
                "callsign": r["callsign"],
                "track_type": r["track_type"],
                "adep": r["adep"],
                "adest": r["adest"],
                "dof": r["dof"],
                "points": points,
                "start_time": r["start_time"],
                "end_time": r["end_time"],
            })
        return jsonify(result)

    @app.get("/api/airport_tracks/progress")
    def airport_progress():
        from .airport_tracks import _scan_status
        try:
            day = date.fromisoformat(request.args.get("date","")).isoformat()
        except ValueError:
            return jsonify(error="日期无效"), 400
        percent, phase = _scan_status.get(day, (None, None))
        return jsonify(percent=percent, phase=phase)

    @app.route("/api/airport_tracks")
    def api_airport_tracks():
        """机场进离场航迹

        识别规则：航迹任一点距机场中心 <= radius_km 且高度 <= ceiling_m，
        即视为该机场的进离场航班。数据源为 radar_history（flight_tracks
        只保存深圳终端区航班，不包含广州/惠州）。

        参数：
          airports=ZGGG,ZGSZ,ZGSD,ZGHZ （也兼容单个 airport=ZGGG）
          types=ARR,DEP                （默认两者都要）
          start=YYYY-MM-DDTHH:MM:SS    （UTC，含）
          end=YYYY-MM-DDTHH:MM:SS      （UTC，含）
          max_alt=4500                 （高度上限，米，默认 4500）
          date=YYYY-MM-DD              （兼容旧调用，等价于当天 00:00-23:59）
        """
        airports_arg = (_req_str("airports") or _req_str("airport") or "").strip()
        codes = [c.strip().upper() for c in airports_arg.split(",") if c.strip()]
        if not codes:
            return jsonify({"error": "缺少机场参数 airports"}), 400

        from .airport_tracks import get_airports_tracks, parse_types, load_airspace, store_max_alt
        types = parse_types((_req_str("types") or "ARR,DEP").split(","))

        try:
            max_alt = float(_req_str("max_alt") or 4500)
        except (TypeError, ValueError):
            return jsonify({"error": "高度上限格式应为数字（米）"}), 400
        cap = store_max_alt(load_airspace())
        if max_alt <= 0:
            max_alt = 4500.0
        if max_alt > cap:
            return jsonify({"error": "高度上限最高 %d 米（可在 config/airport_airspace.json 调整 store_max_alt_m）" % cap}), 400

        day = (_req_str("date") or "").strip()[:10]
        start = (_req_str("start") or "").strip().replace("Z", "")
        end = (_req_str("end") or "").strip().replace("Z", "")
        if not start:
            start = (day or datetime.utcnow().strftime("%Y-%m-%d")) + "T00:00:00"
        if not end:
            end = (day or start[:10]) + "T23:59:59"
        try:
            start_dt = datetime.strptime(start[:19], "%Y-%m-%dT%H:%M:%S")
            end_dt = datetime.strptime(end[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return jsonify({"error": "时间格式应为 YYYY-MM-DDTHH:MM:SS"}), 400
        start = start_dt.strftime("%Y-%m-%dT%H:%M:%S")
        end = end_dt.strftime("%Y-%m-%dT%H:%M:%S")
        if start_dt > end_dt:
            return jsonify({"error": "开始时间晚于结束时间"}), 400

        dates = []
        cur = start_dt.date()
        last = end_dt.date()
        span = (last - cur).days + 1
        if span > 7:
            return jsonify({"error": "一次最多查询 7 天（当前 %d 天）" % span}), 400
        while cur <= last:
            dates.append(cur.strftime("%Y-%m-%d"))
            cur += timedelta(days=1)

        try:
            payload = get_airports_tracks(dates, codes, types, start, end, max_alt)
        except KeyError:
            return jsonify({"error": "未知机场: " + airports_arg}), 400
        except FileNotFoundError:
            return jsonify({"error": "该日期没有雷达历史数据"}), 404

        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > 1024:
            body = gzip.compress(body, 5)
            return Response(body, mimetype="application/json",
                            headers={"Content-Encoding": "gzip",
                                     "Content-Length": str(len(body))})
        return Response(body, mimetype="application/json")

    @app.route("/api/config/terminal_airports")
    def api_terminal_airports():
        """返回终端区完整配置（机场列表+多边形+高度）"""
        from .terminal_area import get_terminal_config_safe
        return jsonify(get_terminal_config_safe())

    @app.route("/api/config/trail3d")
    def api_config_trail3d():
        """3D轨迹参数（离线文件 config/trail3d.json，修改后刷新页面即生效，无需重启）"""
        try:
            f = Path(__file__).resolve().parent.parent / "config" / "trail3d.json"
            raw = json.loads(f.read_text(encoding="utf-8"))
            return jsonify({
                "alt_min_m": float(raw.get("alt_min_m", 30)),
                "alt_max_m": float(raw.get("alt_max_m", 6000)),
                "vert_exag": float(raw.get("vert_exag", 5)) or 5,
                "dropline_interval_s": float(raw.get("dropline_interval_s", 60)) or 60,
                "dropline_opacity": min(1.0, max(0.0, float(raw.get("dropline_opacity", 0.8)))),
                # v3.7.3 终端空域几何顶高（米），前端 TMA_TOP_M 由此覆盖
                "tma_top_m": _trail3d_top(raw.get("tma_top_m")),
                # v3.6.9 3D 雷达数据筛选区域（原先硬编码在前端，改这里刷新即可生效）
                "area": _trail3d_area(raw.get("area")),
            })
        except Exception:
            return jsonify({"alt_min_m": 30, "alt_max_m": 6000, "vert_exag": 5, "dropline_interval_s": 60,
                            "dropline_opacity": 0.8, "tma_top_m": 4500.0, "area": _trail3d_area(None)})

    @app.route("/api/config/map_bg")
    def api_config_map_bg():
        """动态读取 config.json 中的雷达地图背景色（改配置后刷新即可，无需重启）"""
        bg = "#0a1628"
        if _config_file and _config_file.exists():
            try:
                raw = json.loads(_config_file.read_text(encoding="utf-8"))
                bg = str(raw.get("web", {}).get("map_background_color", "#0a1628"))
            except Exception:
                pass
        return jsonify({"color": bg})

    @app.route("/api/fdr_stats")
    def api_fdr_stats():
        if fdr_store is None:
            return jsonify({"enabled": False, "total": 0, "associated": 0})
        stats = fdr_store.get_stats()
        return jsonify({"enabled": True, **stats})

    # ── 统计 ──────────────────────────────────────────────────

    @app.route("/api/statistics")
    def api_statistics():
        airports_str = _req_str("airports")
        date_from = _req_str("date_from")
        date_to = _req_str("date_to")
        airports = [a.strip().upper() for a in airports_str.split(",") if a.strip()] if airports_str else []
        if not airports or not date_from or not date_to:
            return jsonify({"error": "机场和日期范围必填"}), 400
        result = db.query_traffic_statistics(airports, date_from, date_to)
        sector_codes = sorted(SECTOR_CHANNELS.keys())
        result["sector_traffic"] = db.query_merged_sector_traffic(
            date_from, date_to, SECTOR_MERGE_RULES, SECTOR_ALL_CHANNELS, sector_codes,
        )
        return jsonify(result)

    @app.route("/api/statistics/export", methods=["POST"])
    def api_statistics_export():
        body = request.get_json()
        if not body:
            return jsonify({"error": "missing body"}), 400
        d = body.get("data", {})
        p = body.get("params", {})
        days = d.get("days", 1) or 1

        def fmt(sec):
            if not sec or sec <= 0:
                return "0m"
            h = sec // 3600
            m = (sec % 3600) // 60
            s = sec % 60
            return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"

        sheets = []

        # 概况
        summary = [
            ["指标", "值"],
            ["日期范围", f'{p.get("df","")} ~ {p.get("dt","")}'],
            ["机场", ", ".join(p.get("airports", []))],
            ["统计天数", days],
            ["日均出港", round(d.get("dep_count", 0) / days, 0)],
            ["日均进港", round(d.get("arr_count", 0) / days, 0)],
            ["出港总飞行时长", fmt(d.get("dep_terminal_seconds", 0))],
            ["进港总飞行时长", fmt(d.get("arr_terminal_seconds", 0))],
            ["高峰小时", f'{d.get("peak_hour", 0)}时({d.get("peak_hour_dep", 0) + d.get("peak_hour_arr", 0)}架次)'],
            ["高峰日", f'{d.get("peak_day", "")} {d.get("peak_day_count", 0)}架次'],
        ]
        sheets.append({"name": "概况", "rows": summary})

        # 进港移交点
        ah = d.get("arr_handover", {})
        arr_ho = [["移交点", "总架次", "日均", "占比"]]
        for k, v in sorted(ah.items(), key=lambda x: -x[1]):
            arr_ho.append([k, v, round(v / days, 0), f"{v / d.get('arr_count', 1) * 100:.1f}%"])
        sheets.append({"name": "进港移交点", "rows": arr_ho})

        # 出港移交点
        dh = d.get("dep_handover", {})
        dep_ho = [["移交点", "总架次", "日均", "占比"]]
        for k, v in sorted(dh.items(), key=lambda x: -x[1]):
            dep_ho.append([k, v, round(v / days, 0), f"{v / d.get('dep_count', 1) * 100:.1f}%"])
        sheets.append({"name": "出港移交点", "rows": dep_ho})

        # STAR 进港程序
        arr_term = d.get("arr_terminal_seconds", 0) or 0
        arr_proc = [["程序", "日均架次", "平均飞行时长", "时长占比"]]
        for proc in d.get("arr_procedures", []):
            avg = round(proc["total_seconds"] / proc["count"])
            pct = f"{proc['total_seconds'] / arr_term * 100:.1f}%" if arr_term else "-"
            arr_proc.append([proc["name"], round(proc["count"] / days, 1), fmt(avg), pct])
        sheets.append({"name": "进港程序STAR", "rows": arr_proc})

        # SID 出港程序
        dep_term = d.get("dep_terminal_seconds", 0) or 0
        dep_proc = [["程序", "日均架次", "平均飞行时长", "时长占比"]]
        for proc in d.get("dep_procedures", []):
            avg = round(proc["total_seconds"] / proc["count"])
            pct = f"{proc['total_seconds'] / dep_term * 100:.1f}%" if dep_term else "-"
            dep_proc.append([proc["name"], round(proc["count"] / days, 1), fmt(avg), pct])
        sheets.append({"name": "出港程序SID", "rows": dep_proc})

        # 24h流量
        dep_h = [round(v / days) for v in d.get("dep_hourly", [0] * 24)]
        arr_h = [round(v / days) for v in d.get("arr_hourly", [0] * 24)]
        hdr = ["小时"] + [f"{h}时" for h in range(24)] + ["日均"]
        hourly = [hdr]
        hourly.append(["进港"] + arr_h + [round(d.get("arr_count", 0) / days, 0)])
        hourly.append(["出港"] + dep_h + [round(d.get("dep_count", 0) / days, 0)])
        hourly.append(["合计"] + [arr_h[i] + dep_h[i] for i in range(24)] + [round((d.get("arr_count", 0) + d.get("dep_count", 0)) / days, 0)])
        sheets.append({"name": "小时流量", "rows": hourly})

        # 扇区流量
        st = d.get("sector_traffic", {})
        terminal_names = {
            "ZGJDTM01": "TM01 HN", "ZGJDTM02": "TM02 HE",
            "ZGJDTM03": "TM03 ARW", "ZGJDTM04": "TM04 AS",
            "ZGJDTM05": "TM05 AD", "ZGJDTM06": "TM06 ASL",
            "ZGJDTM07": "TM07 ARE/AA",
        }
        order = [f"ZGJDTM{i:02d}" for i in range(1, 8)]
        sec_hdr = ["扇区"] + [f"{h}时" for h in range(24)] + ["总计"]
        sector_rows = [sec_hdr]
        for code in order:
            data = st.get(code, [0]*24)
            daily = [round(v / days, 1) for v in data]
            total = round(sum(data) / days, 1)
            label = terminal_names.get(code, code)
            sector_rows.append([label] + daily + [total])
        sheets.append({"name": "扇区流量", "rows": sector_rows})

        xlsx_buf = make_xlsx(sheets)
        return send_file(
            xlsx_buf,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=f"统计_{p.get('df','')}_{p.get('dt','')}.xlsx",
        )

    @app.route("/api/stats")
    def api_stats():
        total_fpl = db.count_flight_plans()
        fpl_by_type: dict[str, int] = {}
        for t in ("FPL", "DEP", "ARR", "DLA"):
            fpl_by_type[t] = db.count_flight_plans(source_message_type=t)
        total_aftn = db.count_aftn_messages()
        aftn_by_type = db.count_aftn_by_type()
        return jsonify({
            "total_flight_plans": total_fpl,
            "flight_plans_by_type": fpl_by_type,
            "total_aftn_messages": total_aftn,
            "aftn_messages_by_type": aftn_by_type,
            "db_path": str(config.db_path),
        })

    # ══════════════════════════════════════════════════════════
    # 模块一：AFTN 报文
    # ══════════════════════════════════════════════════════════

    @app.route("/api/aftn_messages")
    def api_aftn_messages():
        msg_type = _req_str("message_type")
        keyword = _req_str("keyword")
        date_from = _req_str("date_from")
        date_to = _req_str("date_to")
        limit = request.args.get("limit", 100, type=int)
        offset = request.args.get("offset", 0, type=int)

        records = db.query_aftn_messages(
            message_type=msg_type,
            keyword=keyword,
            date_from=date_from,
            date_to=date_to,
            limit=min(limit, 500),
            offset=offset,
        )
        for rec in records:
            rec["sender_address"] = _extract_sender(rec.get("raw_text", ""))
        total = db.count_aftn_messages(
            message_type=msg_type,
            keyword=keyword,
            date_from=date_from,
            date_to=date_to,
        )
        return jsonify({"total": total, "records": records})

    # ══════════════════════════════════════════════════════════
    # 模块二：飞行计划
    # ══════════════════════════════════════════════════════════

    @app.route("/api/aftn_messages/<int:msg_id>")
    def api_aftn_message_get(msg_id: int):
        """获取单条 AFTN 报文"""
        record = db.get_aftn_message(msg_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        record["sender_address"] = _extract_sender(record.get("raw_text", ""))
        return jsonify(record)

    @app.route("/api/flight_plans")
    def api_flight_plans():
        """查询飞行计划列表（支持过滤+分页）"""
        callsign = _req_str("callsign")
        adep = _req_str("adep")
        adest = _req_str("adest")
        dof = _req_date("dof")
        dof_from = _req_date("dof_from")
        dof_to = _req_date("dof_to")
        airport = _req_str("airport")  # 关注机场：adep OR adest 匹配
        route = _req_str("route")  # 航路关键词
        source_message_type = _req_str("source_message_type")
        flight_rule = _req_str("flight_rule")
        handover_pt = _req_str("handover_pt")
        region = _req_str("region")  # 属地：境内 / 境外
        sort_by = _req_str("sort_by")  # callsign / etd
        sort_order = _req_str("sort_order")  # asc / desc
        limit = request.args.get("limit", 100, type=int)
        offset = request.args.get("offset", 0, type=int)

        # 批量轨迹等场景需要拉全量呼号，放宽上限到 10000
        max_limit = 10000 if limit > 1000 else 500
        records = db.query_flight_plans(
            callsign=callsign,
            adep=adep,
            adest=adest,
            dof=dof,
            dof_from=dof_from,
            dof_to=dof_to,
            airport=airport,
            route=route,
            source_message_type=source_message_type,
            flight_rule=flight_rule,
            handover_pt=handover_pt,
            region=region,
            sort_by=sort_by,
            sort_order=sort_order,
            limit=min(limit, max_limit),
            offset=offset,
        )
        total = db.count_flight_plans(
            callsign=callsign,
            adep=adep,
            adest=adest,
            dof=dof,
            dof_from=dof_from,
            dof_to=dof_to,
            airport=airport,
            route=route,
            source_message_type=source_message_type,
            flight_rule=flight_rule,
            handover_pt=handover_pt,
            region=region,
        )
        return jsonify({"total": total, "records": records})

    @app.route("/api/flight_plans/<int:fpl_id>")
    def api_flight_plan_get(fpl_id: int):
        """获取单条飞行计划"""
        record = db.get_flight_plan(fpl_id)
        if record is None:
            return jsonify({"error": "not found"}), 404
        return jsonify(record)

    @app.route("/api/flight_plans", methods=["POST"])
    def api_flight_plan_create():
        """手工新增飞行计划"""
        data = request.get_json(silent=True) or {}
        plan = _parse_plan_from_json(data)
        plan.id = 0
        try:
            new_id = db.create_flight_plan(plan)
            return jsonify({"id": new_id, "ok": True}), 201
        except Exception as exc:
            logger.exception("create flight plan failed")
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/flight_plans/<int:fpl_id>", methods=["PUT"])
    def api_flight_plan_update(fpl_id: int):
        """手工更新飞行计划"""
        data = request.get_json(silent=True) or {}
        plan = _parse_plan_from_json(data)
        plan.id = fpl_id
        ok = db.update_flight_plan(fpl_id, plan)
        if not ok:
            return jsonify({"error": "not found"}), 404
        return jsonify({"ok": True})

    @app.route("/api/flight_plans/<int:fpl_id>", methods=["DELETE"])
    def api_flight_plan_delete(fpl_id: int):
        """删除飞行计划"""
        ok = db.delete_flight_plan(fpl_id)
        if not ok:
            return jsonify({"error": "not found"}), 404
        return jsonify({"ok": True})

    @app.route("/api/flight_plans/export")
    def api_flight_plan_export():
        """导出飞行计划为 Excel (.xlsx)"""
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from io import BytesIO
        import re as _re

        # openpyxl 不允许写入 XML 非法控制字符（\x00-\x08 \x0b \x0c \x0e-\x1f），
        # 雷达等来源的数据可能带脏字符，统一清洗
        _ILLEGAL_XML_RE = _re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
        _clean = lambda v: _ILLEGAL_XML_RE.sub("", v) if isinstance(v, str) else v

        callsign = _req_str("callsign")
        adep = _req_str("adep")
        adest = _req_str("adest")
        dof = _req_date("dof")
        dof_from = _req_date("dof_from")
        dof_to = _req_date("dof_to")
        airport = _req_str("airport")
        route = _req_str("route")
        source_message_type = _req_str("source_message_type")
        flight_rule = _req_str("flight_rule")
        handover_pt = _req_str("handover_pt")
        region = _req_str("region")

        records = db.query_flight_plans(
            callsign=callsign,
            adep=adep,
            adest=adest,
            dof=dof,
            dof_from=dof_from,
            dof_to=dof_to,
            airport=airport,
            route=route,
            source_message_type=source_message_type,
            flight_rule=flight_rule,
            handover_pt=handover_pt,
            region=region,
            limit=10000,
            offset=0,
        )

        wb = Workbook()
        ws = wb.active
        ws.title = "飞行计划"

        headers = ["ID", "航班号", "属地", "规则与种类", "移交点", "机型", "DOF",
                   "起飞地", "ETD", "ATD", "目的地", "ETA", "ATA",
                   "跑道", "飞行程序", "进终端", "出终端", "终端时长", "航路", "报文", "报文时间"]
        hdr_font = Font(bold=True, color="FFFFFF", size=11)
        hdr_fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
        thin_border = Border(
            left=Side(style="thin", color="D1D5DB"),
            right=Side(style="thin", color="D1D5DB"),
            top=Side(style="thin", color="D1D5DB"),
            bottom=Side(style="thin", color="D1D5DB"),
        )

        for col, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=h)
            cell.font = hdr_font
            cell.fill = hdr_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = thin_border

        for row_idx, rec in enumerate(records, 2):
            rec = {k: _clean(v) for k, v in rec.items()}
            ws.cell(row=row_idx, column=1, value=rec.get("id", ""))
            ws.cell(row=row_idx, column=2, value=rec.get("callsign", ""))
            ws.cell(row=row_idx, column=3, value=rec.get("region", ""))
            ws.cell(row=row_idx, column=4, value=rec.get("flight_rule", ""))
            ws.cell(row=row_idx, column=5, value=rec.get("handover_pt", ""))
            ws.cell(row=row_idx, column=6, value=rec.get("aircraft_type", ""))
            ws.cell(row=row_idx, column=7, value=_safe_date(rec.get("dof")))
            ws.cell(row=row_idx, column=8, value=rec.get("adep", ""))
            ws.cell(row=row_idx, column=9, value=_safe_dt(rec.get("etd")))
            ws.cell(row=row_idx, column=10, value=_safe_dt(rec.get("atd")))
            ws.cell(row=row_idx, column=11, value=rec.get("adest", ""))
            ws.cell(row=row_idx, column=12, value=_safe_dt(rec.get("eta")))
            ws.cell(row=row_idx, column=13, value=_safe_dt(rec.get("ata")))
            ws.cell(row=row_idx, column=14, value=rec.get("runway", ""))
            ws.cell(row=row_idx, column=15, value=rec.get("flight_procedure", ""))
            ws.cell(row=row_idx, column=16, value=_safe_dt(rec.get("entry_time")))
            ws.cell(row=row_idx, column=17, value=_safe_dt(rec.get("exit_time")))
            tft = rec.get("terminal_flight_time")
            ws.cell(row=row_idx, column=18,
                    value=(f"{int(tft)//60}m {int(tft)%60}s" if tft else ""))
            ws.cell(row=row_idx, column=19, value=rec.get("route", ""))
            ws.cell(row=row_idx, column=20, value=rec.get("message_types", ""))
            ws.cell(row=row_idx, column=21, value=_safe_dt(rec.get("last_message_time")))
            for col in range(1, 22):
                ws.cell(row=row_idx, column=col).border = thin_border
                ws.cell(row=row_idx, column=col).alignment = Alignment(vertical="center")

        col_widths = [6, 14, 8, 10, 12, 12, 10, 8, 12, 8, 16, 16, 10, 16, 16, 12, 12, 12, 50, 10, 16]
        for i, w in enumerate(col_widths, 1):
            # column letter (A-Z, AA, AB...)
            letter = ""
            n = i
            while n > 0:
                n -= 1
                letter = chr(65 + n % 26) + letter
                n //= 26
            ws.column_dimensions[letter].width = w

        out = BytesIO()
        wb.save(out)
        out.seek(0)
        return out.getvalue(), 200, {
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": f"attachment; filename=flight_plans_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.xlsx",
        }


    # ── 辅助 ──

    def _safe_date(v: Any) -> str:
        return str(v)[:10] if v else ""

    def _safe_dt(v: Any) -> str:
        return str(v)[:16] if v else ""

    def _extract_sender(raw_text: str) -> str:
        """从 AFTN 报文中提取发报地址"""
        if not raw_text:
            return ""
        parts = raw_text.split()
        for i, p in enumerate(parts):
            if p in ("FF", "GG") and i + 3 < len(parts):
                cand = parts[i + 3].upper()
                if len(cand) in (7, 8) and cand.isalpha():
                    return cand
        return ""

    # ── 辅助 ──────────────────────────────────────────────────

    def _req_str(key: str) -> Optional[str]:
        v = request.args.get(key, "").strip()
        return v if v else None

    def _req_date(key: str) -> Optional[date]:
        v = request.args.get(key, "").strip()
        if not v:
            return None
        try:
            return date.fromisoformat(v)
        except ValueError:
            return None

    def _parse_plan_from_json(data: dict[str, Any]) -> FlightPlan:
        def _dt(v: Any) -> datetime | None:
            if not v:
                return None
            if isinstance(v, datetime):
                return v
            for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    return datetime.strptime(str(v)[:19], fmt)
                except ValueError:
                    continue
            return None

        def _d(v: Any) -> date | None:
            if not v:
                return None
            if isinstance(v, date):
                return v
            for fmt in ("%Y-%m-%d",):
                try:
                    return datetime.strptime(str(v)[:10], fmt).date()
                except ValueError:
                    continue
            return None

        return FlightPlan(
            id=int(data.get("id") or 0),
            callsign=str(data.get("callsign") or "").strip().upper(),
            ssr=str(data.get("ssr") or "").strip().upper(),
            aircraft_type=str(data.get("aircraft_type") or "").strip().upper(),
            dof=_d(data.get("dof")),
            adep=str(data.get("adep") or "").strip().upper(),
            etd=_dt(data.get("etd")),
            atd=_dt(data.get("atd")),
            adest=str(data.get("adest") or "").strip().upper(),
            eta=_dt(data.get("eta")),
            ata=_dt(data.get("ata")),
            route=str(data.get("route") or "").strip().upper(),
            source_message_type=str(data.get("source_message_type") or "MANUAL"),
            last_message_time=_dt(data.get("last_message_time")),
            raw_message_text=str(data.get("raw_message_text") or ""),
        )

    # ── 语音数据 ──────────────────────────────────────────

    _SECTOR_CODE_TO_SHORT = {
        "ZGJDTM01": "HN",
        "ZGJDTM02": "HE",
        "ZGJDTM03": "ARW",
        "ZGJDTM04": "AS",
        "ZGJDTM05": "AD",
        "ZGJDTM06": "ASL",
        "ZGJDTM07": "ARE",
    }

    # ══════════════════════════════════════════════════════════
    # 时段流量（hourly_traffic）
    # ══════════════════════════════════════════════════════════
    @app.route("/api/hourly_traffic")
    def api_hourly_traffic():
        """查询某月（YYYY-MM）的时段流量记录"""
        month = _req_str("month") or datetime.utcnow().strftime("%Y-%m")
        if len(month) != 7 or month[4] != "-" or not month[:4].isdigit() or not month[5:].isdigit():
            return jsonify({"error": "月份格式应为 YYYY-MM"}), 400
        rows = db.query_hourly_traffic(month)
        return jsonify({"month": month, "rows": rows})

    @app.route("/api/hourly_traffic/export", methods=["POST"])
    def api_hourly_traffic_export():
        """导出某月时段流量为 xlsx"""
        body = request.get_json() or {}
        month = str(body.get("month", ""))
        if len(month) != 7 or month[4] != "-":
            return jsonify({"error": "月份格式应为 YYYY-MM"}), 400
        rows = db.query_hourly_traffic(month)
        header = ["时段", "TM01", "TM02", "TM03", "TM04", "TM05", "TM06", "TM07",
                  "ZGSZ出港", "ZGSZ进港", "ZGSZ使用跑道",
                  "ZGSD出港", "ZGSD进港", "ZGSD使用跑道",
                  "VMMC出港", "VMMC进港", "VMMC使用跑道",
                  "ZGNT进出港", "ZGUH进出港"]
        sheet = [header]
        for r in rows:
            sheet.append([r["hour"], r["tm01"], r["tm02"], r["tm03"], r["tm04"],
                          r["tm05"], r["tm06"], r["tm07"],
                          r["zgsz_dep"], r["zgsz_arr"], r["zgsz_runway"],
                          r["zgsd_dep"], r["zgsd_arr"], r["zgsd_runway"],
                          r["vmmc_dep"], r["vmmc_arr"], r["vmmc_runway"],
                          r["zgnt"], r["zguh"]])
        xlsx_buf = make_xlsx([{"name": "时段流量", "rows": sheet}])
        return send_file(
            xlsx_buf,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=f"时段流量_{month}.xlsx",
        )

    @app.route("/api/voice/status")
    def api_voice_status():
        """返回语音通道状态（含 ASR 文本）"""
        if voice_receiver is None:
            return jsonify({"enabled": False, "channels": []})
        channels = voice_receiver.get_status()

        # 附带 ASR 语音识别文本（ASR 使用短扇区名如 ARW/ARE，需映射）
        if asr_receiver is not None:
            asr_all = asr_receiver.get_latest_asr_all()
            for ch in channels:
                code = ch.get("sector_code", "")
                # 尝试精确匹配
                asr_entry = asr_all.get(code)
                # 尝试短名称匹配
                if not asr_entry:
                    short_name = _SECTOR_CODE_TO_SHORT.get(code)
                    if short_name and short_name in asr_all:
                        asr_entry = asr_all[short_name]
                if asr_entry:
                    ch["asr_text"] = asr_entry.get("processedCommand", "")
                    ch["asr_callsign"] = asr_entry.get("callsign", "")
                    ch["asr_speaker"] = asr_entry.get("speaker", "")
                    ch["asr_wavbegintime"] = asr_entry.get("wavbegintime", "")

        return jsonify({
            "enabled": True,
            "playing": voice_receiver.get_playing_channel(),
            "channels": channels,
        })

    @app.route("/api/voice/select", methods=["POST"])
    def api_voice_select():
        """选择播放通道"""
        if voice_receiver is None:
            return jsonify({"error": "voice not enabled"}), 400
        body = request.get_json(silent=True) or {}
        channel = body.get("channel", -1)
        ok = voice_receiver.select_channel(channel)
        if not ok:
            return jsonify({"error": "invalid channel"}), 400
        return jsonify({"ok": True, "channel": channel})

    _voice_config = {
        "flight_count_max": config.voice_data.flight_count_max if hasattr(config, "voice_data") else 18,
    }

    @app.route("/api/voice/config")
    def api_voice_config():
        """返回语音配置参数"""
        return jsonify(_voice_config)

    def _voice_duration_agg(mode: str, channel_id: int, terminal_code: str):
        """月度/年度扇区负荷聚合

        month: 返回该月每天的 [通话秒数, 架次]（长度=当月天数）
        year:  返回该年每月的 [通话秒数, 架次]（长度=12）
        架次使用静态扇区合并（子扇区 callsign 并入父扇区去重）。
        """
        from .voice_receiver import SECTOR_MERGE_RULES as _MERGE
        import calendar as _cal

        # 目标扇区 + 合并子扇区
        merged_codes = [terminal_code] if terminal_code else []
        if terminal_code:
            merged_codes += [k for k, v in _MERGE.items() if v == terminal_code]

        if mode == "month":
            month = request.args.get("month", "") or datetime.utcnow().strftime("%Y-%m")
            if len(month) != 7 or month[4] != "-":
                return jsonify({"error": "月份格式应为 YYYY-MM"}), 400
            year, mon = int(month[:4]), int(month[5:7])
            ndays = _cal.monthrange(year, mon)[1]
            labels = [f"{year:04d}-{mon:02d}-{d:02d}" for d in range(1, ndays + 1)]
            period = month
        else:
            year = request.args.get("year", "") or str(datetime.utcnow().year)
            if len(year) != 4 or not year.isdigit():
                return jsonify({"error": "年份格式应为 YYYY"}), 400
            labels = [f"{year}-{m:02d}" for m in range(1, 13)]
            period = year

        dur_map = {}
        try:
            # 改用 ASR 识别数据聚合通话时长（发射端不稳定，语音通道时长不可靠）
            asr_sector = _SECTOR_CODE_TO_SHORT.get(terminal_code, "")
            if asr_sector:
                for r in db.agg_asr_duration(asr_sector, mode, period):
                    dur_map[r["key"]] = r["seconds"]
        except Exception:
            logger.exception("语音时长聚合失败")

        flt_map = {}
        if merged_codes:
            try:
                for r in db.agg_sector_traffic(merged_codes, mode, period):
                    flt_map[r["key"]] = r["n"]
            except Exception:
                logger.exception("扇区架次聚合失败")

        duration = [dur_map.get(k, 0) for k in labels]
        flight_count = [flt_map.get(k, 0) for k in labels]
        return jsonify({
            "mode": mode,
            "period": period,
            "labels": labels,
            "channel": channel_id,
            "terminal_code": terminal_code,
            "duration": duration,
            "flight_count": flight_count,
        })

    @app.route("/api/voice/duration")
    def api_voice_duration():
        """返回指定通道在指定日期的 144 个通话时长 + 扇区飞行架次（含扇区合并）

        Query params:
            include_yesterday: 1 时额外返回昨日参考数据
        """
        if voice_receiver is None:
            return jsonify({"error": "voice not enabled"}), 400
        date_str = request.args.get("date", datetime.utcnow().strftime("%Y-%m-%d"))
        channel_str = request.args.get("channel", "38")
        try:
            channel_id = int(channel_str)
        except (ValueError, TypeError):
            return jsonify({"error": "invalid channel"}), 400

        # 通道号 → 终端扇区代码
        from .voice_receiver import CHANNEL_SECTORS, SECTOR_MERGE_RULES
        terminal_code = CHANNEL_SECTORS.get(channel_id, "")

        # ── 月度 / 年度负荷聚合 ──
        mode = request.args.get("mode", "day")
        if mode in ("month", "year"):
            return _voice_duration_agg(mode, channel_id, terminal_code)

        # 语音时长（改用 ASR 识别数据的 duration 字段，替代语音通道 VAD 时长——发射端不稳定）
        asr_sector = _SECTOR_CODE_TO_SHORT.get(terminal_code, "")
        if asr_sector:
            duration_data = db.get_asr_duration_10min(date_str, asr_sector)
        else:
            duration_data = voice_receiver.get_channel_duration(date_str, channel_id)

        # 构建通话活动映射（所有扇区）
        voice_active_map = voice_receiver.build_voice_activity_map(date_str)

        # 扇区飞行架次（10 分钟粒度）— 考虑合并去重
        flight_data = []
        if terminal_code:
            try:
                flight_data = db.get_merged_sector_traffic_10min(
                    date_str, terminal_code, voice_active_map, SECTOR_MERGE_RULES
                )
            except Exception:
                pass

        # raw 架次（合并前，供参考/调试）
        raw_flight_data = []
        if terminal_code:
            try:
                raw_flight_data = db.query_sector_traffic_10min(date_str, terminal_code)
            except Exception:
                pass

        result = {
            "date": date_str,
            "channel": channel_id,
            "terminal_code": terminal_code,
            "duration": duration_data,
            "flight_count": flight_data,
            "flight_count_raw": raw_flight_data,
            "flight_count_max": _voice_config["flight_count_max"],
        }

        # 昨日参考数据
        include_yesterday = request.args.get("include_yesterday", "0") == "1"
        if include_yesterday:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                yesterday_str = (dt - timedelta(days=1)).strftime("%Y-%m-%d")
                if asr_sector:
                    result["yesterday_duration"] = db.get_asr_duration_10min(yesterday_str, asr_sector)
                else:
                    result["yesterday_duration"] = voice_receiver.get_channel_duration(yesterday_str, channel_id)

                # 昨日也要考虑合并
                yesterday_voice_map = voice_receiver.build_voice_activity_map(yesterday_str)
                yesterday_flight = []
                if terminal_code:
                    try:
                        yesterday_flight = db.get_merged_sector_traffic_10min(
                            yesterday_str, terminal_code, yesterday_voice_map, SECTOR_MERGE_RULES
                        )
                    except Exception:
                        pass
                result["yesterday_flight_count"] = yesterday_flight
            except Exception:
                pass

        return jsonify(result)

    @app.route("/api/cloud-cover")
    def api_cloud_cover():
        """返回指定日期的云量数据（24小时）"""
        date_str = request.args.get("date", datetime.utcnow().strftime("%Y-%m-%d"))
        from .wx_cloud import CLOUD_COLORS
        data = db.get_cloud_cover_day(date_str)
        result = {
            "date": date_str,
            "hours": data,
            "colors": CLOUD_COLORS,
        }
        return jsonify(result)

    @app.route("/api/cloud-cover/monthly")
    def api_cloud_cover_monthly():
        """返回指定年月每日云量数据（按月查看）"""
        import calendar
        now_utc = datetime.utcnow()
        try:
            year = int(request.args.get("year", now_utc.year))
            month = int(request.args.get("month", now_utc.month))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid year/month"}), 400
        if month < 1 or month > 12:
            return jsonify({"error": "month out of range"}), 400
        _, last_day = calendar.monthrange(year, month)
        from .wx_cloud import CLOUD_COLORS, CLOUD_LEVELS
        data = db.get_cloud_cover_month(year, month)
        # 转为有序数组
        days_list = []
        for day in range(1, last_day + 1):
            d = f"{year:04d}-{month:02d}-{day:02d}"
            days_list.append(data.get(d, {
                "date": d,
                "daily_avg_kb": 0,
                "hour_count": 0,
                "hours": [None] * 24,
            }))
        result = {
            "year": year,
            "month": month,
            "total_days": last_day,
            "days": days_list,
            "colors": CLOUD_COLORS,
            "levels": CLOUD_LEVELS,
        }
        return jsonify(result)

    @app.route("/api/cloud-cover/backfill")
    def api_cloud_cover_backfill():
        """检查天气图挂载盘是否挂载；若已挂载则补全指定年月的云量数据"""
        now_utc = datetime.utcnow()
        try:
            year = int(request.args.get("year", now_utc.year))
            month = int(request.args.get("month", now_utc.month))
        except (ValueError, TypeError):
            return jsonify({"error": "invalid year/month"}), 400
        if month < 1 or month > 12:
            return jsonify({"error": "month out of range"}), 400
        from .wx_cloud import backfill_month
        result = backfill_month(db, year, month)
        result.update({"year": year, "month": month})
        return jsonify(result)

    @app.route("/api/weather/cloud-cover")
    def api_weather_cloud_cover():
        """兼容旧版"""
        return api_cloud_cover()

    # ── 气象雷达拼图叠加（中央气象台雷达云图）──────────────────

    def _cloud_mosaic_dir() -> Path:
        from .cloud_mosaic import resolve_cloud_dir
        return resolve_cloud_dir(_config_file, getattr(config, "cloud_map_dir", None))

    def _cloud_lookback() -> int:
        """回找窗口（分钟），可用 config.cloud_map.lookback_min 覆盖"""
        try:
            return max(1, int(getattr(config, "cloud_map_lookback_min", 20)))
        except (TypeError, ValueError):
            return 20

    @app.route("/api/cloud_mosaic/latest")
    def api_cloud_mosaic_latest():
        """实时模式：返回当前可用回波元数据（含地理配准与裁剪参数）

        仅当最近 lookback 分钟（默认 20）内存在回波文件时 available=true，
        否则前端不叠加显示（避免投影过期回波）。
        """
        from .cloud_mosaic import latest_meta
        return jsonify(latest_meta(_cloud_mosaic_dir(), _cloud_lookback()))

    @app.route("/api/cloud_mosaic/at")
    def api_cloud_mosaic_at():
        """回放模式：返回指定 UTC 时刻可用的回波元数据（ts 为 UTC epoch 秒）"""
        from .cloud_mosaic import meta_for_time
        try:
            ts = float(request.args.get("ts", ""))
        except (TypeError, ValueError):
            return jsonify({"error": "invalid ts"}), 400
        return jsonify(meta_for_time(_cloud_mosaic_dir(), ts, _cloud_lookback()))

    @app.route("/api/cloud_mosaic/image")
    def api_cloud_mosaic_image():
        """返回回波透明层 PNG

        ?ts=<epoch> 精确定位该时刻的文件（回放/历史，可长缓存）；
        不带 ts 时取当前可用的最新回波（实时，不缓存）。
        """
        from .cloud_mosaic import exact_file, find_echo_file, bt_now
        cloud_dir = _cloud_mosaic_dir()

        ts_arg = request.args.get("ts", "")
        if ts_arg:
            try:
                src = exact_file(cloud_dir, float(ts_arg))
            except (TypeError, ValueError):
                return jsonify({"error": "invalid ts"}), 400
            if src is None:
                return jsonify({"error": "no echo image at ts"}), 404
            return send_file(str(src), mimetype="image/png")

        src, _bt = find_echo_file(cloud_dir, bt_now(), _cloud_lookback())
        if src is None:
            return jsonify({"error": "no recent cloud png"}), 404
        return send_file(str(src), mimetype="image/png")

    @app.route("/api/voice/stream")
    def api_voice_stream():
        """SSE 端点：流式推送选中通道的 PCM 音频数据给浏览器"""
        if voice_receiver is None:
            return jsonify({"error": "voice not enabled"}), 400
        channel_str = request.args.get("channel", "")
        try:
            channel_id = int(channel_str)
        except (ValueError, TypeError):
            return jsonify({"error": "invalid channel"}), 400

        from .voice_receiver import make_wav

        def generate():
            seq_sent = -1
            while True:
                items = voice_receiver.wait_pcm_data(channel_id, timeout=1.0)
                if items is None:
                    # 超时，发送心跳保持连接
                    yield ": heartbeat\n\n"
                    continue
                for seq, pcm_data in items:
                    if seq <= seq_sent:
                        continue
                    seq_sent = seq
                    # PCM16 → WAV → base64
                    wav_data = make_wav(pcm_data, sample_rate=8000)
                    b64 = base64.b64encode(wav_data).decode("ascii")
                    yield f"data: {b64}\n\n"

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.route("/api/voice/stop", methods=["POST"])
    def api_voice_stop():
        """停止播放"""
        if voice_receiver is None:
            return jsonify({"error": "voice not enabled"}), 400
        voice_receiver.select_channel(-1)
        return jsonify({"ok": True})

    # ── ASR 语音识别文本 ─────────────────────────────────

    @app.route("/api/asr/status")
    def api_asr_status():
        """返回 ASR 接收器状态"""
        if asr_receiver is None:
            return jsonify({"enabled": False})
        return jsonify({
            "enabled": True,
            "latest": asr_receiver.get_latest_asr_all(),
            "stats": asr_receiver.get_stats(),
        })

    @app.route("/api/asr/records")
    def api_asr_records():
        """查询 ASR 历史记录"""
        sector = _req_str("sector")
        date_from = _req_str("date_from")
        date_to = _req_str("date_to")
        callsign = _req_str("callsign")
        limit = request.args.get("limit", 100, type=int)
        offset = request.args.get("offset", 0, type=int)

        max_records = min(limit, 50000)
        records = db.query_asr_text(
            sector=sector,
            date_from=date_from,
            date_to=date_to,
            callsign=callsign,
            limit=max_records,
            offset=offset,
        )
        # 如果精确查询没结果，尝试用短名再查一次
        if sector and not records:
            short_name = _SECTOR_CODE_TO_SHORT.get(sector)
            if short_name:
                records = db.query_asr_text(
                    sector=short_name,
                    date_from=date_from,
                    date_to=date_to,
                    callsign=callsign,
                    limit=max_records,
                    offset=offset,
                )
                total = db.count_asr_text(
                    sector=short_name,
                    date_from=date_from,
                    date_to=date_to,
                    callsign=callsign,
                )
                return jsonify({"total": total, "records": records})

        total = db.count_asr_text(
            sector=sector,
            date_from=date_from,
            date_to=date_to,
            callsign=callsign,
        )
        return jsonify({"total": total, "records": records})

    @app.route("/api/asr/replay")
    def api_asr_replay():
        """回放用：按时间 + 扇区列表查询正在进行的语音记录

        参数：sector=ZGJDTM01,ZGJDTM03（逗号分隔，可多选；兼容单个短名 HN/HE/...）、
              date=YYYY-MM-DD、time=HH:MM:SS（UTC）
        返回该时刻正在通话（或 2 秒内即将开始）的 ASR 记录，含转换后的 wavfilepath；
        每条记录附带 sector_code 字段标明所属扇区代码
        """
        raw = _req_str("sector") or ""
        sectors = [s.strip().upper() for s in raw.split(",") if s.strip()]
        date_str = _req_str("date") or ""
        time_str = _req_str("time") or ""
        window = request.args.get("window", 5, type=float)
        if not sectors or not date_str or not time_str:
            return jsonify([])
        t_str = f"{date_str} {time_str}"
        result = []
        for code in sectors:
            # 扇区代码 → ASR 短名（找不到就原样用）
            short_name = _SECTOR_CODE_TO_SHORT.get(code, code)
            records = db.query_asr_for_replay(
                short_name, t_str, lookback=window, lookahead=window
            )
            for d in records:
                d = dict(d)
                d["sector_code"] = code
                result.append(d)
        # 按开始时间排序（wavbegintime 为空时用 received_at 兜底）
        result.sort(key=lambda r: (r.get("wavbegintime") or r.get("received_at") or ""))
        return jsonify(result)

    from .exchange import register_exchange, find_voice
    register_exchange(app, db, radar_history_store, _ai_token_valid)

    @app.route("/api/asr/wav")
    def api_asr_wav():
        """播放 ASR 语音文件：path=file:///mnt/asr-cmdwav/...（挂载目录映射）"""
        path = request.args.get("path", "")
        try:
            full = find_voice(path)
        except ValueError:
            return jsonify({"error": "路径无效"}), 400
        if not full:
            return jsonify({"error": "语音文件不存在"}), 404
        return send_file(str(full), mimetype="audio/wav", conditional=True)

    # ── 禁用浏览器缓存 API 响应 ──────────────────────────
    @app.after_request
    def _no_cache(response):
        # 例外：带 ts 的历史回波图内容固定不变，允许长缓存
        if request.path == "/api/cloud_mosaic/image" and request.args.get("ts"):
            response.headers["Cache-Control"] = "public, max-age=86400"
            response.headers.pop("Pragma", None)
            response.headers.pop("Expires", None)
            return response
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    return app
