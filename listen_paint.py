"""
Listen to a Tuya device and print the DPs that change, decoding the raw DPs
(51, 52, 61) as hex. Useful to work out the paint_colour_data format
while "painting" the LEDs from the Smart Life app.

Usage:  python listen_paint.py "Battletron Smart desk light Strip" [--devices path\\to\\devices.json]
"""

import argparse
import base64
import json
import os
import time

import tinytuya

p = argparse.ArgumentParser(description="Print the DPs that change on a Tuya device")
p.add_argument("name", help="Device name in devices.json")
p.add_argument("--devices", default=os.path.join(os.path.expanduser("~"), "devices.json"),
               help="File created by 'tinytuya wizard' (default: devices.json in the user folder)")
args = p.parse_args()

with open(args.devices, encoding="utf-8") as f:
    devices = json.load(f)
dev = next(d for d in devices if d["name"] == args.name)

d = tinytuya.Device(dev["id"], dev["ip"], dev["key"], version=float(dev["version"]))
d.set_socketPersistent(True)
print(f"Listening on {args.name} ({dev['ip']}). Ctrl+C to quit.")
print("Initial status:", d.status())

last = time.time()
while True:
    data = d.receive()
    if data and "dps" in data:
        for dp, val in data["dps"].items():
            line = f"{time.strftime('%H:%M:%S')}  DP {dp} = {val}"
            if dp in ("51", "52", "61") and isinstance(val, str):
                try:
                    line += f"   HEX: {base64.b64decode(val).hex(' ')}"
                except Exception:
                    pass
            print(line, flush=True)
    if time.time() - last > 8:
        d.heartbeat(nowait=True)
        last = time.time()
