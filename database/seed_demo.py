"""Carga un catálogo de prueba solo si el catálogo está vacío."""
import importlib.util
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("tpv",root/"backend/app.py")
app=importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
names=["Ambato","Salcedo","Latacunga","Machachi","Quito","Guayllabamba",
       "Cayambe","Otavalo","Ibarra","El Juncal","San Gabriel","Tulcán"]
app.initialize()
with app.connect() as c:
    if c.execute("SELECT COUNT(*) FROM stops").fetchone()[0] or c.execute("SELECT COUNT(*) FROM fares").fetchone()[0]:
        raise SystemExit("El catálogo ya contiene datos. No se modificó.")
    for i,name in enumerate(names,1):
        app.change(c,"/api/stops",{"name":name,"position":i})
    for a in range(1,len(names)+1):
        for b in range(1,len(names)+1):
            if a!=b:
                app.change(c,"/api/fares",{"origin":a,"destination":b,"cents":abs(a-b)*50,"effective":"2020-01-01"})
    catalog=app.get_data(c,"/api/catalog",{})
catalog["demo"]=True
path=root/"database/demo-catalog.json"
with path.open("x",encoding="utf-8") as f:
    json.dump(catalog,f,ensure_ascii=False,indent=2)
print("Catálogo de demostración cargado:",len(names),"paradas,",len(catalog["fares"]),"tarifas.")
