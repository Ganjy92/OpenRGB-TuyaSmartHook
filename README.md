# OpenRGB → Tuya Smart (E1.31 bridge)

This bridge connects Tuya / Smart Life lights on your local network, such as ceiling lamps, LED strips and ARGB mouse pads, to [OpenRGB](https://openrgb.org), without going through the cloud.

OpenRGB sends colours to an **E1.31 (sACN)** device at `127.0.0.1`. The `tuya_openrgb_bridge.py` script receives them and forwards them to the Tuya lights on the LAN using [tinytuya](https://github.com/jasonacox/tinytuya).

```
OpenRGB ──E1.31/sACN (UDP 5568)──▶ tuya_openrgb_bridge.py ──tinytuya (LAN)──▶ Tuya light
           universe 1, 2, 3...        one thread per device
```

Each Tuya light listens on its own **E1.31 universe**. Single-colour lamps take one colour. ARGB strips and pads that support DP 61 (`paint_colour_data`) can take up to 10 colour zones.

Tested on Windows 11 with OpenRGB 1.1 and Python 3.13 (Microsoft Store).

## Files

| File | Purpose |
|---|---|
| `tuya_openrgb_bridge.py` | The E1.31 → Tuya bridge |
| `bridge_devices.json` | Which lights to drive and on which universe |
| `install_autostart.ps1` | Starts the bridge automatically at Windows logon, without a window |
| `listen_paint.py` | Analysis tool: prints the DPs that change on a light, useful to work out raw formats |
| `requirements.txt` | Python dependencies |

> **Warning:** `devices.json`, created by `tinytuya wizard`, contains the **local key** of every device. `tinytuya.json` contains your cloud API credentials. Neither file should be published, and `.gitignore` excludes both. Keep them out of synced folders such as OneDrive, for example in `%USERPROFILE%\devices.json`.

---

## 1. Install the dependencies

You need Python 3.10 or later. The Microsoft Store version works too, and puts `python` and `pythonw` on the PATH.

```powershell
python -m pip install -r requirements.txt
```

## 2. Get the ID, IP and local key of your lights

Tuya devices encrypt LAN traffic with a *local key*, which you get once from the Tuya cloud platform.

1. Add the lights in the **Smart Life** (or **Tuya Smart**) app.
2. Create an account on <https://platform.tuya.com>, then a **Cloud Project** whose data center matches the app's region (for Europe: *Central Europe Data Center*).
3. In the project, open *Devices → Link App Account* and link your Smart Life account with the QR code.
4. Copy the project's **Access ID** and **Access Secret**.
5. Run the wizard from the folder where you want `devices.json` saved, for example your user folder:

   ```powershell
   cd $env:USERPROFILE
   python -m tinytuya wizard
   ```

   Enter the Access ID and Secret, and pick the region (`eu`). At the end, answer **Y** when asked to scan the local network, so the **IP addresses** are saved too.
6. If a light's IP changes later, or the bridge reports `has no IP`, scan again:

   ```powershell
   python -m tinytuya scan
   ```

   To avoid this, give the lights a fixed IP in your router.

## 3. Configure `bridge_devices.json`

Each entry maps a light, looked up by its name in `devices.json`, to an E1.31 universe:

```json
[
    {"name": "Five way ceiling lamp",             "universe": 1},
    {"name": "Battletron Mouse Pad XXL",          "universe": 2, "zones": 10, "segments": 12},
    {"name": "Battletron Smart desk light Strip", "universe": 3, "zones": 10, "segments": 20}
]
```

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Exact device name in `devices.json` |
| `universe` | yes | E1.31 universe the bridge listens on for this light |
| `channel` | no (1) | First DMX channel of the colour |
| `zones` | no (1) | Number of colours (max 10), only for devices with DP 61 |
| `segments` | no (20) | Number of physical segments of the strip or pad, i.e. the DP 61 header |
| `reverse` | no (false) | Reverses the zone order |

If `bridge_devices.json` is missing, the bridge uses the first device in `devices.json` on universe 1.

## 4. Add the lights in OpenRGB

In OpenRGB, open **Settings → E1.31 Devices** and add one device for each entry in `bridge_devices.json`:

| OpenRGB setting | Value |
|---|---|
| Name | anything, for example the light's name |
| IP | `127.0.0.1` |
| Start Universe | the same `universe` as in `bridge_devices.json` |
| Start Channel | `1`, or the `channel` you set |
| Number of LEDs | `1` for lamps, or the `zones` value (for example `10`) |
| Type | `Single` with 1 LED, `Linear` with multiple zones |
| RGB Order | `RGB` |

Save, then click **Rescan Devices**. The lights show up in OpenRGB's device list and can be controlled like any other device, with profiles and effects.

## 5. Run the bridge

Test run, with output in the terminal:

```powershell
python tuya_openrgb_bridge.py --devices "$env:USERPROFILE\devices.json"
```

At startup the bridge prints, for each light, its IP, protocol version, universe and status. Then it prints `Listening for E1.31.`

Useful options:

| Option | Default | Description |
|---|---|---|
| `--devices` | `devices.json` | Path of the file created by the wizard |
| `--config` | `bridge_devices.json` next to the script | List of lights and universes |
| `--rate` | `5` | Maximum updates per second per light. Tuya lights can't handle high rates |
| `--threshold` | `3` | Minimum RGB change before the bridge sends a new colour |
| `--off-when-black` | off | Turns the light off when OpenRGB sends black |

## 6. Start automatically at logon

```powershell
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
```

The script creates a `Tuya OpenRGB bridge.lnk` shortcut in the user's *Startup* folder. The shortcut runs `pythonw.exe` (no window) with `--devices %USERPROFILE%\devices.json`. If the bridge isn't already running, it starts it right away.

- For a different `devices.json` path: `-DevicesJson C:\path\to\devices.json`
- To remove the autostart: `... -File .\install_autostart.ps1 -Remove`

To check that the bridge is running:

```powershell
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" | Where-Object CommandLine -like '*tuya_openrgb_bridge*' | Select ProcessId, CommandLine
```

---

## Technical details

### Single-colour lamps

The bridge uses tinytuya's `BulbDevice.set_colour()`. The colour is sent in `colour` (HSV) mode, in *nowait* mode over the same persistent connection. Black becomes `(1,1,1)`, because Tuya doesn't accept V=0 in colour mode. Alternatively, use `--off-when-black`.

### ARGB strips and pads: DP 61 `paint_colour_data`

For multiple zones the bridge writes DP 61 in *combination* mode. The payload, base64-encoded, looks like this:

```
00 03 00 <segments> 00   H1 S1 V1   H2 S2 V2   ...   (up to 10 colours)
│  │  │   │          │   └─ each colour: 3 × big-endian uint16 (H 0-360, S 0-1000, V 0-1000)
│  │  │   │          └─ 0 = uniform distribution
│  │  │   └─ number of physical segments of the device
│  │  └─ effect 0 (static)
│  └─ mode 3 = combination
└─ version 0
```

The colours are spread in bands along the device. On the Battletron products tested, 11 or more colours are rejected, which is why the limit is `MAX_ZONES = 10`.

The format was worked out with `listen_paint.py`: paint the LEDs from the Smart Life app and read the DP 61 bytes.

```powershell
python listen_paint.py "Battletron Smart desk light Strip" --devices "$env:USERPROFILE\devices.json"
```

---

## Troubleshooting

### The bridge can't find a light, or reports `has no IP`
- Check that `name` in `bridge_devices.json` is identical to the one in `devices.json`.
- Run `python -m tinytuya scan` again to refresh the IP addresses.
- The Smart Life app open on your phone can hold the local connection: close it.

### OpenRGB is sending, but the light doesn't change
- The universe in OpenRGB must match the one in `bridge_devices.json`, and the IP must be `127.0.0.1`.
- Windows Firewall must allow Python to receive UDP on port 5568.
- Only one instance of the bridge should be running (see the check command above).

### After upgrading to OpenRGB 1.x, RGB RAM (or motherboard or GPU) is no longer detected

This problem isn't caused by the bridge, but it happened on the same PC after moving from OpenRGB 1.0rc2 to 1.1. Two **T-Force RGB** DDR4 sticks (ENE controller, detectors `ENE SMBus DRAM` / `T-Force Xtreem DDR4 DRAM`), installed alongside two non-RGB DDR4 sticks on an MSI PRO Z690-P DDR4, stopped showing up.

**Symptom.** The OpenRGB service logs, in `C:\Program Files\OpenRGB\service_config\logs\` (when OpenRGB runs as a service) or in `%APPDATA%\OpenRGB\logs\`, contained:

```
Start PawnIO: SmbusI801.bin
Could not open PawnIO, PawnIO initialization aborted
...
One or more I2C/SMBus interfaces failed to initialize.
```

No Intel SMBus interface was registered, so the *Detecting I2C DRAM modules* step found nothing.

**Causes.**
1. **The PawnIO driver wasn't installed.** On Windows, OpenRGB 1.x uses PawnIO instead of the old WinRing0 to access the SMBus.
2. **Other software was accessing the SMBus**: leftovers from MSI Center (Mystic Light and MSI Center services, `NTIOLib` drivers) and from SignalRGB (service and `SignalRgbDriver`), still there after uninstalling. Two programs writing to the RAM's ENE controllers at the same time can even corrupt their firmware.

**Fix**, from a PowerShell window run as administrator:

1. Install PawnIO. It is signed and works with *Memory Integrity* (HVCI) enabled, which you should leave on:
   ```powershell
   winget install namazso.PawnIO
   ```
2. Uninstall MSI Center SDK, if present:
   ```powershell
   & "C:\Program Files (x86)\MSI\MSI Center\unins000.exe"
   ```
3. Remove SignalRGB leftovers, if the service is still there after uninstalling:
   ```powershell
   Stop-Service SignalRgb.Service -Force; sc.exe delete SignalRgb.Service
   ```
   ```powershell
   sc.exe stop SignalRgbDriver; sc.exe delete SignalRgbDriver
   ```
4. **Restart the PC.** This unloads the old drivers, and the OpenRGB service runs detection again with PawnIO.
5. Check the log:
   ```powershell
   Get-ChildItem "C:\Program Files\OpenRGB\service_config\logs" | Sort LastWriteTime | Select -Last 1 | Get-Content | Select-String "PawnIO|I2C interface|DRAM|ENE|T-Force"
   ```
   `Could not open PawnIO` should no longer appear, and the RAM should be registered.

To check that the drivers are in order:

```powershell
Get-CimInstance Win32_SystemDriver | Where-Object Name -match 'PawnIO|NTIOLib|SignalRgb|WinRing' | Select Name, State
```

Only `PawnIO` should be listed, in the `Running` state. Also avoid keeping HWiNFO or CPU-Z open while OpenRGB detects devices.
