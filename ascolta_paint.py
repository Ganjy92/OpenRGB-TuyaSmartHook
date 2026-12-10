"""
Ascolta un dispositivo Tuya e stampa i DP che cambiano, decodificando i DP raw
(51, 52, 61) in esadecimale. Serve a capire il formato di paint_colour_data
mentre si "dipingono" i LED dall'app Smart Life.

Uso:  python ascolta_paint.py "Battletron Smart desk light Strip" [--devices percorso\\devices.json]
"""

import argparse
import base64
import json
import os
import time

import tinytuya

p = argparse.ArgumentParser(description="Stampa i DP che cambiano su un dispositivo Tuya")
p.add_argument("nome", help="Nome del dispositivo in devices.json")
p.add_argument("--devices", default=os.path.join(os.path.expanduser("~"), "devices.json"),
               help="File creato da 'tinytuya wizard' (default: devices.json nella cartella utente)")
args = p.parse_args()

with open(args.devices, encoding="utf-8") as f:
    devices = json.load(f)
dev = next(d for d in devices if d["name"] == args.nome)

d = tinytuya.Device(dev["id"], dev["ip"], dev["key"], version=float(dev["version"]))
d.set_socketPersistent(True)
print(f"In ascolto su {args.nome} ({dev['ip']}). Ctrl+C per uscire.")
print("Stato iniziale:", d.status())

ultimo = time.time()
while True:
    data = d.receive()
    if data and "dps" in data:
        for dp, val in data["dps"].items():
            riga = f"{time.strftime('%H:%M:%S')}  DP {dp} = {val}"
            if dp in ("51", "52", "61") and isinstance(val, str):
                try:
                    riga += f"   HEX: {base64.b64decode(val).hex(' ')}"
                except Exception:
                    pass
            print(riga, flush=True)
    if time.time() - ultimo > 8:
        d.heartbeat(nowait=True)
        ultimo = time.time()
