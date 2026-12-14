"""Read-only reporting shared by Flask and MCP."""
from datetime import date
import re


def report(db, day, callsign=""):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise ValueError("日期格式应为 YYYY-MM-DD")
    date.fromisoformat(day)
    key = callsign.strip().upper()
    if key and not re.fullmatch("[A-Z0-9-]{1,16}", key):
        raise ValueError("呼号格式错误")
    conn = db._get_conn()
    row = conn.execute("""
        SELECT COUNT(*) AS total,
               COUNT(NULLIF(atd,'')) AS departed, COUNT(NULLIF(ata,'')) AS arrived,
               COUNT(CASE WHEN message_types LIKE '%CNL%' OR source_message_type='CNL'
                          THEN 1 END) AS cancelled
        FROM flight_plans WHERE dof=?
    """, (day,)).fetchone()
    result = dict(row)
    result["day"] = day
    result["summary"] = (
        f"{day} 执飞日共有 {row['total']} 条计划，"
        f"已记录起飞 {row['departed']} 条、落地 {row['arrived']} 条，"
        f"含取消标记 {row['cancelled']} 条。"
    )
    if key:
        plans = conn.execute("""
            SELECT id, callsign, adep, adest, etd, atd, eta, ata, route, handover_pt,
                   message_types FROM flight_plans WHERE dof=? AND callsign=?
            ORDER BY etd, id LIMIT 51
        """, (day, key)).fetchall()
        result["truncated"] = len(plans) > 50
        result["plans"] = [dict(p) for p in plans[:50]]
    return result


def register(app, db):
    from flask import jsonify, render_template, request
    from datetime import datetime, timezone

    @app.route("/operations")
    def operations():
        day = request.args.get("day", datetime.now(timezone.utc).date().isoformat())
        key = request.args.get("callsign", "")
        try:
            data = report(db, day, key)
        except ValueError as exc:
            return str(exc), 400
        return render_template("operations.html", data=data, key=key)

    @app.route("/api/aftn_health")
    def health():
        status = app.extensions.get("aftn_status")
        return jsonify(status()) if status else (jsonify(alive=False), 503)
