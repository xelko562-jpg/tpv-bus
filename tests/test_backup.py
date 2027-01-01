import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.backup import (
    check_sqlite_integrity,
    checksum_path_for,
    decrypt_backup,
    snapshot_database,
    verify_checksum,
)


class BackupTests(unittest.TestCase):
    def test_snapshot_uses_consistent_sqlite_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.sqlite3"
            connection = sqlite3.connect(path)
            try:
                connection.execute("CREATE TABLE sales(id TEXT PRIMARY KEY, cents INTEGER)")
                connection.execute("INSERT INTO sales VALUES('sale-1', 125)")
                connection.commit()
            finally:
                connection.close()

            snapshot = snapshot_database(path)
            restored = sqlite3.connect(":memory:")
            try:
                restored.deserialize(snapshot)
                self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(
                    restored.execute("SELECT id,cents FROM sales").fetchone(),
                    ("sale-1", 125),
                )
            finally:
                restored.close()

    def test_checksum_detects_changes_and_missing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "tpvbus-1.sqlite3.age"
            archive.write_bytes(b"contenido-cifrado-de-prueba")
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            checksum = checksum_path_for(archive)
            checksum.write_text(f"{digest}  {archive.name}\n", encoding="ascii")
            self.assertEqual(verify_checksum(archive), digest)
            archive.write_bytes(b"contenido-alterado")
            with self.assertRaises(ValueError):
                verify_checksum(archive)
            with self.assertRaises(FileNotFoundError):
                verify_checksum(archive, Path(directory) / "no-existe.sha256")
            with self.assertRaises(FileNotFoundError):
                verify_checksum(Path(directory) / "no-existe.age")

    def test_integrity_check_accepts_sqlite_and_rejects_garbage(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "ok.sqlite3"
            connection = sqlite3.connect(database)
            try:
                connection.execute("CREATE TABLE t(x)")
                connection.commit()
            finally:
                connection.close()
            self.assertTrue(check_sqlite_integrity(database))
            garbage = Path(directory) / "roto.sqlite3"
            garbage.write_bytes(b"esto no es sqlite")
            with self.assertRaises(RuntimeError):
                check_sqlite_integrity(garbage)

    def test_decrypt_never_overwrites_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "tpvbus-1.sqlite3.age"
            archive.write_bytes(b"cifrado")
            identity = Path(directory) / "identity.txt"
            identity.write_text("AGE-SECRET-KEY-TEST", encoding="ascii")
            output = Path(directory) / "restaurada.sqlite3"
            output.write_bytes(b"base-productiva")
            with self.assertRaises(FileExistsError):
                decrypt_backup(archive, identity, output)
            self.assertEqual(output.read_bytes(), b"base-productiva")


if __name__ == "__main__":
    unittest.main()
