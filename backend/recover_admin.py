"""Rotate the administrator password and MFA factors using a local recovery code."""

import getpass
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

from . import auth
from .setup_admin import _restrict_permissions


def rotate_admin_config(username, recovery_code, new_password, path=None, restrict_permissions=True):
    config_path = Path(path).expanduser().resolve() if path else auth.default_admin_config_path()
    current = auth.load_admin_config(config_path)
    if not hmac.compare_digest(username, current.username):
        raise auth.AuthenticationConfigurationError("La cuenta no coincide")
    matched = next(
        (
            index
            for index, encoded in enumerate(current.recovery_hashes)
            if auth.verify_secret(recovery_code, encoded)
        ),
        None,
    )
    if matched is None:
        raise auth.AuthenticationConfigurationError("El código de recuperación no es válido")

    password_hash = auth.build_password_hash(new_password)
    totp_secret = auth.generate_totp_secret()
    recovery_codes = [secrets.token_urlsafe(24) for _ in range(10)]
    recovery_hashes = [auth.build_secret_hash(code) for code in recovery_codes]
    content = json.dumps(
        {
            "username": current.username,
            "password_hash": password_hash,
            "totp_secret": totp_secret,
            "recovery_hashes": recovery_hashes,
        },
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    temporary_path = config_path.with_name(
        config_path.name + "." + secrets.token_hex(8) + ".tmp"
    )
    descriptor = os.open(str(temporary_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as config_file:
            config_file.write(content)
            config_file.flush()
            os.fsync(config_file.fileno())
        if restrict_permissions:
            _restrict_permissions(temporary_path)
        os.replace(temporary_path, config_path)
    except Exception:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise
    return config_path, totp_secret, recovery_codes


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("La recuperación requiere una consola interactiva local.", file=sys.stderr)
        return 2
    try:
        username = input("Usuario administrador: ").strip()
        recovery_code = getpass.getpass("Código de recuperación de un solo uso: ")
        password = getpass.getpass("Nueva contraseña (14-128 caracteres): ")
        confirmation = getpass.getpass("Repita la contraseña: ")
        if password != confirmation:
            raise ValueError("Las contraseñas no coinciden")
        path, totp_secret, recovery_codes = rotate_admin_config(
            username, recovery_code, password
        )
    except (auth.AuthenticationConfigurationError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Credenciales rotadas:", path)
    print("Nuevo secreto TOTP:", totp_secret)
    print("Nuevos códigos de recuperación (guárdelos fuera del servidor):")
    for code in recovery_codes:
        print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
