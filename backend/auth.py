"""Administrator authentication and in-memory session management."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import threading
import time
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

COOKIE_NAME = "tpv_session"
SESSION_TTL_SECONDS = 30 * 60
MIN_PASSWORD_LENGTH = 14
MAX_PASSWORD_LENGTH = 128
MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 5 * 60
LOGIN_BLOCK_SECONDS = 5 * 60


class AuthenticationConfigurationError(RuntimeError):
    """Raised when administrator configuration is missing or invalid."""


@dataclass(frozen=True)
class AdminConfig:
    username: str
    password_hash: str
    totp_secret: str
    recovery_hashes: tuple = ()


def default_admin_config_path():
    override = os.environ.get("TPV_ADMIN_CONFIG")
    if override:
        path = Path(override).expanduser().resolve()
    else:
        app_data = os.environ.get("APPDATA")
        if app_data:
            base = Path(app_data)
        else:
            base = Path.home() / ".config"
        path = (base / "TPV-BUS" / "admin.json").resolve()

    project_root = Path(__file__).resolve().parents[1]
    try:
        path.relative_to(project_root)
    except ValueError:
        return path
    raise AuthenticationConfigurationError(
        "La configuración del administrador debe estar fuera del proyecto"
    )


def validate_username(username):
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", username):
        raise ValueError("El usuario debe tener entre 3 y 64 caracteres ASCII válidos")
    return username


def validate_password(password):
    if not isinstance(password, str) or not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(
            "La contraseña debe tener entre 14 y 128 caracteres"
        )
    return password


def _scrypt(password, salt):
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2 ** 14,
        r=8,
        p=1,
        dklen=32,
    )


def build_password_hash(password, salt=None):
    validate_password(password)
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    if not isinstance(salt_bytes, bytes) or len(salt_bytes) < 16:
        raise ValueError("La sal scrypt debe tener al menos 16 bytes")
    return f"scrypt${salt_bytes.hex()}${_scrypt(password, salt_bytes).hex()}"


def build_secret_hash(secret):
    if not isinstance(secret, str) or len(secret) < 32 or len(secret) > 256:
        raise ValueError("El secreto de terminal no es válido")
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${_scrypt(secret, salt).hex()}"


def _parse_password_hash(encoded):
    try:
        algorithm, salt_hex, digest_hex = encoded.split("$")
        salt = bytes.fromhex(salt_hex)
        digest = bytes.fromhex(digest_hex)
    except (AttributeError, ValueError) as exc:
        raise AuthenticationConfigurationError(
            "El hash de contraseña del administrador no es válido"
        ) from exc
    if algorithm != "scrypt" or len(salt) < 16 or len(digest) != 32:
        raise AuthenticationConfigurationError(
            "El hash de contraseña del administrador no es válido"
        )
    return salt, digest


def verify_secret(secret, encoded):
    if not isinstance(secret, str) or len(secret) < 32 or len(secret) > 256:
        return False
    salt, expected_digest = _parse_password_hash(encoded)
    actual_digest = _scrypt(secret, salt)
    return hmac.compare_digest(actual_digest, expected_digest)


def generate_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret, at_time=None):
    if not isinstance(secret, str):
        raise ValueError("El secreto TOTP no es válido")
    try:
        key = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8))
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("El secreto TOTP no es válido") from exc
    counter = int((time.time() if at_time is None else at_time) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1000000:06d}"


def verify_totp(secret, token, at_time=None):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9]{6}", token):
        return False
    now = time.time() if at_time is None else at_time
    return any(
        hmac.compare_digest(totp_code(secret, now + offset * 30), token)
        for offset in (-1, 0, 1)
    )


def load_admin_config(path=None, allow_legacy_mfa=False):
    config_path = Path(path).expanduser().resolve() if path else default_admin_config_path()
    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            values = json.load(config_file)
    except FileNotFoundError as exc:
        raise AuthenticationConfigurationError(
            "No existe la cuenta inicial; ejecute python -m backend.setup_admin en este ordenador"
        ) from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthenticationConfigurationError(
            "No se pudo leer la configuración del administrador"
        ) from exc

    if not isinstance(values, dict):
        raise AuthenticationConfigurationError(
            "La configuración del administrador no es válida"
        )
    try:
        username = validate_username(values.get("username"))
        password_hash = values.get("password_hash")
        _parse_password_hash(password_hash)
        totp_secret = values.get("totp_secret")
        if allow_legacy_mfa and totp_secret is None:
            totp_secret = ""
        elif not isinstance(totp_secret, str) or len(totp_secret) != 32:
            raise AuthenticationConfigurationError(
                "La autenticación de doble factor no está configurada"
            )
        if totp_secret:
            base64.b32decode(totp_secret + "=" * ((8 - len(totp_secret) % 8) % 8))
        recovery_hashes = values.get("recovery_hashes", [])
        if not isinstance(recovery_hashes, list):
            raise AuthenticationConfigurationError(
                "Los códigos de recuperación no son válidos"
            )
        for encoded in recovery_hashes:
            _parse_password_hash(encoded)
    except (TypeError, ValueError) as exc:
        raise AuthenticationConfigurationError(
            "La configuración del administrador no es válida"
        ) from exc
    return AdminConfig(
        username=username,
        password_hash=password_hash,
        totp_secret=totp_secret,
        recovery_hashes=tuple(recovery_hashes),
    )


def verify_credentials(username, password, config=None):
    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or len(password) > MAX_PASSWORD_LENGTH
    ):
        return False
    config = config or load_admin_config()
    salt, expected_digest = _parse_password_hash(config.password_hash)
    try:
        actual_digest = _scrypt(password, salt)
    except (TypeError, ValueError):
        return False
    valid_username = hmac.compare_digest(
        username.encode("utf-8"), config.username.encode("utf-8")
    )
    valid_password = hmac.compare_digest(actual_digest, expected_digest)
    return valid_username and valid_password


class SessionManager:
    """Stores opaque, revocable administrator sessions in this process."""

    def __init__(self, ttl_seconds=SESSION_TTL_SECONDS, clock=None):
        if not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
            raise ValueError("La duración de sesión debe ser positiva")
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.time
        self._sessions = {}
        self._lock = threading.RLock()

    def create(self, username):
        token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            expired = [
                existing
                for existing, entry in self._sessions.items()
                if entry["expires"] <= now
            ]
            for existing in expired:
                self._sessions.pop(existing, None)
            self._sessions[token] = {
                "user": username,
                "csrf": csrf_token,
                "expires": now + self.ttl_seconds,
            }
        return token, csrf_token

    def get(self, token):
        if not token:
            return None
        with self._lock:
            entry = self._sessions.get(token)
            if not entry:
                return None
            if entry["expires"] <= self._clock():
                self._sessions.pop(token, None)
                return None
            return dict(entry)

    def session_user(self, token):
        entry = self.get(token)
        return entry["user"] if entry else None

    def csrf_token(self, token):
        entry = self.get(token)
        return entry["csrf"] if entry else None

    def is_valid(self, token):
        return self.get(token) is not None

    def destroy(self, token):
        if token:
            with self._lock:
                self._sessions.pop(token, None)


class LoginRateLimiter:
    """Applies a short per-client lockout after repeated failed logins."""

    def __init__(
        self,
        max_attempts=MAX_LOGIN_ATTEMPTS,
        window_seconds=LOGIN_WINDOW_SECONDS,
        block_seconds=LOGIN_BLOCK_SECONDS,
        clock=None,
    ):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self._clock = clock or time.time
        self._failures = {}
        self._lock = threading.RLock()

    def remaining_block(self, key):
        now = self._clock()
        with self._lock:
            state = self._failures.get(key)
            if not state:
                return 0
            blocked_until = state.get("blocked_until", 0)
            if blocked_until > now:
                return max(1, int(blocked_until - now))
            if now - state["started"] >= self.window_seconds:
                self._failures.pop(key, None)
            return 0

    def failed(self, key):
        now = self._clock()
        with self._lock:
            state = self._failures.get(key)
            if not state or now - state["started"] >= self.window_seconds:
                state = {"started": now, "attempts": 0}
                self._failures[key] = state
            state["attempts"] += 1
            if state["attempts"] >= self.max_attempts:
                state["blocked_until"] = now + self.block_seconds

    def succeeded(self, key):
        with self._lock:
            self._failures.pop(key, None)


SESSION_MANAGER = SessionManager()
LOGIN_RATE_LIMITER = LoginRateLimiter()


def cookie_token(cookie_header):
    if not cookie_header:
        return None
    cookie = SimpleCookie()
    try:
        cookie.load(cookie_header)
    except CookieError:
        return None
    morsel = cookie.get(COOKIE_NAME)
    return morsel.value if morsel else None


def cookie_header(token, max_age=SESSION_TTL_SECONDS):
    return (
        f"{COOKIE_NAME}={token}; HttpOnly; Secure; SameSite=Strict; "
        f"Path=/; Max-Age={int(max_age)}"
    )


def clear_cookie_header():
    return (
        f"{COOKIE_NAME}=; HttpOnly; Secure; SameSite=Strict; "
        "Path=/; Max-Age=0"
    )
