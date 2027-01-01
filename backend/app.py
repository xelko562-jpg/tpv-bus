"""Servidor local de gestión de boletería. Ejecución: python backend/app.py"""
import json
import os
import sqlite3
import sys
import ipaddress
import ssl
import hmac
import secrets
import uuid
from datetime import date
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

if __package__:
    from . import auth
else:
    import auth

ROOT = Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("TPV_DATABASE_PATH", str(ROOT / "database" / "tpv.sqlite3"))).expanduser()
DEMO_CATALOG = ROOT / "database" / "demo-catalog.json"

def now():
    return datetime.now(timezone(timedelta(hours=-5))).isoformat(timespec="seconds")

@contextmanager
def connect():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        with c:
            yield c
    finally:
        c.close()

def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.is_file() and DB.stat().st_size:
        existing = sqlite3.connect(DB)
        try:
            tables = {
                row[0]
                for row in existing.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if "sales" in tables:
                sales_columns = {
                    row[1] for row in existing.execute("PRAGMA table_info(sales)")
                }
                closings_columns = (
                    {
                        row[1]
                        for row in existing.execute("PRAGMA table_info(closings)")
                    }
                    if "closings" in tables
                    else set()
                )
                needs_migration = (
                    not {"terminal_id", "ticket_ref", "demo"}.issubset(sales_columns)
                    or "demo" not in closings_columns
                )
                if needs_migration and os.environ.get("TPV_ALLOW_SCHEMA_MIGRATION") != "1":
                    raise RuntimeError(
                        "La base existente necesita una migración aditiva. "
                        "Cree y verifique una copia externa cifrada antes de habilitar "
                        "TPV_ALLOW_SCHEMA_MIGRATION=1."
                    )
        finally:
            existing.close()
    with connect() as c:
        c.executescript((ROOT / "database/schema.sql").read_text(encoding="utf-8"))
        for table in ("sales","closings"):
            if "demo" not in {r["name"] for r in c.execute("PRAGMA table_info("+table+")")}:
                c.execute("ALTER TABLE "+table+" ADD COLUMN demo INTEGER NOT NULL DEFAULT 0")
        sale_columns = {r["name"] for r in c.execute("PRAGMA table_info(sales)")}
        if "terminal_id" not in sale_columns:
            c.execute("ALTER TABLE sales ADD COLUMN terminal_id TEXT REFERENCES terminals(id)")
        if "ticket_ref" not in sale_columns:
            c.execute("ALTER TABLE sales ADD COLUMN ticket_ref TEXT")
        c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS sales_ticket_ref_unique "
            "ON sales(ticket_ref) WHERE ticket_ref IS NOT NULL"
        )
        c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS sales_terminal_number_unique "
            "ON sales(terminal_id,day,number) WHERE terminal_id IS NOT NULL"
        )
        closing_columns = {r["name"] for r in c.execute("PRAGMA table_info(closings)")}
        if {"bus", "driver", "day"}.issubset(closing_columns):
            duplicates = c.execute(
                "SELECT bus,driver,day,COUNT(*) FROM closings GROUP BY bus,driver,day HAVING COUNT(*)>1"
            ).fetchall()
            if duplicates:
                raise RuntimeError(
                    "Existen cierres de caja duplicados; resuélvalos antes de actualizar la base"
                )
            c.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS closings_bus_driver_day_unique "
                "ON closings(bus,driver,day)"
            )

def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]

def event(c, action, detail):
    c.execute("INSERT INTO events(action,detail,created) VALUES(?,?,?)", (action, str(detail), now()))

def required(data, key):
    value = str(data.get(key, "")).strip()
    if not value:
        raise ValueError("Falta " + key)
    return value

def flag(data, key, default=False):
    if key not in data:
        return bool(default)
    value = data[key]
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in ("1", "true", "si", "sí", "on", "yes"):
            return True
        if normalized in ("0", "false", "no", "off", ""):
            return False
    raise ValueError("Valor no válido para " + key)

def amount(data, key):
    value = int(data[key])
    if value < 0:
        raise ValueError("Importe negativo")
    return value

def get_data(c, path, query):
    # Normalizar parse_qs: listas de un elemento -> valor simple
    q = {k: (v[0] if isinstance(v, list) and len(v) == 1 else v) for k, v in query.items()}
    if path == "/api/catalog":
        return {"demo": DEMO_CATALOG.exists(),
                "stops": rows(c,"SELECT * FROM stops ORDER BY position,id"),
                "fares": rows(c,"SELECT * FROM fares ORDER BY effective DESC,id DESC")}
    if path == "/api/sales":
        result = rows(c,"SELECT * FROM sales ORDER BY timestamp DESC")
        for key in ("day","origin","destination","number"):
            if q.get(key):
                result = [r for r in result if str(r[key]) == q[key]]
        return result
    if path == "/api/closings":
        return rows(c,"SELECT * FROM closings ORDER BY id DESC")
    if path == "/api/admin/terminals":
        return rows(
            c,
            "SELECT id,label,bus,active,created,revoked,seen,pending "
            "FROM terminals ORDER BY created DESC",
        )
    if path == "/api/events":
        return rows(c, "SELECT id,action,detail,created FROM events ORDER BY id DESC LIMIT 500")
    if path == "/api/routes":
        routes = rows(c, "SELECT * FROM routes ORDER BY name")
        for r in routes:
            r["stops"] = rows(
                c,
                "SELECT s.id, s.name, rs.position FROM route_stops rs "
                "JOIN stops s ON s.id = rs.stop_id "
                "WHERE rs.route_id = ? ORDER BY rs.position",
                (r["id"],),
            )
            r["segments"] = rows(
                c,
                "SELECT origin_stop_id, destination_stop_id, cents FROM route_segments "
                "WHERE route_id = ? ORDER BY origin_stop_id",
                (r["id"],),
            )
        return routes
    if path == "/api/weekly-turns":
        return rows(
            c,
            "SELECT t.id, t.bus, t.weekday, t.route_id, r.name as route_name, t.active "
            "FROM weekly_turns t LEFT JOIN routes r ON r.id = t.route_id "
            "ORDER BY t.bus, t.weekday",
        )
    if path == "/api/route-for-day":
        bus = required(q, "bus")
        weekday = int(required(q, "weekday"))
        turn = c.execute(
            "SELECT t.route_id, r.name as route_name FROM weekly_turns t "
            "LEFT JOIN routes r ON r.id = t.route_id "
            "WHERE t.bus=? AND t.weekday=? AND t.active=1",
            (bus, weekday),
        ).fetchone()
        if not turn:
            raise LookupError("No hay turno asignado para este bus y día")
        route_id = turn["route_id"]
        stops = rows(
            c,
            "SELECT s.id, s.name, rs.position FROM route_stops rs "
            "JOIN stops s ON s.id = rs.stop_id "
            "WHERE rs.route_id = ? ORDER BY rs.position",
            (route_id,),
        )
        segments = rows(
            c,
            "SELECT origin_stop_id, destination_stop_id, cents FROM route_segments "
            "WHERE route_id = ? ORDER BY origin_stop_id",
            (route_id,),
        )
        return {
            "route_id": route_id,
            "route_name": turn["route_name"],
            "stops": stops,
            "segments": segments,
        }
    if path.startswith("/api/routes/"):
        route_id = int(path.rsplit("/", 1)[1])
        route = c.execute("SELECT * FROM routes WHERE id=?", (route_id,)).fetchone()
        if not route:
            raise LookupError("Ruta no encontrada")
        result = dict(route)
        result["stops"] = rows(
            c,
            "SELECT s.id, s.name, rs.position FROM route_stops rs "
            "JOIN stops s ON s.id = rs.stop_id "
            "WHERE rs.route_id = ? ORDER BY rs.position",
            (route_id,),
        )
        result["segments"] = rows(
            c,
            "SELECT origin_stop_id, destination_stop_id, cents FROM route_segments "
            "WHERE route_id = ? ORDER BY origin_stop_id",
            (route_id,),
        )
        return result
    if path == "/api/dashboard":
        sales = rows(c,"SELECT * FROM sales ORDER BY timestamp DESC")
        valid = [s for s in sales if not s["void_reason"]]
        today = now()[:10]
        buses = {}
        for s in valid:
            buses[s["bus"]] = buses.get(s["bus"], 0) + s["cents"]
        return {"count":len(valid),"total":sum(s["cents"] for s in valid),
                "today":sum(s["day"]==today for s in valid),"buses":buses,
                "recent":sales[:12],"devices":rows(c,"SELECT * FROM devices")}
    if path.startswith("/api/ticket/"):
        s = c.execute("SELECT number,day,origin_name,destination_name,cents,void_reason FROM sales WHERE id=?", (path.rsplit("/",1)[1],)).fetchone()
        if not s: raise LookupError("Boleto no encontrado")
        return dict(s)
    raise LookupError("Ruta no encontrada")

def change(c, path, d):
    if path == "/api/stops":
        name = required(d,"name")
        if len(name) > 100:
            raise ValueError("El nombre de la parada supera el límite permitido")
        pos = int(d.get("position", 0))
        active = int(flag(d, "active", True))
        if d.get("id"):
            try:
                stop_id = int(d["id"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Identificador de parada no válido") from exc
            if not c.execute("SELECT 1 FROM stops WHERE id=?", (stop_id,)).fetchone():
                raise LookupError("Parada no encontrada")
            c.execute("UPDATE stops SET name=?,position=?,active=? WHERE id=?", (name,pos,active,stop_id))
        else:
            c.execute("INSERT INTO stops(name,position) VALUES(?,?)",(name,pos))
        event(c,"parada",name)
    elif path == "/api/fares":
        a,b = int(d["origin"]),int(d["destination"])
        if a==b: raise ValueError("El origen y destino deben ser distintos")
        for stop_id in (a,b):
            if not c.execute("SELECT 1 FROM stops WHERE id=?", (stop_id,)).fetchone():
                raise ValueError("La parada seleccionada no existe")
        effective = required(d,"effective")
        datetime.fromisoformat(effective)
        c.execute("INSERT INTO fares(origin,destination,cents,effective) VALUES(?,?,?,?)",(a,b,amount(d,"cents"),effective))
        event(c,"tarifa",f"{a}-{b} {effective}")
    elif path == "/api/sync":
        sid = required(d,"id")
        demo=int(flag(d,"demo",False))
        if demo != int(DEMO_CATALOG.exists()):
            raise ValueError("El tipo de venta no coincide con el catálogo del panel")
        terminal_id = d.get("terminal_id")
        ticket_ref = d.get("ticket_ref")
        existing = c.execute(
            "SELECT number,day,origin,destination,origin_name,destination_name,cents,bus,driver,terminal_id,ticket_ref "
            "FROM sales WHERE id=?",
            (sid,),
        ).fetchone()
        if existing:
            fields = (
                "number", "day", "origin", "destination", "origin_name",
                "destination_name", "cents", "bus", "driver", "terminal_id",
                "ticket_ref",
            )
            incoming = (
                int(d["number"]), required(d, "timestamp")[:10], int(d["origin"]),
                int(d["destination"]), required(d, "origin_name"),
                required(d, "destination_name"), amount(d, "cents"),
                required(d, "bus"), required(d, "driver"), terminal_id, ticket_ref,
            )
            if any(existing[key] != value for key, value in zip(fields, incoming)):
                raise ValueError("El identificador de venta ya existe con otros datos")
            return {"id":sid,"duplicate":True}
        a,b = int(d["origin"]),int(d["destination"])
        if a==b: raise ValueError("Trayecto inválido")
        stamp = required(d,"timestamp")
        datetime.fromisoformat(stamp)
        if terminal_id:
            if not ticket_ref or ticket_ref != f"{terminal_id}:{sid}":
                raise ValueError("La referencia del boleto no coincide con la terminal")
        elif ticket_ref:
            raise ValueError("La referencia de terminal no es válida")
        c.execute("INSERT INTO sales(id,number,day,timestamp,origin,destination,origin_name,destination_name,cents,bus,driver,synced,demo,terminal_id,ticket_ref) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid,int(d["number"]),stamp[:10],stamp,a,b,required(d,"origin_name"),required(d,"destination_name"),amount(d,"cents"),required(d,"bus"),required(d,"driver"),now(),demo,terminal_id,ticket_ref))
        event(c,"venta",sid)
        c.execute("INSERT INTO devices(bus,seen,pending) VALUES(?,?,?) ON CONFLICT(bus) DO UPDATE SET seen=excluded.seen,pending=excluded.pending",(d["bus"],now(),int(d.get("pending",0))))
        return {"id":sid,"duplicate":False}
    elif path == "/api/heartbeat":
        c.execute("INSERT INTO devices(bus,seen,pending) VALUES(?,?,?) ON CONFLICT(bus) DO UPDATE SET seen=excluded.seen,pending=excluded.pending",(required(d,"bus"),now(),int(d.get("pending",0))))
    elif path == "/api/void":
        reason = required(d,"reason")
        sale_id = required(d,"id")
        cur = c.execute("UPDATE sales SET void_reason=? WHERE id=? AND void_reason IS NULL",(reason,sale_id))
        if not cur.rowcount: raise ValueError("Boleto inexistente o ya anulado")
        event(c,"anulación",f"{sale_id}: {reason}")
    elif path == "/api/close":
        bus,driver,day = (required(d,k) for k in ("bus","driver","day"))
        demo=int(flag(d,"demo",False))
        if demo != int(DEMO_CATALOG.exists()):
            raise ValueError("El tipo de cierre no coincide con el catálogo del panel")
        declared = amount(d,"declared")
        previous=c.execute("SELECT declared FROM closings WHERE bus=? AND driver=? AND day=?",(bus,driver,day)).fetchone()
        if previous:
            if previous["declared"]==declared: return {"ok":True,"duplicate":True}
            raise ValueError("Ya existe un cierre para este día")
        r=c.execute("SELECT COUNT(*),COALESCE(SUM(cents),0) FROM sales WHERE bus=? AND driver=? AND day=? AND void_reason IS NULL",(bus,driver,day)).fetchone()
        try:
            c.execute("INSERT INTO closings(bus,driver,day,count,expected,declared,created,demo) VALUES(?,?,?,?,?,?,?,?)",(bus,driver,day,r[0],r[1],declared,now(),demo))
        except sqlite3.IntegrityError as exc:
            previous=c.execute("SELECT declared FROM closings WHERE bus=? AND driver=? AND day=?",(bus,driver,day)).fetchone()
            if previous and previous["declared"]==declared: return {"ok":True,"duplicate":True}
            raise ValueError("Ya existe un cierre para este día") from exc
        event(c,"cierre",bus+" "+day)
    elif path == "/api/admin/routes":
        name = required(d,"name")
        active = int(flag(d, "active", True))
        if d.get("id"):
            try:
                route_id = int(d["id"])
            except (TypeError, ValueError) as exc:
                raise ValueError("Identificador de ruta no válido") from exc
            if not c.execute("SELECT 1 FROM routes WHERE id=?", (route_id,)).fetchone():
                raise LookupError("Ruta no encontrada")
            c.execute("UPDATE routes SET name=?,active=? WHERE id=?", (name, active, route_id))
            event(c,"route-update",f"{route_id} {name}")
        else:
            c.execute("INSERT INTO routes(name,active,created) VALUES(?,?,?) ",(name, active, now()))
            route_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            event(c,"route-create",f"{route_id} {name}")
        return {"ok":True,"id":route_id}
    elif path == "/api/admin/route-stops":
        route_id = required(d,"route_id")
        stop_id = required(d,"stop_id")
        position = int(d.get("position", 0))
        try:
            route_id = int(route_id)
            stop_id = int(stop_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identificador no válido") from exc
        if not c.execute("SELECT 1 FROM routes WHERE id=?", (route_id,)).fetchone():
            raise LookupError("Ruta no encontrada")
        if not c.execute("SELECT 1 FROM stops WHERE id=?", (stop_id,)).fetchone():
            raise LookupError("Parada no encontrada")
        c.execute(
            "INSERT OR REPLACE INTO route_stops(route_id,stop_id,position) VALUES(?,?,?) ",
            (route_id, stop_id, position),
        )
        event(c,"route-stop-add",f"{route_id}:{stop_id}")
        return {"ok":True}
    elif path == "/api/admin/route-segments":
        route_id = required(d,"route_id")
        origin = required(d,"origin")
        destination = required(d,"destination")
        cents = amount(d,"cents")
        try:
            route_id = int(route_id)
            origin = int(origin)
            destination = int(destination)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identificador no válido") from exc
        if origin == destination:
            raise ValueError("El origen y destino deben ser distintos")
        if not c.execute("SELECT 1 FROM routes WHERE id=?", (route_id,)).fetchone():
            raise LookupError("Ruta no encontrada")
        for stop_id in (origin, destination):
            if not c.execute("SELECT 1 FROM stops WHERE id=?", (stop_id,)).fetchone():
                raise ValueError("La parada seleccionada no existe")
        c.execute(
            "INSERT OR REPLACE INTO route_segments(route_id,origin_stop_id,destination_stop_id,cents) VALUES(?,?,?,?) ",
            (route_id, origin, destination, cents),
        )
        event(c,"route-segment",f"{route_id}:{origin}-{destination} {cents}")
        return {"ok":True}
    elif path == "/api/admin/weekly-turns":
        bus = required(d,"bus")
        weekday = int(d.get("weekday", 0))
        route_id = d.get("route_id")
        active = int(flag(d, "active", True))
        try:
            weekday = int(weekday)
        except (TypeError, ValueError) as exc:
            raise ValueError("Día de la semana no válido") from exc
        if weekday < 0 or weekday > 6:
            raise ValueError("Día de la semana debe estar entre 0 y 6")
        if route_id in (None, ""):
            c.execute("DELETE FROM weekly_turns WHERE bus=? AND weekday=? ",(bus, weekday))
            event(c,"weekly-turn-remove",f"{bus}:{weekday}")
            return {"ok":True}
        try:
            route_id = int(route_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Identificador de ruta no válido") from exc
        if not c.execute("SELECT 1 FROM routes WHERE id=?", (route_id,)).fetchone():
            raise LookupError("Ruta no encontrada")
        c.execute(
            "INSERT OR REPLACE INTO weekly_turns(bus,weekday,route_id,active) VALUES(?,?,?,?) ",
            (bus, weekday, route_id, active),
        )
        event(c,"weekly-turn-set",f"{bus}:{weekday}->{route_id}")
        return {"ok":True}
    else: raise LookupError("Ruta no encontrada")
    return {"ok":True}


def allocate_number_lease(terminal, day):
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("Fecha de numeración no válida") from exc
    lease_size = 1000
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        counter = c.execute(
            "SELECT next_number FROM ticket_counters WHERE terminal_id=? AND day=?",
            (terminal["id"], day),
        ).fetchone()
        if counter:
            first = counter["next_number"]
        else:
            maximum = c.execute(
                "SELECT COALESCE(MAX(number),0) FROM sales WHERE terminal_id=? AND day=?",
                (terminal["id"], day),
            ).fetchone()[0]
            first = maximum + 1
        last = first + lease_size - 1
        c.execute(
            "INSERT INTO ticket_counters(terminal_id,day,next_number) VALUES(?,?,?) "
            "ON CONFLICT(terminal_id,day) DO UPDATE SET next_number=excluded.next_number",
            (terminal["id"], day, last + 1),
        )
    return {"day": day, "first": first, "last": last}


ADMIN_GET_ROUTES = {
    "/api/sales",
    "/api/closings",
    "/api/dashboard",
    "/api/admin/terminals",
    "/api/events",
    "/api/routes",
    "/api/weekly-turns",
    "/api/route-for-day",
}
ADMIN_POST_ROUTES = {
    "/api/stops",
    "/api/fares",
    "/api/void",
    "/api/admin/close",
    "/api/admin/terminals",
    "/api/admin/terminals/revoke",
    "/api/admin/routes",
    "/api/admin/route-stops",
    "/api/admin/route-segments",
    "/api/admin/weekly-turns",
}
BLOCKED_TERMINAL_POST_ROUTES = {"/api/sync", "/api/heartbeat", "/api/close"}
TERMINAL_POST_ROUTES = {
    "/api/device/sync",
    "/api/device/heartbeat",
    "/api/device/close",
    "/api/device/number-lease",
}
MAX_REQUEST_BYTES = 64 * 1024


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, mime="application/json; charset=utf-8", headers=None):
        body = (
            json.dumps(data, ensure_ascii=False).encode("utf-8")
            if mime.startswith("application/json")
            else data
        )
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        if mime.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'",
            )
        if headers:
            for name, value in headers.items():
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _same_origin(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if not origin or not host:
            return False
        parsed = urlparse(origin)
        proxied_https = (
            os.environ.get("TPV_TRUST_PROXY") == "1"
            and _is_loopback_host(self.client_address[0])
            and self.headers.get("X-Forwarded-Proto", "").casefold() == "https"
        )
        expected_scheme = (
            "https" if getattr(self.server, "is_https", False) or proxied_https else "http"
        )
        return (
            parsed.scheme == expected_scheme
            and parsed.netloc.casefold() == host.casefold()
            and not parsed.path
            and not parsed.params
            and not parsed.query
            and not parsed.fragment
        )

    def _client_ip(self):
        if (
            os.environ.get("TPV_TRUST_PROXY") == "1"
            and _is_loopback_host(self.client_address[0])
        ):
            forwarded = self.headers.get("X-Real-IP", "")
            try:
                return str(ipaddress.ip_address(forwarded))
            except ValueError:
                pass
        return self.client_address[0]

    def _session(self):
        token = auth.cookie_token(self.headers.get("Cookie", ""))
        entry = auth.SESSION_MANAGER.get(token)
        return token, entry

    def _require_admin(self, require_csrf=False):
        token, entry = self._session()
        if not entry:
            self.reply(401, {"error": "Autenticación requerida"})
            return None
        if require_csrf:
            supplied = self.headers.get("X-CSRF-Token", "")
            if (
                not self._same_origin()
                or not supplied
                or not hmac.compare_digest(supplied, entry["csrf"])
            ):
                self.reply(403, {"error": "Solicitud no permitida"})
                return None
        return token, entry

    def _read_json(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ValueError("Se requiere Content-Type application/json")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as exc:
            raise ValueError("Content-Length no válido") from exc
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("Tamaño de solicitud no válido")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("El cuerpo JSON no es válido") from exc
        if not isinstance(data, dict):
            raise ValueError("El cuerpo JSON debe ser un objeto")
        return data

    def _serve_static(self, path):
        static = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/verify": ("verify.html", "text/html; charset=utf-8"),
            "/verify.js": ("verify.js", "text/javascript; charset=utf-8"),
            "/logo.css": ("logo.css", "text/css; charset=utf-8"),
            "/logo.jpg": ("logo.jpg", "image/jpeg"),
        }
        asset = static.get(path)
        if not asset:
            return False
        name, mime = asset
        self.reply(200, (ROOT / "admin-web" / name).read_bytes(), mime)
        return True

    def do_GET(self):
        url = urlparse(self.path)
        if self._serve_static(url.path):
            return
        if url.path == "/api/auth/session":
            _, entry = self._session()
            if not entry:
                return self.reply(200, {"authenticated": False})
            return self.reply(
                200,
                {
                    "authenticated": True,
                    "username": entry["user"],
                    "csrf_token": entry["csrf"],
                },
            )
        is_admin_route = url.path in ADMIN_GET_ROUTES or url.path.startswith("/api/routes/")
        if is_admin_route and not self._require_admin():
            return
        if (
            not is_admin_route
            and url.path != "/api/catalog"
            and not url.path.startswith("/api/ticket/")
        ):
            return self.reply(404, {"error": "Ruta no encontrada"})
        try:
            with connect() as c:
                result = get_data(c, url.path, parse_qs(url.query))
            self.reply(200, result)
        except LookupError as exc:
            self.reply(404, {"error": str(exc)})
        except (ValueError, OverflowError) as exc:
            self.reply(400, {"error": str(exc)})
        except sqlite3.Error:
            self.reply(500, {"error": "Error al consultar la base de datos"})

    def _login(self):
        if not self._same_origin():
            return self.reply(403, {"error": "Solicitud no permitida"})
        client = self._client_ip()
        retry_after = auth.LOGIN_RATE_LIMITER.remaining_block(client)
        if retry_after:
            return self.reply(
                429,
                {"error": "Demasiados intentos; vuelva a intentarlo más tarde"},
                headers={"Retry-After": str(retry_after)},
            )
        data = self._read_json()
        username = data.get("username")
        password = data.get("password")
        otp = data.get("otp")
        try:
            config = auth.load_admin_config()
        except auth.AuthenticationConfigurationError:
            return self.reply(503, {"error": "Autenticación administrativa no configurada"})
        if not auth.verify_credentials(username, password, config) or not auth.verify_totp(
            config.totp_secret, otp
        ):
            auth.LOGIN_RATE_LIMITER.failed(client)
            with connect() as c:
                event(c, "admin-login-denied", client)
            return self.reply(401, {"error": "Credenciales o segundo factor no válidos"})
        auth.LOGIN_RATE_LIMITER.succeeded(client)
        with connect() as c:
            event(c, "admin-login", config.username)
        token, csrf_token = auth.SESSION_MANAGER.create(config.username)
        return self.reply(
            200,
            {"ok": True, "username": config.username, "csrf_token": csrf_token},
            headers={"Set-Cookie": auth.cookie_header(token)},
        )

    def _logout(self):
        session = self._require_admin(require_csrf=True)
        if not session:
            return
        token, entry = session
        auth.SESSION_MANAGER.destroy(token)
        with connect() as c:
            event(c, "admin-logout", entry["user"])
        return self.reply(
            200,
            {"ok": True},
            headers={"Set-Cookie": auth.clear_cookie_header()},
        )

    def _require_terminal(self):
        terminal_id = self.headers.get("X-TPV-Device-ID", "")
        authorization = self.headers.get("Authorization", "")
        if not terminal_id or not authorization.startswith("Bearer "):
            self.reply(401, {"error": "Autenticación de terminal requerida"})
            return None
        secret = authorization[7:]
        with connect() as c:
            terminal = c.execute(
                "SELECT id,label,bus,secret_hash,active FROM terminals WHERE id=?",
                (terminal_id,),
            ).fetchone()
        if (
            not terminal
            or not terminal["active"]
            or not auth.verify_secret(secret, terminal["secret_hash"])
        ):
            self.reply(401, {"error": "Credenciales de terminal no válidas"})
            return None
        return dict(terminal)

    def _create_terminal(self, data):
        label = required(data, "label")
        bus = required(data, "bus")
        if len(label) > 100 or len(bus) > 32:
            raise ValueError("La identificación o el autobús superan el límite permitido")
        terminal_id = uuid.uuid4().hex
        secret = secrets.token_urlsafe(32)
        secret_hash = auth.build_secret_hash(secret)
        created = now()
        with connect() as c:
            c.execute(
                "INSERT INTO terminals(id,label,bus,secret_hash,created) VALUES(?,?,?,?,?)",
                (terminal_id, label, bus, secret_hash, created),
            )
            event(c, "terminal-create", f"{terminal_id} {label} {bus}")
        return {
            "ok": True,
            "terminal_id": terminal_id,
            "device_secret": secret,
            "warning": "Copie el secreto ahora; no se volverá a mostrar.",
        }

    def _revoke_terminal(self, data):
        terminal_id = required(data, "terminal_id")
        revoked = now()
        with connect() as c:
            result = c.execute(
                "UPDATE terminals SET active=0,revoked=? WHERE id=? AND active=1",
                (revoked, terminal_id),
            )
            if not result.rowcount:
                raise LookupError("Terminal no encontrada o ya revocada")
            event(c, "terminal-revoke", terminal_id)
        return {"ok": True}

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/auth/login":
                return self._login()
            if path == "/api/auth/logout":
                return self._logout()
            if path in BLOCKED_TERMINAL_POST_ROUTES:
                return self.reply(
                    401,
                    {"error": "Sincronización de terminales pendiente de Fase 2"},
                )
            if path in TERMINAL_POST_ROUTES:
                terminal = self._require_terminal()
                if not terminal:
                    return
                data = self._read_json()
                if path == "/api/device/number-lease":
                    return self.reply(
                        200,
                        allocate_number_lease(terminal, required(data, "day")),
                    )
                if data.get("bus") != terminal["bus"]:
                    return self.reply(403, {"error": "El autobús no pertenece a esta terminal"})
                if path == "/api/device/sync":
                    data["terminal_id"] = terminal["id"]
                    if data.get("ticket_ref") != f"{terminal['id']}:{data.get('id', '')}":
                        return self.reply(400, {"error": "Referencia de boleto no válida"})
                    operation_path = "/api/sync"
                elif path == "/api/device/heartbeat":
                    operation_path = "/api/heartbeat"
                else:
                    operation_path = "/api/close"
                with connect() as c:
                    try:
                        result = change(c, operation_path, data)
                    except sqlite3.IntegrityError as exc:
                        return self.reply(409, {"error": "La operación entra en conflicto con un registro existente"})
                    c.execute(
                        "UPDATE terminals SET seen=?,pending=? WHERE id=?",
                        (now(), int(data.get("pending", 0)), terminal["id"]),
                    )
                return self.reply(200, result)
            if path not in ADMIN_POST_ROUTES:
                return self.reply(404, {"error": "Ruta no encontrada"})
            if not self._require_admin(require_csrf=True):
                return
            data = self._read_json()
            if path == "/api/admin/terminals":
                return self.reply(201, self._create_terminal(data))
            if path == "/api/admin/terminals/revoke":
                return self.reply(200, self._revoke_terminal(data))
            operation_path = "/api/close" if path == "/api/admin/close" else path
            with connect() as c:
                result = change(c, operation_path, data)
            self.reply(200, result)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, OverflowError) as exc:
            self.reply(400, {"error": str(exc)})
        except sqlite3.Error:
            self.reply(500, {"error": "Error al guardar la operación"})
        except LookupError as exc:
            self.reply(404, {"error": str(exc)})


def _is_loopback_host(host):
    if host.casefold() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%", 1)[0]).is_loopback
    except ValueError:
        return False


def create_server(host, port):
    cert = os.environ.get("TPV_TLS_CERT", "")
    key = os.environ.get("TPV_TLS_KEY", "")
    if bool(cert) != bool(key):
        raise RuntimeError("TPV_TLS_CERT y TPV_TLS_KEY deben configurarse juntos")
    if not _is_loopback_host(host) and not cert:
        raise RuntimeError(
            "Para escuchar fuera de loopback configure TLS con TPV_TLS_CERT y TPV_TLS_KEY"
        )

    server = ThreadingHTTPServer((host, port), Handler)
    server.is_https = False
    try:
        if cert:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(certfile=cert, keyfile=key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            server.is_https = True
    except (OSError, ssl.SSLError, ValueError):
        server.server_close()
        raise
    return server


def main():
    try:
        auth.load_admin_config()
    except auth.AuthenticationConfigurationError as exc:
        print(str(exc), file=sys.stderr, flush=True)
        raise SystemExit(2)
    host = os.environ.get("TPV_HOST", "127.0.0.1")
    port = int(os.environ.get("TPV_PORT", "8080"))
    server = create_server(host, port)
    try:
        initialize()
        scheme = "https" if server.is_https else "http"
        print(f"Panel local: {scheme}://{host}:{port}", flush=True)
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
