"""Copia consistente de la base local sin modificar el original."""
import sqlite3
from datetime import datetime
from pathlib import Path
root=Path(__file__).resolve().parents[1]
source=root/"database/tpv.sqlite3"
if not source.exists(): raise SystemExit("Inicie primero el servidor.")
target=root/"backups"/("tpv-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".sqlite3")
with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
print("Copia creada:",target)
