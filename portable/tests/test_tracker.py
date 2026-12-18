import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from activity_tracker_portable.store import Store
from activity_tracker_portable.server import handler_for
from activity_tracker_portable.foreground import plan

class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "tracker.db")

    def test_backup_roundtrip_merge_and_unknown_duration(self):
        s = self.store
        s.put("entries", {"id": "e1", "date": "2026-12-17", "subject": "Game", "intention": "unclassified", "minutes": None})
        s.preferences({"timezone": "UTC"})
        backup = s.export()
        other = Store(Path(self.temp.name) / "other.db")
        self.assertEqual(other.import_backup(backup)["inserted"], 1)
        self.assertEqual(other.export(), backup)
        self.assertEqual(other.import_backup(backup)["inserted"], 0)
        self.assertEqual(other.activity_report("2026-12-17", "2026-12-17")["journalOnly"], 1)
        self.assertEqual(other.activity_report("2026-12-17", "2026-12-17")["knownMinutes"], 0)

    def test_invalid_import_is_atomic(self):
        data = {"schemaVersion": 1, "entries": [
            {"id": "e1", "date": "2026-12-17", "subject": "Game", "intention": "planned"},
            {"id": "e2", "date": "2026-02-30", "subject": "Bad", "intention": "planned"}]}
        with self.assertRaises(ValueError):
            self.store.import_backup(data)
        self.assertEqual(self.store.list("entries"), [])

    def test_custom_fields(self):
        s = self.store
        s.put("games", {"id": "g", "name": "Game", "tier": "main"})
        s.put("fieldDefinitions", {"key": "done", "displayName": "Done", "fieldType": "boolean", "recordType": "game"})
        with self.assertRaises(ValueError):
            s.set_custom_fields("game", "g", {"done": "yes"})
        s.set_custom_fields("game", "g", {"done": True})
        self.assertTrue(s.get("games", "g")["customFields"]["done"])
        self.assertTrue(s.list("customFieldValues")[0]["value"])

    def test_http(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.store))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        with urlopen(base + "/") as r:
            self.assertIn(b"Activity Tracker", r.read())
        body = {"collection": "entries", "create": True, "record": {
            "id": "e", "date": "2026-12-17", "subject": "Game", "intention": "planned", "minutes": 5}}
        req = Request(base + "/api/record", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urlopen(req) as r:
            self.assertEqual(json.load(r)["id"], "e")
        with urlopen(base + "/api/backup") as r:
            self.assertEqual(len(json.load(r)["entries"]), 1)
        req = Request(base + "/api/state", headers={"Origin": "https://example.org"})
        with self.assertRaises(HTTPError) as caught:
            urlopen(req)
        self.assertEqual(caught.exception.code, 403)

    def test_foreground_increment_and_edit_protection(self):
        data = {"schema_version": 2, "source": "windows_foreground_tracker",
                "tracking_started_at": "2026-12-17T08:00:00-05:00",
                "exported_at": "2026-12-17T09:00:00-05:00",
                "days": [{"date": "2026-12-17", "programs": [
                    {"executable": "brave.exe", "seconds": 120, "browser_domains": [{"hostname": "example.org", "seconds": 120}]}]}]}
        changes, warnings = plan(self.store, data)
        self.assertFalse(warnings)
        self.store.put("entries", changes[0])
        self.assertEqual(plan(self.store, data)[0], [])
        data["exported_at"] = "2026-12-17T10:00:00-05:00"
        data["days"][0]["programs"][0]["seconds"] = 180
        changes, _ = plan(self.store, data)
        self.assertEqual(changes[0]["minutes"], 3)
        edited = self.store.list("entries")[0]
        edited["subject"] = "Manual edit"
        self.store.put("entries", edited)
        changes, warnings = plan(self.store, data)
        self.assertFalse(changes)
        self.assertTrue(warnings)

    def test_foreground_overlap(self):
        self.store.put("entries", {"id": "foreground-old", "date": "2026-12-17",
                       "subject": "Imported", "intention": "unclassified"})
        data = {"schema_version": 2, "source": "windows_foreground_tracker",
                "tracking_started_at": "2026-12-17T08:00:00-05:00",
                "exported_at": "2026-12-17T09:00:00-05:00",
                "days": [{"date": "2026-12-17", "programs": [{"executable": "SoC.exe", "seconds": 120}]}]}
        changes, warnings = plan(self.store, data)
        self.assertFalse(changes)
        self.assertTrue(warnings)
        self.assertEqual(len(plan(self.store, data, allow_overlap=True)[0]), 1)

class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_tools(self):
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError:
            self.skipTest("Install requirements-mcp.txt to test MCP")
        with tempfile.TemporaryDirectory() as d:
            params = StdioServerParameters(command=sys.executable,
                args=["-m", "activity_tracker_portable.mcp_server", "--db", str(Path(d) / "mcp.db")],
                env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    self.assertIn("create_session", [t.name for t in tools.tools])
                    result = await session.call_tool("create_session", {"date": "2026-12-17",
                        "subject": "Test", "intention": "planned", "minutes": 5, "id": "test"})
                    self.assertFalse(result.isError)
                    result = await session.call_tool("activity_report", {"start": "2026-12-17", "end": "2026-12-17"})
                    self.assertFalse(result.isError)
                    self.assertIn("5", str(result.content))

if __name__ == "__main__":
    unittest.main()
