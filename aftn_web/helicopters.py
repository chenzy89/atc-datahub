"""只为雷达显示分类，不回写飞行计划或历史文件。"""
import json
import logging
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


_library = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf8"))
_codes = frozenset(_library["helicopters"] + _library["additional"])


def _code(field):
    return re.sub(r"^\d{1,2}", "", (field or "").upper().split("/")[0].strip()).replace("-", "")


def is_helicopter(field):
    return _code(field) in _codes


def slow_since(start, previous, now, height, speed):
    if height is None or speed is None or not (30 < height < 600 and 0 < speed < 160):
        return None
    return start if start is not None and 0 <= now - previous <= 10 else now


def _plans(db, names, start, end):
    result = defaultdict(list)
    for offset in range(0, len(names), 500):
        batch = names[offset:offset+500]
        marks = ",".join("?" for _ in batch)
        rows = db._get_conn().execute(
            f"""SELECT callsign,adep,adest,dof,aircraft_type,atd,etd,ata,eta
                FROM flight_plans WHERE callsign IN ({marks}) AND dof BETWEEN ? AND ?
                AND aircraft_type<>''""",
            [*batch, (start-timedelta(days=1)).isoformat(), end.isoformat()])
        for row in rows:
            result[row["callsign"]].append(row)
    return result


def _match(rows, ts, dep, dest):
    candidates = []
    for row in rows:
        if any(a and b and a != b for a,b in ((dep,row["adep"]), (dest,row["adest"]))):
            continue
        departure = row["atd"] or row["etd"]
        arrival = row["ata"] or row["eta"]
        same_day = row["dof"] == ts[:10]
        if not same_day and not (departure and arrival and departure <= ts <= arrival):
            continue
        score = (bool(departure and arrival and departure <= ts <= arrival),
                 same_day, bool(dep and row["adep"]), bool(dest and row["adest"]))
        candidates.append((score,_code(row["aircraft_type"])))
    if not candidates:
        return ""
    best = max(candidates)[0]
    codes = {code for score,code in candidates if score == best}
    return codes.pop() if len(codes)==1 else "AMBIGUOUS"


def classify_tracks(db, tracks, history=False, now=None):
    if not tracks:
        return tracks
    now = now or datetime.now(timezone.utc)
    key = "cs" if history else "callsign"
    names = sorted({t[key].strip().upper() for t in tracks if t.get(key)})
    start = end = now.date()
    if history:
        days = {t["ts"][:10] for t in tracks}
        start, end = (datetime.fromisoformat(d).date() for d in (min(days),max(days)))
    try:
        plans = _plans(db,names,start,end)
    except sqlite3.Error:
        logging.getLogger(__name__).exception("机型匹配失败，保留雷达原始数据")
        return tracks
    states = {}
    for t in tracks:
        cs = (t.get(key) or "").strip().upper()
        if history:
            ts = t["ts"][:19].replace("T"," ")
            dep,dest = t.get("ap"),t.get("ad")
        else:
            ts = now.strftime("%Y-%m-%d %H:%M:%S")
            dep,dest = t.get("adep"),t.get("adest")
        code = _match(plans[cs],ts,dep,dest) if cs in plans else ""
        if code in _codes:
            t["heli"] = "fpl"
        if code and code not in {"ZZZZ","UNKN"}:
            continue
        if history:
            ident = cs or t.get("ss")
            if not ident:
                continue
            instant = datetime.fromisoformat(t["ts"].replace("Z","+00:00")).timestamp()
            since,last = states.get(ident,(None,0))
            since = slow_since(since,last,instant,t.get("qh") or t.get("fl"),t.get("sp"))
            states[ident] = since,instant
            seconds = instant-since if since is not None else 0
        else:
            seconds = t.get("slow_seconds",0)
        if seconds >= 60:
            t["heli"] = "estimated"
    return tracks
