"""Create the first administrator account from a local interactive console."""

import getpass
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

from .auth import (
    AuthenticationConfigurationError,
    build_password_hash,
    build_secret_hash,
    default_admin_config_path,
    generate_totp_secret,
    load_admin_config,
    verify_credentials,
    validate_username,
)


def _ensure_outside_project(path):
    project_root = Path(__file__).resolve().parents[1]
    try:
        path.resolve().relative_to(project_root)
    except ValueError:
        return
    raise AuthenticationConfigurationError(
        "La configuración debe guardarse fuera de la carpeta del proyecto"
    )


def _restrict_permissions(path):
    if os.name == "nt":
        username = os.environ.get("USERNAME")
        if not username:
            raise OSError("No se pudo identificar la cuenta de Windows")
        domain = os.environ.get("USERDOMAIN")
        account = f"{domain}\\{username}" if domain else username
        result = subprocess.run(
            [
                "icacls",
                str(path),
                "/inheritance:r",
                "/grant:r",
                f"{account}:(F)",
                "SYSTEM:(F)",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode:
            raise OSError("No se pudieron restringir los permisos del archivo")
    else:
        path.chmod(0o600)


def write_admin_config(
    username, password, path=None, restrict_permissions=True, totp_secret=None
):
    username = validate_username(username)
    password_hash = build_password_hash(password)
    totp_secret = totp_secret or generate_totp_secret()
    recovery_codes = [secrets.token_urlsafe(24) for _ in range(10)]
    config_path = Path(path).expanduser().resolve() if path else default_admin_config_path()
    _ensure_outside_project(config_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    content = json.dumps(
        {
            "username": username,
            "password_hash": password_hash,
            "totp_secret": totp_secret,
            "recovery_hashes": [build_secret_hash(code) for code in recovery_codes],
        },
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    created = False
    try:
        descriptor = os.open(str(config_path), flags, 0o600)
        created = True
        with os.fdopen(descriptor, "wb") as config_file:
            config_file.write(content)
            config_file.flush()
            os.fsync(config_file.fileno())
        if restrict_permissions:
            _restrict_permissions(config_path)
    except FileExistsError as exc:
        raise AuthenticationConfigurationError(
            "Ya existe una cuenta inicial; no se sobrescribió"
        ) from exc
    except Exception:
        if created:
            try:
                config_path.unlink()
            except OSError:
                pass
        raise
    return config_path, recovery_codes


def upgrade_admin_mfa(username, password, path=None, restrict_permissions=True):
    config_path = Path(path).expanduser().resolve() if path else default_admin_config_path()
    _ensure_outside_project(config_path)
    current = load_admin_config(config_path, allow_legacy_mfa=True)
    if current.totp_secret:
        raise AuthenticationConfigurationError("La autenticación de doble factor ya está configurada")
    if not verify_credentials(username, password, current):
        raise AuthenticationConfigurationError("Las credenciales actuales no son válidas")
    totp_secret = generate_totp_secret()
    recovery_codes = [secrets.token_urlsafe(24) for _ in range(10)]
    content = json.dumps(
        {
            "username": current.username,
            "password_hash": current.password_hash,
            "totp_secret": totp_secret,
            "recovery_hashes": [build_secret_hash(code) for code in recovery_codes],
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
        print(
            "La configuración inicial requiere una consola interactiva local.",
            file=sys.stderr,
        )
        return 2
    if sys.argv[1:] == ["--upgrade-mfa"]:
        try:
            username = input("Usuario administrador existente: ").strip()
            password = getpass.getpass("Contraseña actual: ")
            config_path, totp_secret, recovery_codes = upgrade_admin_mfa(username, password)
        except (AuthenticationConfigurationError, OSError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print("Doble factor activado:", config_path)
        print("Añada este secreto a su aplicación TOTP:", totp_secret)
        print("Códigos de recuperación de un solo uso (guárdelos fuera del servidor):")
        for code in recovery_codes:
            print(code)
        return 0
    try:
        username = validate_username(input("Usuario administrador (sin valor predeterminado): ").strip())
        password = getpass.getpass("Contraseña nueva (14-128 caracteres): ")
        confirmation = getpass.getpass("Repita la contraseña: ")
        if password != confirmation:
            raise ValueError("Las contraseñas no coinciden")
        totp_secret = generate_totp_secret()
        config_path, recovery_codes = write_admin_config(
            username, password, totp_secret=totp_secret
        )
    except (AuthenticationConfigurationError, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("Cuenta inicial creada. No se guardó la contraseña en texto claro.")
    print("Configuración externa:", config_path)
    print("Añada este secreto a su aplicación TOTP y guárdelo en un lugar seguro:", totp_secret)
    print("Códigos de recuperación de un solo uso (guárdelos fuera del servidor):")
    for code in recovery_codes:
        print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
