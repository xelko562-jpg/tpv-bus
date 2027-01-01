import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend import auth, recover_admin, setup_admin
from backend import app


class FakeClock:
    def __init__(self, value=1000):
        self.value = value

    def __call__(self):
        return self.value


class AuthenticationUnitTests(unittest.TestCase):
    def test_password_hash_and_credentials(self):
        password = "a-long-unpredictable-passphrase"
        config = auth.AdminConfig(
            "operator",
            auth.build_password_hash(password),
            auth.generate_totp_secret(),
        )

        self.assertTrue(auth.verify_credentials("operator", password, config))
        self.assertFalse(auth.verify_credentials("other", password, config))
        self.assertFalse(auth.verify_credentials("operator", "wrong-passphrase", config))
        self.assertFalse(auth.verify_credentials("operator", "x" * 10000, config))
        self.assertNotIn(password, config.password_hash)

    def test_missing_admin_configuration_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.json"
            with self.assertRaises(auth.AuthenticationConfigurationError):
                auth.load_admin_config(missing)

    def test_setup_writes_only_hash_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "private" / "admin.json"
            password = "another-long-random-passphrase"
            created_path, recovery_codes = setup_admin.write_admin_config(
                "operator",
                password,
                path=config_path,
                restrict_permissions=False,
            )

            self.assertEqual(created_path, config_path)
            self.assertEqual(len(recovery_codes), 10)
            contents = config_path.read_text(encoding="utf-8")
            self.assertNotIn(password, contents)
            self.assertNotIn(recovery_codes[0], contents)
            self.assertTrue(
                auth.verify_credentials(
                    "operator", password, auth.load_admin_config(config_path)
                )
            )
            with self.assertRaises(auth.AuthenticationConfigurationError):
                setup_admin.write_admin_config(
                    "operator",
                    password,
                    path=config_path,
                    restrict_permissions=False,
                )

    def test_existing_admin_can_upgrade_to_totp(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "legacy-admin.json"
            password = "legacy-admin-long-passphrase"
            config_path.write_text(
                json.dumps(
                    {
                        "username": "operator",
                        "password_hash": auth.build_password_hash(password),
                    }
                ),
                encoding="utf-8",
            )
            updated_path, totp_secret, recovery_codes = setup_admin.upgrade_admin_mfa(
                "operator",
                password,
                path=config_path,
                restrict_permissions=False,
            )
            config = auth.load_admin_config(updated_path)
            self.assertTrue(auth.verify_totp(config.totp_secret, auth.totp_code(totp_secret)))
            self.assertEqual(len(recovery_codes), 10)

    def test_local_recovery_rotates_password_and_consumes_code(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "admin.json"
            _, recovery_codes = setup_admin.write_admin_config(
                "operator",
                "another-long-random-passphrase",
                path=config_path,
                restrict_permissions=False,
            )
            updated_path, _, replacement_codes = recover_admin.rotate_admin_config(
                "operator",
                recovery_codes[0],
                "replacement-long-random-passphrase",
                path=config_path,
                restrict_permissions=False,
            )
            self.assertEqual(updated_path, config_path)
            config = auth.load_admin_config(config_path)
            self.assertTrue(
                auth.verify_credentials(
                    "operator", "replacement-long-random-passphrase", config
                )
            )
            self.assertFalse(
                any(
                    auth.verify_secret(recovery_codes[0], item)
                    for item in config.recovery_hashes
                )
            )
            self.assertTrue(
                any(
                    auth.verify_secret(replacement_codes[0], item)
                    for item in config.recovery_hashes
                )
            )

    def test_existing_database_migration_requires_explicit_opt_in_and_preserves_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite3"
            connection = sqlite3.connect(path)
            try:
                connection.executescript(
                    "CREATE TABLE sales(id TEXT PRIMARY KEY,number INTEGER,day TEXT,timestamp TEXT,"
                    "origin INTEGER,destination INTEGER,origin_name TEXT,destination_name TEXT,"
                    "cents INTEGER,bus TEXT,driver TEXT,void_reason TEXT,synced TEXT,demo INTEGER);"
                    "CREATE TABLE closings(id INTEGER PRIMARY KEY,demo INTEGER);"
                    "INSERT INTO sales VALUES('historic',7,'2026-01-02','2026-01-02T10:00:00-05:00',"
                    "1,2,'A','B',125,'B1','D1',NULL,'2026-01-02T10:01:00-05:00',0);"
                )
            finally:
                connection.close()

            old_db = app.DB
            app.DB = path
            try:
                with patch.dict(os.environ, {"TPV_ALLOW_SCHEMA_MIGRATION": ""}):
                    with self.assertRaises(RuntimeError):
                        app.initialize()
                check = sqlite3.connect(path)
                try:
                    self.assertEqual(
                        check.execute("SELECT id,number FROM sales").fetchone(),
                        ("historic", 7),
                    )
                    self.assertNotIn(
                        "terminal_id",
                        {row[1] for row in check.execute("PRAGMA table_info(sales)")},
                    )
                finally:
                    check.close()

                with patch.dict(os.environ, {"TPV_ALLOW_SCHEMA_MIGRATION": "1"}):
                    app.initialize()
                check = sqlite3.connect(path)
                try:
                    self.assertEqual(
                        check.execute("SELECT id,number FROM sales").fetchone(),
                        ("historic", 7),
                    )
                    self.assertIn(
                        "terminal_id",
                        {row[1] for row in check.execute("PRAGMA table_info(sales)")},
                    )
                finally:
                    check.close()
            finally:
                app.DB = old_db
    def test_fresh_schema_database_initializes_without_migration_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.sqlite3"
            schema = (
                Path(__file__).resolve().parents[1] / "database" / "schema.sql"
            ).read_text(encoding="utf-8")
            connection = sqlite3.connect(path)
            try:
                connection.executescript(schema)
            finally:
                connection.close()
            old_db = app.DB
            app.DB = path
            try:
                with patch.dict(os.environ, {"TPV_ALLOW_SCHEMA_MIGRATION": ""}):
                    app.initialize()
                check = sqlite3.connect(path)
                try:
                    columns = {row[1] for row in check.execute("PRAGMA table_info(sales)")}
                    self.assertTrue({"terminal_id", "ticket_ref"}.issubset(columns))
                    self.assertEqual(check.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                finally:
                    check.close()
            finally:
                app.DB = old_db
    def test_session_expiration_and_revocation(self):
        clock = FakeClock()
        sessions = auth.SessionManager(ttl_seconds=60, clock=clock)
        token, csrf_token = sessions.create("operator")

        self.assertEqual(sessions.session_user(token), "operator")
        self.assertEqual(sessions.csrf_token(token), csrf_token)
        clock.value += 60
        self.assertIsNone(sessions.session_user(token))
        sessions.destroy(token)
        self.assertFalse(sessions.is_valid(token))

    def test_session_cookie_is_secure_and_parseable(self):
        token = "opaque-session-token"
        header = auth.cookie_header(token)
        self.assertIn("HttpOnly", header)
        self.assertIn("Secure", header)
        self.assertIn("SameSite=Strict", header)
        self.assertIn("Path=/", header)
        self.assertEqual(auth.cookie_token(header), token)
        self.assertIn("Max-Age=0", auth.clear_cookie_header())

    def test_login_rate_limit_expires_and_resets(self):
        clock = FakeClock()
        limiter = auth.LoginRateLimiter(
            max_attempts=2,
            window_seconds=60,
            block_seconds=30,
            clock=clock,
        )
        limiter.failed("127.0.0.1")
        limiter.failed("127.0.0.1")
        self.assertGreater(limiter.remaining_block("127.0.0.1"), 0)
        clock.value += 30
        self.assertEqual(limiter.remaining_block("127.0.0.1"), 0)
        limiter.failed("127.0.0.1")
        limiter.succeeded("127.0.0.1")
        self.assertEqual(limiter.remaining_block("127.0.0.1"), 0)

    def test_totp_verification_window(self):
        secret = auth.generate_totp_secret()
        token = auth.totp_code(secret, 1200)
        self.assertTrue(auth.verify_totp(secret, token, 1200))
        self.assertTrue(auth.verify_totp(secret, token, 1210))
        self.assertFalse(auth.verify_totp(secret, token, 1260))
        self.assertFalse(auth.verify_totp(secret, "wrong", 1200))

    def test_non_loopback_listener_requires_tls(self):
        with patch.dict(os.environ, {"TPV_TLS_CERT": "", "TPV_TLS_KEY": ""}):
            with self.assertRaises(RuntimeError):
                app.create_server("0.0.0.0", 0)


class AuthenticationRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        app.DB = Path(self.temp.name) / "isolated.sqlite3"
        app.DEMO_CATALOG = Path(self.temp.name) / "demo-catalog.json"
        app.initialize()
        self.config = auth.AdminConfig(
            "operator",
            auth.build_password_hash("test-only-admin-passphrase"),
            auth.generate_totp_secret(),
        )
        self.config_patch = patch.object(
            auth, "load_admin_config", return_value=self.config
        )
        self.config_patch.start()
        self.old_sessions = auth.SESSION_MANAGER
        self.old_limiter = auth.LOGIN_RATE_LIMITER
        auth.SESSION_MANAGER = auth.SessionManager()
        auth.LOGIN_RATE_LIMITER = auth.LoginRateLimiter()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.server.is_https = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        auth.SESSION_MANAGER = self.old_sessions
        auth.LOGIN_RATE_LIMITER = self.old_limiter
        self.config_patch.stop()
        self.temp.cleanup()

    def request(self, method, path, data=None, cookie=None, csrf=None, origin=True, headers=None):
        request_headers = dict(headers or {})
        body = None
        if data is not None:
            body = json.dumps(data).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if cookie:
            request_headers["Cookie"] = cookie
        if csrf:
            request_headers["X-CSRF-Token"] = csrf
        if origin:
            request_headers["Origin"] = self.base
        request = Request(self.base + path, data=body, headers=request_headers, method=method)
        try:
            with urlopen(request) as response:
                body = response.read()
                return response.status, response.headers, json.loads(body) if body else {}
        except HTTPError as error:
            body = error.read()
            return error.code, error.headers, json.loads(body) if body else {}

    def login(self):
        status, headers, result = self.request(
            "POST",
            "/api/auth/login",
            {
                "username": "operator",
                "password": "test-only-admin-passphrase",
                "otp": auth.totp_code(self.config.totp_secret),
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("Secure", headers["Set-Cookie"])
        return headers["Set-Cookie"].split(";", 1)[0], result["csrf_token"]

    def test_admin_routes_require_session_and_csrf(self):
        for path in ("/api/sales", "/api/closings", "/api/dashboard", "/api/admin/terminals", "/api/events"):
            self.assertEqual(self.request("GET", path)[0], 401)
        for path, data in (
            ("/api/stops", {"name": "A", "position": 1}),
            ("/api/fares", {"origin": 1, "destination": 2, "cents": 10, "effective": "2026-01-01"}),
            ("/api/void", {"id": "missing", "reason": "test"}),
            ("/api/admin/close", {"bus": "B1", "driver": "D1", "day": "2026-01-01", "declared": 0}),
            ("/api/admin/terminals", {"label": "Terminal", "bus": "B1"}),
        ):
            self.assertEqual(self.request("POST", path, data)[0], 401)

        cookie, csrf = self.login()
        status, _, _ = self.request(
            "POST",
            "/api/stops",
            {"name": "A", "position": 1},
            cookie=cookie,
            origin=False,
        )
        self.assertEqual(status, 403)
        self.assertEqual(
            self.request("POST", "/api/stops", {"name": "A", "position": 1}, cookie=cookie)[0],
            403,
        )
        status, _, result = self.request(
            "POST",
            "/api/stops",
            {"name": "A", "position": 1},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])
        self.assertEqual(self.request("GET", "/api/dashboard", cookie=cookie)[0], 200)
        self.assertEqual(self.request("GET", "/api/admin/terminals", cookie=cookie)[0], 200)
        self.assertEqual(self.request("GET", "/api/events", cookie=cookie)[0], 200)

    def test_login_requires_totp(self):
        status, _, _ = self.request(
            "POST",
            "/api/auth/login",
            {"username": "operator", "password": "test-only-admin-passphrase"},
        )
        self.assertEqual(status, 401)

    def test_close_admin_path_and_legacy_terminal_writes(self):
        cookie, csrf = self.login()
        data = {"bus": "B1", "driver": "D1", "day": "2026-01-01", "declared": 0}
        status, _, result = self.request(
            "POST", "/api/admin/close", data, cookie=cookie, csrf=csrf
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])

        for path in ("/api/sync", "/api/heartbeat", "/api/close"):
            status, _, _ = self.request(
                "POST", path, data, cookie=cookie, csrf=csrf
            )
            self.assertEqual(status, 401)

    def test_login_origin_logout_and_public_catalog(self):
        status, _, _ = self.request(
            "POST",
            "/api/auth/login",
            {"username": "operator", "password": "test-only-admin-passphrase"},
            origin=False,
        )
        self.assertEqual(status, 403)
        status, _, _ = self.request(
            "POST",
            "/api/auth/login",
            {"username": "operator", "password": "incorrect-passphrase"},
        )
        self.assertEqual(status, 401)
        self.assertEqual(self.request("GET", "/api/catalog")[0], 200)

        cookie, csrf = self.login()
        status, headers, _ = self.request(
            "POST", "/api/auth/logout", {}, cookie=cookie, csrf=csrf
        )
        self.assertEqual(status, 200)
        self.assertIn("Max-Age=0", headers["Set-Cookie"])
        self.assertEqual(self.request("GET", "/api/dashboard", cookie=cookie)[0], 401)

    def test_repeated_failed_logins_are_rate_limited(self):
        for _ in range(auth.MAX_LOGIN_ATTEMPTS):
            status, _, _ = self.request(
                "POST",
                "/api/auth/login",
                {"username": "operator", "password": "incorrect-passphrase"},
            )
            self.assertEqual(status, 401)
        status, headers, _ = self.request(
            "POST",
            "/api/auth/login",
            {"username": "operator", "password": "test-only-admin-passphrase"},
        )
        self.assertEqual(status, 429)
        self.assertGreater(int(headers["Retry-After"]), 0)

    def test_terminal_credentials_can_be_revoked(self):
        cookie, csrf = self.login()
        status, _, created = self.request(
            "POST",
            "/api/admin/terminals",
            {"label": "Terminal 1", "bus": "B1"},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(created["device_secret"]), 43)
        terminal_id = created["terminal_id"]
        with app.connect() as connection:
            stored_hash = connection.execute(
                "SELECT secret_hash FROM terminals WHERE id=?", (terminal_id,)
            ).fetchone()["secret_hash"]
        self.assertNotEqual(stored_hash, created["device_secret"])

        sale = {
            "id": "device-sale",
            "ticket_ref": terminal_id + ":device-sale",
            "number": 1,
            "timestamp": "2026-01-02T10:00:00-05:00",
            "origin": 1,
            "destination": 2,
            "origin_name": "A",
            "destination_name": "B",
            "cents": 125,
            "bus": "B1",
            "driver": "D1",
        }
        with app.connect() as connection:
            app.change(connection, "/api/stops", {"name": "A", "position": 1})
            app.change(connection, "/api/stops", {"name": "B", "position": 2})
            app.change(
                connection,
                "/api/fares",
                {"origin": 1, "destination": 2, "cents": 125, "effective": "2026-01-01"},
            )
        headers = {
            "X-TPV-Device-ID": terminal_id,
            "Authorization": "Bearer " + created["device_secret"],
        }
        status, _, result = self.request(
            "POST", "/api/device/sync", sale, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertFalse(result["duplicate"])
        status, _, result = self.request(
            "POST", "/api/device/sync", sale, headers=headers
        )
        self.assertEqual(status, 200)
        self.assertTrue(result["duplicate"])
        duplicate_number = dict(sale, id="second-device-sale")
        duplicate_number["ticket_ref"] = terminal_id + ":second-device-sale"
        self.assertEqual(
            self.request("POST", "/api/device/sync", duplicate_number, headers=headers)[0],
            409,
        )
        status, _, first_lease = self.request(
            "POST",
            "/api/device/number-lease",
            {"day": "2026-01-02"},
            headers=headers,
        )
        self.assertEqual(status, 200)
        self.assertEqual(first_lease, {"day": "2026-01-02", "first": 2, "last": 1001})
        status, _, next_lease = self.request(
            "POST",
            "/api/device/number-lease",
            {"day": "2026-01-02"},
            headers=headers,
        )
        self.assertEqual(status, 200)
        self.assertEqual(next_lease["first"], 1002)

        status, _, _ = self.request(
            "POST",
            "/api/admin/terminals/revoke",
            {"terminal_id": terminal_id},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.request("POST", "/api/device/heartbeat", {"bus": "B1"}, headers=headers)[0], 401)

    def test_qr_endpoint_remains_public_and_unchanged(self):
        with app.connect() as connection:
            app.change(connection, "/api/stops", {"name": "A", "position": 1})
            app.change(connection, "/api/stops", {"name": "B", "position": 2})
            sale = {
                "id": "qr-test",
                "number": 7,
                "timestamp": "2026-01-02T10:00:00-05:00",
                "origin": 1,
                "destination": 2,
                "origin_name": "A",
                "destination_name": "B",
                "cents": 125,
                "bus": "B1",
                "driver": "D1",
            }
            app.change(connection, "/api/sync", sale)
        status, _, result = self.request("GET", "/api/ticket/qr-test")
        self.assertEqual(status, 200)
        self.assertEqual(result["number"], 7)
        self.assertEqual(result["origin_name"], "A")
