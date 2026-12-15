import json
import unittest
from datetime import date
from types import SimpleNamespace

from aftn_web.database import Database
from aftn_web.ingest import Frames, Inbox
from aftn_web.mcp_server import MCPServer
from aftn_web.webapp import create_app


class Ingestion(unittest.TestCase):
    def test_interleaved(self):
        f = Frames()
        self.assertEqual(list(f.feed("a", "ab", 0)), [])
        self.assertEqual(list(f.feed("b", "B\x03", 1)), ["B"])
        self.assertEqual(list(f.feed("a", "c\x03D\x03", 2)), ["abc", "D"])

    def test_limits(self):
        f = Frames(limit=3)
        self.assertEqual(list(f.feed(1, "ok\x03xxxx", 0)), ["ok"])
        self.assertEqual(list(f.feed(1, "z\x03end\x03", 1)), ["end"])
        list(f.feed(1, "x", 2))
        self.assertEqual(list(f.feed(1, "new\x03", 40)), ["new"])
        self.assertEqual(f.discarded, 2)

    def test_drain(self):
        seen = []
        inbox = Inbox(lambda x, t: seen.append(x), Frames(), 2)
        for i in range(3):
            inbox.submit(i)
        inbox.worker.start()
        inbox.stop()
        self.assertEqual(seen, [0, 1])
        self.assertEqual(inbox.status()["dropped"], 1)


class Plans(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.conn = self.db._get_conn()
        self.addCleanup(self.conn.close)
        self.day = "2026-12-14"
        self.plan("10")

    def plan(self, etd):
        with self.conn:
            self.conn.execute("""INSERT INTO flight_plans
                (callsign,adep,adest,dof,etd,created_at,updated_at,route)
                VALUES ('TEST1','AAAA','BBBB',?,?,'','','OLD')""", (self.day, etd))

    def change(self, day=14):
        return self.db.update_chg_route("TEST1", "AAAA", "BBBB", date(2026,12,day), "")

    def test_exact(self):
        self.assertFalse(self.change(13))
        self.assertTrue(self.change())

    def test_ambiguous(self):
        self.plan("11")
        self.assertFalse(self.change())

    def test_inactive(self):
        for field in ["message_types='CNL'", "message_types='',ata='12'"]:
            with self.conn:
                self.conn.execute("UPDATE flight_plans SET " + field)
            self.assertFalse(self.change())

    def test_snapshot(self):
        self.db.save_voice_snapshot([(self.day, 1, 0, 2), (self.day, 1, 1, 3)])
        self.db.save_voice_snapshot([(self.day, 1, 0, 4)])
        self.assertEqual(self.db.load_voice_durations(self.day, 1)[:2], [4, 3])

    def test_mcp(self):
        server = MCPServer()
        server.db = self.db
        reply = server._handle_tool_call("daily_flight_report", dict(day=self.day, callsign="test1"))
        self.assertEqual(json.loads(reply["content"][0]["text"])["plans"][0]["route"], "OLD")

    def test_web(self):
        app = create_app(SimpleNamespace(config_file=""), self.db)
        client = app.test_client()
        self.assertIn(b"v4.2.1", client.get("/").data)
        self.assertEqual(client.get("/operations?day=invalid").status_code, 400)
        self.assertIn(b"OLD", client.get("/operations?day="+self.day+"&callsign=test1").data)
        self.assertEqual(client.get("/api/aftn_health").status_code, 503)
        app.extensions["aftn_status"] = lambda: dict(alive=True)
        self.assertTrue(client.get("/api/aftn_health").json["alive"])
