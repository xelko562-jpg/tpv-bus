"""Create a consistent SQLite snapshot, encrypt it with age, and upload with rclone.

Usage:
    python -m backend.backup
        Reads TPV_DATABASE_PATH, TPV_BACKUP_RECIPIENT, TPV_BACKUP_REMOTE and
        TPV_BACKUP_DIR and creates/uploads an encrypted snapshot.

    python -m backend.backup --verify ARCHIVO.age
        Verifies the .sha256 checksum next to the encrypted archive.

    python -m backend.backup --verify ARCHIVO.age --identity IDENTIDAD.txt --output RESTAURADA.sqlite3
        Verifies checksum, decrypts to a NEW file (never overwrites) and runs
        PRAGMA integrity_check on the result.
"""

import hashlib
import hmac
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def snapshot_database(database_path):
    database_path = Path(database_path).expanduser().resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"No existe la base de datos configurada: {database_path}")
    source = sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True)
    target = sqlite3.connect(":memory:")
    try:
        source.backup(target)
        integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"La copia SQLite no es íntegra: {integrity}")
        return target.serialize()
    finally:
        target.close()
        source.close()


def _require_tool(name):
    if not shutil.which(name):
        raise RuntimeError(
            f"No se encontró la herramienta '{name}'. Instálela y vuelva a intentarlo."
        )


def checksum_path_for(archive_path):
    archive_path = Path(archive_path)
    return archive_path.with_suffix(archive_path.suffix + ".sha256")


def verify_checksum(archive_path, checksum_path=None):
    archive_path = Path(archive_path)
    if not archive_path.is_file():
        raise FileNotFoundError(f"No existe el archivo cifrado: {archive_path}")
    checksum_path = Path(checksum_path) if checksum_path else checksum_path_for(archive_path)
    if not checksum_path.is_file():
        raise FileNotFoundError(f"No existe el archivo de suma SHA-256: {checksum_path}")
    expected = checksum_path.read_text(encoding="ascii").strip().split(None, 1)
    if not expected or not re.fullmatch(r"[0-9a-fA-F]{64}", expected[0]):
        raise ValueError("El archivo .sha256 no tiene un formato válido")
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    if not hmac.compare_digest(digest.casefold(), expected[0].casefold()):
        raise ValueError("La suma SHA-256 no coincide con el archivo cifrado")
    return digest


def check_sqlite_integrity(database_path):
    database_path = Path(database_path).expanduser().resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"No existe la base de datos: {database_path}")
    connection = sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.DatabaseError as exc:
        raise RuntimeError("El archivo descifrado no es una base SQLite válida") from exc
    finally:
        connection.close()
    if integrity != "ok":
        raise RuntimeError(f"La base restaurada no es íntegra: {integrity}")
    return True


def decrypt_backup(archive_path, identity_path, output_path):
    archive_path = Path(archive_path).expanduser().resolve()
    identity_path = Path(identity_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    if output_path.exists():
        raise FileExistsError(
            f"No se sobrescribe el archivo existente: {output_path}"
        )
    if not identity_path.is_file():
        raise FileNotFoundError(f"No existe la identidad age: {identity_path}")
    verify_checksum(archive_path)
    _require_tool("age")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            "age",
            "--decrypt",
            "--identity",
            str(identity_path),
            "--output",
            str(output_path),
            str(archive_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            "age no pudo descifrar la copia: " + (result.stderr.strip() or "error desconocido")
        )
    try:
        check_sqlite_integrity(output_path)
    except Exception:
        try:
            output_path.unlink()
        except OSError:
            pass
        raise
    return output_path


def create_backup(database_path, recipient, remote, backup_directory):
    if not recipient or not remote:
        raise ValueError("Configure TPV_BACKUP_RECIPIENT y TPV_BACKUP_REMOTE")
    backup_directory = Path(backup_directory)
    backup_directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    filename = f"tpvbus-{stamp}.sqlite3.age"
    encrypted_path = backup_directory / filename
    snapshot = snapshot_database(database_path)
    _require_tool("age")
    subprocess.run(
        ["age", "--recipient", recipient, "--output", str(encrypted_path)],
        input=snapshot,
        check=True,
    )
    digest = hashlib.sha256(encrypted_path.read_bytes()).hexdigest()
    checksum_path = checksum_path_for(encrypted_path)
    checksum_path.write_text(f"{digest}  {filename}\n", encoding="ascii")
    _require_tool("rclone")
    remote_file = remote.rstrip("/") + "/" + filename
    subprocess.run(["rclone", "copyto", str(encrypted_path), remote_file], check=True)
    subprocess.run(
        [
            "rclone",
            "copyto",
            str(checksum_path),
            remote_file + ".sha256",
        ],
        check=True,
    )
    return encrypted_path, digest


def _run_verify(arguments):
    archive = None
    identity = None
    output = None
    index = 0
    while index < len(arguments):
        option = arguments[index]
        if option in ("--verify", "--identity", "--output") and index + 1 < len(arguments):
            value = arguments[index + 1]
            if option == "--verify":
                archive = value
            elif option == "--identity":
                identity = value
            else:
                output = value
            index += 2
            continue
        raise ValueError("Opción no reconocida: " + option)
    if not archive:
        raise ValueError("Indique el archivo cifrado con --verify ARCHIVO.age")
    if identity or output:
        if not (identity and output):
            raise ValueError("Para descifrar indique --identity y --output juntos")
        restored = decrypt_backup(archive, identity, output)
        print(f"Copia verificada y descifrada en: {restored}")
        print("PRAGMA integrity_check: ok")
        return 0
    digest = verify_checksum(archive)
    print(f"Suma SHA-256 verificada: {digest}")
    return 0


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        if arguments:
            return _run_verify(arguments)
        database_path = os.environ.get("TPV_DATABASE_PATH", "")
        recipient = os.environ.get("TPV_BACKUP_RECIPIENT", "")
        remote = os.environ.get("TPV_BACKUP_REMOTE", "")
        backup_directory = os.environ.get("TPV_BACKUP_DIR", "/var/lib/tpvbus/backups")
        if not database_path:
            raise RuntimeError("TPV_DATABASE_PATH no está configurado")
        backup_path, digest = create_backup(
            database_path, recipient, remote, backup_directory
        )
        print(f"Copia cifrada y enviada: {backup_path}")
        print(f"SHA-256 del archivo cifrado: {digest}")
        return 0
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
