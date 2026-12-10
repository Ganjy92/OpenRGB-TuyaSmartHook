"""
Ponte OpenRGB -> dispositivi Tuya.

OpenRGB invia i colori come dispositivi E1.31 (sACN) a 127.0.0.1;
questo script li riceve e li inoltra ai dispositivi in LAN con tinytuya.

Ogni dispositivo Tuya ascolta su un suo universo E1.31, definito in
bridge_devices.json (nella cartella dello script), per esempio:

    [
        {"name": "Five way ceiling lamp",    "universe": 1},
        {"name": "Battletron Mouse Pad XXL", "universe": 2}
    ]

"name" deve corrispondere al nome in devices.json (creato da 'tinytuya wizard').
"channel" e' opzionale (default 1).

Per strisce/pad ARGB con DP 61 (paint_colour_data) si possono usare piu' zone:
    {"name": "...", "universe": 3, "zones": 10, "segments": 20, "reverse": false}
- "zones": numero di colori (max 10); in OpenRGB il dispositivo E1.31 va
  impostato con lo stesso numero di LED, tipo Linear.
- "segments": numero di segmenti del dispositivo (header del DP 61, default 20).
- "reverse": inverte l'ordine delle zone.

Requisiti:
    pip install tinytuya sacn
"""

import argparse
import base64
import colorsys
import json
import struct
import os
import threading
import time

import sacn
import tinytuya

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def parse_args():
    p = argparse.ArgumentParser(description="Ponte E1.31 (OpenRGB) -> dispositivi Tuya")
    p.add_argument("--devices", default="devices.json", help="File creato da 'tinytuya wizard'")
    p.add_argument("--config", default=os.path.join(SCRIPT_DIR, "bridge_devices.json"),
                   help="Elenco dispositivi/universi da pilotare")
    p.add_argument("--rate", type=float, default=5.0, help="Aggiornamenti massimi al secondo per dispositivo")
    p.add_argument("--threshold", type=int, default=3, help="Variazione minima RGB per inviare un aggiornamento")
    p.add_argument("--off-when-black", action="store_true", help="Spegne i dispositivi quando il colore e' nero")
    return p.parse_args()


def load_targets(args):
    """Restituisce [(voce devices.json, voce bridge_devices.json), ...]."""
    with open(args.devices, encoding="utf-8") as f:
        devices = {d["name"]: d for d in json.load(f)}

    if os.path.exists(args.config):
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
    else:
        # compatibilita': solo il primo dispositivo, universo 1
        config = [{"name": next(iter(devices)), "universe": 1}]

    targets = []
    for entry in config:
        dev = devices.get(entry["name"])
        if dev is None:
            print(f"ATTENZIONE: '{entry['name']}' non trovato in {args.devices}, ignorato")
            continue
        if not dev.get("ip"):
            print(f"ATTENZIONE: '{entry['name']}' senza IP (rilancia 'python -m tinytuya scan'), ignorato")
            continue
        targets.append((dev, entry))
    if not targets:
        raise SystemExit("Nessun dispositivo da pilotare.")
    return targets


MAX_ZONES = 10  # limite verificato sui dispositivi Battletron (11+ colori vengono rifiutati)


def rgb_to_tuya_hsv(r, g, b):
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    return round(h * 360) % 360, round(s * 1000), round(v * 1000)


class Bridge:
    def __init__(self, dev, entry, args):
        self.name = dev["name"]
        self.universe = int(entry["universe"])
        self.channel = int(entry.get("channel", 1))
        self.zones = max(1, min(MAX_ZONES, int(entry.get("zones", 1))))
        self.segments = int(entry.get("segments", 20))
        self.reverse = bool(entry.get("reverse", False))
        self.args = args
        universe, channel = self.universe, self.channel
        self.lock = threading.Lock()
        self.latest = None  # ultimo colore ricevuto da OpenRGB
        self.sent = None    # ultimo colore inviato al dispositivo
        self.is_on = None

        self.bulb = tinytuya.BulbDevice(dev["id"], dev["ip"], dev["key"])
        self.bulb.set_version(float(dev.get("version") or 3.3))
        self.bulb.set_socketPersistent(True)  # evita di riaprire la connessione ad ogni comando
        self.bulb.set_socketRetryLimit(2)
        try:
            status = self.bulb.status()
        except Exception as e:
            status = e
        print(f"[{self.name}] {dev['ip']} v{dev.get('version')} -> universo {universe}, canale {channel}, zone {self.zones}")
        print(f"[{self.name}] stato: {status}")

    # chiamato dal thread di ricezione sACN
    def on_dmx(self, data):
        start = self.channel - 1
        end = start + 3 * self.zones
        if len(data) < end:
            return
        rgb = tuple(data[start:end])  # (r1, g1, b1, r2, g2, b2, ...)
        with self.lock:
            self.latest = rgb

    def _changed(self, rgb):
        if self.sent is None:
            return True
        return any(abs(a - b) >= self.args.threshold for a, b in zip(rgb, self.sent))

    def run(self):
        period = 1.0 / self.args.rate
        while True:
            t0 = time.monotonic()
            with self.lock:
                rgb = self.latest
            if rgb is not None and self._changed(rgb):
                try:
                    self._apply(rgb)
                    self.sent = rgb
                except Exception as e:  # il dispositivo puo' disconnettersi: riprova al giro dopo
                    print(f"[{self.name}] errore invio: {e}")
            time.sleep(max(0.0, period - (time.monotonic() - t0)))

    def _apply(self, rgb):
        if self.args.off_when_black and max(rgb) == 0:
            if self.is_on is not False:
                self.bulb.turn_off(nowait=True)
                self.is_on = False
            return
        if self.is_on is not True:
            self.bulb.turn_on(nowait=True)
            self.is_on = True
        if self.zones > 1:
            self._apply_zones(rgb)
            return
        r, g, b = rgb
        if max(rgb) == 0:
            r = g = b = 1  # Tuya non accetta V=0 in modalita' colore
        # set_colour converte in HSV e manda il DP colour_data in modalita' 'colour'
        self.bulb.set_colour(r, g, b, nowait=True)

    def _apply_zones(self, rgb):
        # DP 61 paint_colour_data, modalita' "combinazione": un messaggio con
        # fino a 10 colori HSV, distribuiti a fasce lungo il dispositivo.
        # Header: versione 0, modo 3 (combinazione), effetto 0, n. segmenti, 0 (uniforme)
        colours = [rgb_to_tuya_hsv(*rgb[i:i + 3]) for i in range(0, 3 * self.zones, 3)]
        if self.reverse:
            colours.reverse()
        payload = bytes([0x00, 0x03, 0x00, self.segments, 0x00])
        payload += b"".join(struct.pack(">HHH", *c) for c in colours)
        self.bulb.set_value(61, base64.b64encode(payload).decode(), nowait=True)


def main():
    args = parse_args()
    bridges = [Bridge(dev, entry, args) for dev, entry in load_targets(args)]

    receiver = sacn.sACNreceiver(bind_address="0.0.0.0")
    receiver.start()
    for universe in sorted({b.universe for b in bridges}):
        listeners = [b for b in bridges if b.universe == universe]

        def callback(packet, listeners=listeners):
            for b in listeners:
                b.on_dmx(packet.dmxData)

        receiver.register_listener("universe", callback, universe=universe)

    for b in bridges:
        threading.Thread(target=b.run, name=b.name, daemon=True).start()
    print("In ascolto E1.31. Ctrl+C per uscire.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        receiver.stop()


if __name__ == "__main__":
    main()
