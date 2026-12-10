"""
OpenRGB -> Tuya devices bridge.

OpenRGB sends colours to E1.31 (sACN) devices at 127.0.0.1;
this script receives them and forwards them to devices on the LAN via tinytuya.

Each Tuya device listens on its own E1.31 universe, defined in
bridge_devices.json (next to this script), for example:

    [
        {"name": "Five way ceiling lamp",    "universe": 1},
        {"name": "Battletron Mouse Pad XXL", "universe": 2}
    ]

"name" must match the name in devices.json (created by 'tinytuya wizard').
"channel" is optional (default 1).

ARGB strips/pads with DP 61 (paint_colour_data) can use multiple zones:
    {"name": "...", "universe": 3, "zones": 10, "segments": 20, "reverse": false}
- "zones": number of colours (max 10); in OpenRGB the E1.31 device must be
  configured with the same number of LEDs, type Linear.
- "segments": number of segments of the device (DP 61 header, default 20).
- "reverse": reverses the zone order.

Requirements:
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
    p = argparse.ArgumentParser(description="E1.31 (OpenRGB) -> Tuya devices bridge")
    p.add_argument("--devices", default="devices.json", help="File created by 'tinytuya wizard'")
    p.add_argument("--config", default=os.path.join(SCRIPT_DIR, "bridge_devices.json"),
                   help="List of devices/universes to drive")
    p.add_argument("--rate", type=float, default=5.0, help="Maximum updates per second per device")
    p.add_argument("--threshold", type=int, default=3, help="Minimum RGB change before sending an update")
    p.add_argument("--off-when-black", action="store_true", help="Turn devices off when the colour is black")
    return p.parse_args()


def load_targets(args):
    """Return [(devices.json entry, bridge_devices.json entry), ...]."""
    with open(args.devices, encoding="utf-8") as f:
        devices = {d["name"]: d for d in json.load(f)}

    if os.path.exists(args.config):
        with open(args.config, encoding="utf-8") as f:
            config = json.load(f)
    else:
        # fallback: first device only, universe 1
        config = [{"name": next(iter(devices)), "universe": 1}]

    targets = []
    for entry in config:
        dev = devices.get(entry["name"])
        if dev is None:
            print(f"WARNING: '{entry['name']}' not found in {args.devices}, skipped")
            continue
        if not dev.get("ip"):
            print(f"WARNING: '{entry['name']}' has no IP (run 'python -m tinytuya scan'), skipped")
            continue
        targets.append((dev, entry))
    if not targets:
        raise SystemExit("No devices to drive.")
    return targets


MAX_ZONES = 10  # verified on Battletron devices (11+ colours are rejected)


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
        self.latest = None  # last colour received from OpenRGB
        self.sent = None    # last colour sent to the device
        self.is_on = None

        self.bulb = tinytuya.BulbDevice(dev["id"], dev["ip"], dev["key"])
        self.bulb.set_version(float(dev.get("version") or 3.3))
        self.bulb.set_socketPersistent(True)  # avoid reopening the connection for every command
        self.bulb.set_socketRetryLimit(2)
        try:
            status = self.bulb.status()
        except Exception as e:
            status = e
        print(f"[{self.name}] {dev['ip']} v{dev.get('version')} -> universe {universe}, channel {channel}, zones {self.zones}")
        print(f"[{self.name}] status: {status}")

    # called from the sACN receiver thread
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
                except Exception as e:  # the device may disconnect: retry on the next loop
                    print(f"[{self.name}] send error: {e}")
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
            r = g = b = 1  # Tuya does not accept V=0 in colour mode
        # set_colour converts to HSV and sends the colour_data DP in 'colour' mode
        self.bulb.set_colour(r, g, b, nowait=True)

    def _apply_zones(self, rgb):
        # DP 61 paint_colour_data, "combination" mode: one message with
        # up to 10 HSV colours, spread in bands along the device.
        # Header: version 0, mode 3 (combination), effect 0, segment count, 0 (uniform)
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
    print("Listening for E1.31. Ctrl+C to quit.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        receiver.stop()


if __name__ == "__main__":
    main()
