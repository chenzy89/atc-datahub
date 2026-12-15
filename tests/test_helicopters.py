import tempfile
import unittest
from pathlib import Path
from datetime import datetime

from aftn_web.database import Database
from aftn_web.parser import AftnParser
from aftn_web.helicopters import classify_tracks, slow_since, is_helicopter


class Helicopters(unittest.TestCase):
    def test_fpl_to_live(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / 'test.db')
            now = datetime(2026,12,15,12,5)
            msg = '(FPL-TEST01-VG-S92/M-S/C-TEST1200-N0090A010 DCT-DEMO0100-DOF/261215)'
            plan = AftnParser().parse(msg, received_at=now).flight_plan
            db.upsert_flight_plan(plan)
            rows = [dict(callsign='TEST01', adep='TEST', adest=dest) for dest in ('DEMO','XXXX')]
            classify_tracks(db, rows, now=now)
            self.assertEqual(rows[0]['heli'],'fpl')
            self.assertNotIn('heli',rows[1])
            db._get_conn().close()

    def test_types(self):
        for code in 'S92 EC25 A139 Z9 H175 H160'.split():
            self.assertTrue(is_helicopter('2' + code + '/M'))
        self.assertFalse(is_helicopter('A320/M'))

    def test_history(self):
        with tempfile.TemporaryDirectory() as root:
            db = Database(Path(root) / 'test.db')
            conn = db._get_conn()
            for day, code in [('2026-01-02','A320/M'),('2026-01-03','A139/M')]:
                conn.execute("""INSERT INTO flight_plans(callsign,dof,aircraft_type,created_at,updated_at)
                              VALUES ('TEST',?,?,?,?)""", (day,code,day,day))
            pts = [dict(cs=cs, ts=f'2026-01-0{day}T12:{t//60:02}:{t%60:02}.000Z',
                        fl=250, sp=120) for cs,day in [('TEST',2),('TEST',3),('NONE',3)]
                   for t in range(0,65,4)]
            classify_tracks(db,pts,history=True)
            self.assertFalse(pts[16].get('heli'))
            self.assertEqual(pts[17]['heli'],'fpl')
            self.assertFalse(pts[-3].get('heli'))
            self.assertEqual(pts[-2]['heli'],'estimated')
            live=[dict(callsign='TEST',slow_seconds=90)]
            classify_tracks(db,live,now=datetime(2026,1,2,12))
            self.assertFalse(live[0].get('heli'))
            conn.close()

    def test_limits(self):
        for height,speed in [(600,100),(200,160),(30,40),(100,None)]:
            self.assertIsNone(slow_since(1,61,65,height,speed))
        self.assertEqual(slow_since(1,61,75,300,120),75)
