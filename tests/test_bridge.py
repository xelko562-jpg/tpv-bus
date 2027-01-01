import json
import tempfile
import unittest
from pathlib import Path

from backend import app, demo_bridge


class DemoBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db = app.DB
        self.previous_catalog = app.DEMO_CATALOG
        app.DB = Path(self.temp.name) / "test.sqlite3"
        app.DEMO_CATALOG = Path(self.temp.name) / "demo-catalog.json"
        app.DEMO_CATALOG.touch()
        app.initialize()
        demo_bridge.panel = app

    def tearDown(self):
        app.DB = self.previous_db
        app.DEMO_CATALOG = self.previous_catalog
        self.temp.cleanup()

    def test_demo_sale_and_closing_are_stored_without_real_terminal(self):
        with app.connect() as c:
            for name in ("A", "B"):
                app.change(c, "/api/stops", dict(name=name, position=1))
        sale = {
            "id": "11111111-1111-4111-8111-111111111111",
            "number": 1,
            "timestamp": "2026-01-02T10:00:00-05:00",
            "origin": 1,
            "destination": 2,
            "origin_name": "A",
            "destination_name": "B",
            "cents": 50,
            "bus": "Bus 01",
            "driver": "Prueba",
            "demo": True,
            "terminal_id": "demo-abc",
            "ticket_ref": "demo-abc:11111111-1111-4111-8111-111111111111",
        }
        result = demo_bridge.deliver("s-" + sale["id"] + ".json", json.dumps(sale))
        self.assertFalse(result["duplicate"])
        again = demo_bridge.deliver("s-" + sale["id"] + ".json", json.dumps(sale))
        self.assertTrue(again["duplicate"])
        closing = dict(bus="Bus 01", driver="Prueba", day="2026-01-02", declared=50, demo=True)
        forwarded = demo_bridge.deliver(
            "c-22222222-2222-4222-8222-222222222222.json", json.dumps(closing)
        )
        self.assertTrue(forwarded["ok"])
        with app.connect() as c:
            stored = app.get_data(c, "/api/sales", {})
            self.assertEqual(len(stored), 1)
            self.assertIsNone(stored[0]["terminal_id"])
            self.assertIsNone(stored[0]["ticket_ref"])
            self.assertEqual(app.get_data(c, "/api/closings", {})[0]["expected"], 50)

    def test_bridge_rejects_non_demo_messages(self):
        with self.assertRaises(ValueError):
            demo_bridge.deliver(
                "s-11111111-1111-4111-8111-111111111111.json",
                json.dumps({"id": "x", "demo": False}),
            )
        with app.connect() as c:
            self.assertEqual(app.get_data(c, "/api/sales", {}), [])


if __name__ == "__main__":
    unittest.main()
