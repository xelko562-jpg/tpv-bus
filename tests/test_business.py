import importlib.util
import tempfile
import unittest
import threading
import json
import sys
from http.server import ThreadingHTTPServer
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("backend.app",ROOT/"backend/app.py")
app=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=app
spec.loader.exec_module(app)

class BusinessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        app.DB=Path(self.temp.name)/"test.sqlite3"
        app.DEMO_CATALOG=Path(self.temp.name)/"demo-catalog.json"
        app.initialize()
    def tearDown(self):
        self.temp.cleanup()
    def test_catalog_sales_and_closing(self):
        with app.connect() as c:
            self.assertEqual(app.get_data(c,"/api/catalog",{})["stops"],[])
            app.change(c,"/api/stops",{"name":"A","position":1})
            app.change(c,"/api/stops",{"name":"B","position":2})
            app.change(c,"/api/fares",{"origin":1,"destination":2,"cents":125,"effective":"2026-01-01"})
            sale=dict(id="test-1",number=1,timestamp="2026-01-02T10:00:00-05:00",origin=1,destination=2,origin_name="A",destination_name="B",cents=125,bus="B1",driver="D1")
            self.assertFalse(app.change(c,"/api/sync",sale)["duplicate"])
            self.assertTrue(app.change(c,"/api/sync",sale)["duplicate"])
            self.assertEqual(len(app.get_data(c,"/api/sales",{})),1)
            app.change(c,"/api/close",dict(bus="B1",driver="D1",day="2026-01-02",declared=130))
            closing=app.get_data(c,"/api/closings",{})[0]
            self.assertEqual(closing["declared"]-closing["expected"],5)
            app.change(c,"/api/void",dict(id="test-1",reason="Error de prueba"))
            self.assertEqual(app.get_data(c,"/api/dashboard",{})["count"],0)
    def test_fare_history_and_stop_deactivation(self):
        with app.connect() as c:
            for name in ("A","B"): app.change(c,"/api/stops",dict(name=name,position=1))
            for date,price in (("2026-01-01",100),("2026-02-01",120)):
                app.change(c,"/api/fares",dict(origin=1,destination=2,cents=price,effective=date))
            app.change(c,"/api/stops",dict(id=1,name="A",position=1,active=False))
            catalog=app.get_data(c,"/api/catalog",{})
            self.assertEqual(len(catalog["fares"]),2)
            self.assertEqual(catalog["stops"][0]["active"],0)
    def test_demo_sync_and_closing(self):
        app.DEMO_CATALOG.touch()
        with app.connect() as c:
            for name in ("A","B"): app.change(c,"/api/stops",dict(name=name,position=1))
            sale=dict(id="demo-1",number=1,timestamp="2026-01-02T10:00:00-05:00",origin=1,destination=2,origin_name="A",destination_name="B",cents=100,bus="B1",driver="D1",demo=True)
            self.assertFalse(app.change(c,"/api/sync",sale)["duplicate"])
            self.assertTrue(app.change(c,"/api/sync",sale)["duplicate"])
            self.assertEqual(app.get_data(c,"/api/sales",{})[0]["demo"],1)
            app.change(c,"/api/close",dict(bus="B1",driver="D1",day="2026-01-02",declared=100,demo=True))
            self.assertEqual(app.get_data(c,"/api/closings",{})[0]["expected"],100)
            with self.assertRaises(ValueError): app.change(c,"/api/sync",{**sale,"id":"real","demo":False})
    def test_closing_is_unique_per_bus_driver_day(self):
        with app.connect() as c:
            app.change(c,"/api/close",dict(bus="B1",driver="D1",day="2026-01-02",declared=100))
            self.assertTrue(app.change(c,"/api/close",dict(bus="B1",driver="D1",day="2026-01-02",declared=100))["duplicate"])
            with self.assertRaises(ValueError):
                app.change(c,"/api/close",dict(bus="B1",driver="D1",day="2026-01-02",declared=90))
            self.assertEqual(len(app.get_data(c,"/api/closings",{})),1)
    def test_flags_and_reference_validation(self):
        self.assertTrue(app.flag({"x":True},"x"))
        self.assertFalse(app.flag({"x":"0"},"x"))
        self.assertFalse(app.flag({"x":"false"},"x"))
        self.assertTrue(app.flag({"x":"1"},"x"))
        self.assertTrue(app.flag({},"x",True))
        with self.assertRaises(ValueError):
            app.flag({"x":"quizá"},"x")
        with app.connect() as c:
            app.change(c,"/api/stops",dict(name="A",position=1))
            app.change(c,"/api/stops",dict(name="B",position=2))
            app.change(c,"/api/stops",dict(id=1,name="A",position=1,active="0"))
            self.assertEqual(app.get_data(c,"/api/catalog",{})["stops"][0]["active"],0)
            with self.assertRaises(LookupError):
                app.change(c,"/api/stops",dict(id=999,name="X",position=1))
            with self.assertRaises(ValueError):
                app.change(c,"/api/fares",dict(origin=1,destination=999,cents=100,effective="2026-01-01"))
            with self.assertRaises(ValueError):
                app.change(c,"/api/fares",dict(origin=1,destination=2,cents=-5,effective="2026-01-01"))
    def test_public_assets_and_security_headers(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
        server.is_https=False
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base="http://127.0.0.1:"+str(server.server_port)
        try:
            with urlopen(base+"/") as r:
                self.assertIn("default-src 'self'",r.headers["Content-Security-Policy"])
                self.assertEqual(r.headers["X-Frame-Options"],"DENY")
                self.assertEqual(r.headers["Referrer-Policy"],"no-referrer")
                self.assertNotIn(b"<script>",r.read())
            with urlopen(base+"/verify.js") as r:
                self.assertIn(b"/api/ticket/",r.read())
            with self.assertRaises(HTTPError) as error:
                urlopen(base+"/api/ticket/no-existe")
            self.assertEqual(error.exception.code,404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    def test_local_panel_and_api(self):
        server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
        server.is_https=False
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        base="http://127.0.0.1:"+str(server.server_port)
        try:
            with urlopen(base+"/") as r:
                self.assertIn(b"Acceso administrativo",r.read())
            req=Request(base+"/api/stops",data=json.dumps({"name":"Prueba","position":1}).encode(),headers={"Content-Type":"application/json"})
            with self.assertRaises(HTTPError) as error: urlopen(req)
            self.assertEqual(error.exception.code,401)
            with urlopen(base+"/api/catalog") as r: self.assertEqual(json.load(r)["stops"],[])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_routes_and_weekly_turns(self):
        with app.connect() as c:
            # Crear paradas
            for name, pos in (("Ambato",1),("Latacunga",2),("Otavalo",3),("Tulcán",4)):
                app.change(c,"/api/stops",{"name":name,"position":pos})
            # Crear ruta
            result = app.change(c,"/api/admin/routes",{"name":"Ambato - Tulcán","active":True})
            self.assertTrue(result["ok"])
            route_id = result["id"]
            # Agregar paradas a la ruta
            app.change(c,"/api/admin/route-stops",{"route_id":route_id,"stop_id":1,"position":1})
            app.change(c,"/api/admin/route-stops",{"route_id":route_id,"stop_id":2,"position":2})
            app.change(c,"/api/admin/route-stops",{"route_id":route_id,"stop_id":3,"position":3})
            app.change(c,"/api/admin/route-stops",{"route_id":route_id,"stop_id":4,"position":4})
            # Agregar tramos con precios
            app.change(c,"/api/admin/route-segments",{"route_id":route_id,"origin":1,"destination":2,"cents":50})
            app.change(c,"/api/admin/route-segments",{"route_id":route_id,"origin":2,"destination":3,"cents":70})
            app.change(c,"/api/admin/route-segments",{"route_id":route_id,"origin":3,"destination":4,"cents":80})
            # Asignar turno semanal: lunes (0) = ruta para bus B01
            app.change(c,"/api/admin/weekly-turns",{"bus":"B01","weekday":0,"route_id":route_id,"active":True})
            # Consultar ruta para lunes
            routes = app.get_data(c,"/api/routes",{})
            self.assertEqual(len(routes),1)
            self.assertEqual(routes[0]["name"],"Ambato - Tulcán")
            self.assertEqual(len(routes[0]["stops"]),4)
            self.assertEqual(len(routes[0]["segments"]),3)
            # Consultar ruta para el día
            day_route = app.get_data(c,"/api/route-for-day",{"bus":"B01","weekday":"0"})
            self.assertEqual(day_route["route_id"],route_id)
            self.assertEqual(day_route["route_name"],"Ambato - Tulcán")
            self.assertEqual(len(day_route["stops"]),4)
            self.assertEqual(len(day_route["segments"]),3)
            # Consultar turnos semanales
            turns = app.get_data(c,"/api/weekly-turns",{})
            self.assertEqual(len(turns),1)
            self.assertEqual(turns[0]["bus"],"B01")
            self.assertEqual(turns[0]["weekday"],0)
            # Remover turno
            app.change(c,"/api/admin/weekly-turns",{"bus":"B01","weekday":0,"route_id":"","active":True})
            turns = app.get_data(c,"/api/weekly-turns",{})
            self.assertEqual(len(turns),0)
