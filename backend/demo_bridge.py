"""Enlace local de demostración entre el emulador tpv-test y el panel."""
import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

root=Path(__file__).resolve().parents[1]
if str(root) not in sys.path:
    sys.path.insert(0,str(root))
from backend import app as panel

adb=root/"android-app/.tools/sdk/platform-tools/adb.exe"
serial="emulator-5554"
base="/sdcard/Android/data/ec.coop22.tpv/files/bridge"
pattern=re.compile(r"^[sc]-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.json$")

def command(*args):
    p=subprocess.run([str(adb),"-s",serial,*args],capture_output=True,timeout=12)
    if p.returncode: raise RuntimeError(p.stderr.decode("utf-8","replace"))
    return p.stdout

def deliver(name, data):
    """Entrega un mensaje del emulador al panel como registro de demostración."""
    obj=json.loads(data)
    if not obj.get("demo"):
        raise ValueError("El mensaje no está marcado como demostración")
    endpoint="/api/sync" if name.startswith("s-") else "/api/close"
    if endpoint=="/api/sync":
        # Las ventas de demostración no pertenecen a una terminal registrada.
        obj.pop("terminal_id",None)
        obj.pop("ticket_ref",None)
    with panel.connect() as c:
        return panel.change(c,endpoint,obj)

def cycle():
    if b"tpv-test" not in command("emu","avd","name"): return
    with urlopen("http://127.0.0.1:8080/api/catalog",timeout=5) as r:
        if not json.load(r).get("demo"): return
    names=command("shell","ls",base+"/outbox").decode().splitlines()
    command("shell","mkdir","-p",base+"/acks")
    ack_names=set(command("shell","ls",base+"/acks").decode().splitlines())
    # Las ventas se envían antes que los cierres de caja.
    for name in sorted((n.strip() for n in names if pattern.fullmatch(n.strip())),key=lambda n:(n[0]!="s",n)):
        ack=Path(name).stem+".ack"
        if ack in ack_names: continue
        data=command("exec-out","cat",base+"/outbox/"+name)
        try:
            deliver(name,data)
        except (ValueError,LookupError,KeyError,TypeError,sqlite3.Error) as error:
            print("Demostración rechazada:",name,str(error)[:160],flush=True)
            continue
        command("shell","touch",base+"/acks/"+ack)
        print("Demostración recibida:",name,flush=True)

if __name__=="__main__":
    print("Enlace local de prueba iniciado.",flush=True)
    while True:
        try: cycle()
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
            print("Esperando emulador o panel:",str(e)[:160],flush=True)
        time.sleep(3)
