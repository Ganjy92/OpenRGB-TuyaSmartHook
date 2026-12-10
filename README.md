# OpenRGB → Tuya Smart (ponte E1.31)

Questo ponte collega a [OpenRGB](https://openrgb.org) le luci Tuya / Smart Life della rete locale, come plafoniere, strisce LED e tappetini ARGB, senza passare dal cloud.

OpenRGB invia i colori a un dispositivo **E1.31 (sACN)** sull'indirizzo `127.0.0.1`. Lo script `tuya_openrgb_bridge.py` li riceve e li inoltra alle luci Tuya in LAN tramite [tinytuya](https://github.com/jasonacox/tinytuya).

```
OpenRGB ──E1.31/sACN (UDP 5568)──▶ tuya_openrgb_bridge.py ──tinytuya (LAN)──▶ luce Tuya
           universo 1, 2, 3...        un thread per dispositivo
```

Ogni luce Tuya ascolta su un **universo E1.31** diverso. Le lampade a colore singolo ricevono un solo colore. Le strisce o i pad ARGB che supportano il DP 61 (`paint_colour_data`) possono ricevere fino a 10 zone di colore.

Testato su Windows 11 con OpenRGB 1.1 e Python 3.13 (Microsoft Store).

## File

| File | A cosa serve |
|---|---|
| `tuya_openrgb_bridge.py` | Il ponte E1.31 → Tuya |
| `bridge_devices.json` | Indica quali luci pilotare e su quale universo |
| `installa_avvio_automatico.ps1` | Avvia il ponte in automatico all'accesso a Windows, senza finestra |
| `ascolta_paint.py` | Strumento di analisi: mostra i DP che cambiano su una luce, utile per capire i formati raw |
| `requirements.txt` | Dipendenze Python |

> **Attenzione:** `devices.json`, creato da `tinytuya wizard`, contiene la **local key** di ogni dispositivo. `tinytuya.json` contiene le credenziali dell'API cloud. Nessuno dei due va pubblicato: il `.gitignore` li esclude. Conviene tenerli fuori da cartelle sincronizzate come OneDrive, per esempio in `%USERPROFILE%\devices.json`.

---

## 1. Installare le dipendenze

Serve Python 3.10 o successivo. Va bene anche la versione del Microsoft Store, che mette `python` e `pythonw` nel PATH.

```powershell
python -m pip install -r requirements.txt
```

## 2. Ottenere ID, IP e local key delle luci

I dispositivi Tuya cifrano il traffico in LAN con una *local key*, che si ottiene una sola volta dalla piattaforma cloud Tuya.

1. Registra le luci nell'app **Smart Life** (o **Tuya Smart**).
2. Crea un account su <https://platform.tuya.com>, poi un **Cloud Project** con data center uguale alla regione dell'app (per l'Europa: *Central Europe Data Center*).
3. Nel progetto, apri *Devices → Link App Account* e collega l'account Smart Life con il QR code.
4. Copia **Access ID** e **Access Secret** del progetto.
5. Lancia il wizard dalla cartella in cui vuoi salvare `devices.json`, per esempio la cartella utente:

   ```powershell
   cd $env:USERPROFILE
   python -m tinytuya wizard
   ```

   Inserisci Access ID e Secret, e scegli la regione (`eu`). Alla fine rispondi **Y** alla domanda sulla scansione della rete locale, così vengono salvati anche gli **IP**.
6. Se in seguito l'IP di una luce cambia, oppure il ponte segnala `senza IP`, ripeti la scansione:

   ```powershell
   python -m tinytuya scan
   ```

   Per evitare il problema, assegna un IP fisso alle luci dal router.

## 3. Configurare `bridge_devices.json`

Ogni voce collega una luce, cercata per nome come compare in `devices.json`, a un universo E1.31:

```json
[
    {"name": "Five way ceiling lamp",             "universe": 1},
    {"name": "Battletron Mouse Pad XXL",          "universe": 2, "zones": 10, "segments": 12},
    {"name": "Battletron Smart desk light Strip", "universe": 3, "zones": 10, "segments": 20}
]
```

| Campo | Obbligatorio | Significato |
|---|---|---|
| `name` | sì | Nome esatto del dispositivo in `devices.json` |
| `universe` | sì | Universo E1.31 su cui il ponte ascolta per questa luce |
| `channel` | no (1) | Primo canale DMX del colore |
| `zones` | no (1) | Numero di colori (massimo 10), solo per i dispositivi con DP 61 |
| `segments` | no (20) | Numero di segmenti fisici della striscia o del pad, cioè l'header del DP 61 |
| `reverse` | no (false) | Inverte l'ordine delle zone |

Se `bridge_devices.json` manca, il ponte usa il primo dispositivo di `devices.json` sull'universo 1.

## 4. Aggiungere le luci in OpenRGB

In OpenRGB apri **Settings → E1.31 Devices** e aggiungi un dispositivo per ogni voce di `bridge_devices.json`:

| Impostazione OpenRGB | Valore |
|---|---|
| Name | quello che vuoi, per esempio il nome della luce |
| IP | `127.0.0.1` |
| Start Universe | lo stesso `universe` di `bridge_devices.json` |
| Start Channel | `1`, oppure il `channel` impostato |
| Number of LEDs | `1` per le lampade, oppure il valore di `zones` (per esempio `10`) |
| Type | `Single` con 1 LED, `Linear` con più zone |
| RGB Order | `RGB` |

Salva, poi fai **Rescan Devices**. Le luci compaiono nell'elenco dei dispositivi di OpenRGB e si comandano come le altre periferiche, con profili ed effetti.

## 5. Avviare il ponte

Avvio di prova, con l'output nel terminale:

```powershell
python tuya_openrgb_bridge.py --devices "$env:USERPROFILE\devices.json"
```

All'avvio il ponte stampa, per ogni luce, IP, versione del protocollo, universo e stato. Poi scrive `In ascolto E1.31.`

Opzioni utili:

| Opzione | Default | Descrizione |
|---|---|---|
| `--devices` | `devices.json` | Percorso del file creato dal wizard |
| `--config` | `bridge_devices.json` accanto allo script | Elenco delle luci e degli universi |
| `--rate` | `5` | Aggiornamenti massimi al secondo per luce. Le luci Tuya non reggono frequenze alte |
| `--threshold` | `3` | Variazione RGB minima perché il ponte invii un nuovo colore |
| `--off-when-black` | spento | Spegne la luce quando OpenRGB manda il nero |

## 6. Avvio automatico all'accesso

```powershell
powershell -ExecutionPolicy Bypass -File .\installa_avvio_automatico.ps1
```

Lo script crea il collegamento `Tuya OpenRGB bridge.lnk` nella cartella *Esecuzione automatica* dell'utente. Il collegamento lancia `pythonw.exe` (senza finestra) con `--devices %USERPROFILE%\devices.json`. Se il ponte non è già in esecuzione, lo avvia subito.

- Per un percorso diverso di `devices.json`: `-DevicesJson C:\percorso\devices.json`
- Per rimuovere l'avvio automatico: `... -File .\installa_avvio_automatico.ps1 -Rimuovi`

Per controllare che il ponte sia in esecuzione:

```powershell
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" | Where-Object CommandLine -like '*tuya_openrgb_bridge*' | Select ProcessId, CommandLine
```

---

## Dettagli tecnici

### Lampade a colore singolo

Il ponte usa `BulbDevice.set_colour()` di tinytuya. Il colore passa in modalità `colour` (HSV) e viene inviato in modalità *nowait* sulla stessa connessione persistente. Il nero diventa `(1,1,1)`, perché Tuya non accetta V=0 in modalità colore. In alternativa si può usare `--off-when-black`.

### Strisce e pad ARGB: DP 61 `paint_colour_data`

Per le zone multiple il ponte scrive il DP 61 in modalità *combinazione*. Il payload, codificato in base64, è fatto così:

```
00 03 00 <segmenti> 00   H1 S1 V1   H2 S2 V2   ...   (fino a 10 colori)
│  │  │   │          │   └─ ogni colore: 3 × uint16 big-endian (H 0-360, S 0-1000, V 0-1000)
│  │  │   │          └─ 0 = distribuzione uniforme
│  │  │   └─ numero di segmenti fisici del dispositivo
│  │  └─ effetto 0 (statico)
│  └─ modo 3 = combinazione
└─ versione 0
```

I colori vengono distribuiti a fasce lungo il dispositivo. Sui prodotti Battletron provati, 11 colori o più vengono rifiutati, per questo il limite è `MAX_ZONES = 10`.

Il formato è stato ricavato con `ascolta_paint.py`: si dipingono i LED dall'app Smart Life e si leggono i byte del DP 61.

```powershell
python ascolta_paint.py "Battletron Smart desk light Strip" --devices "$env:USERPROFILE\devices.json"
```

---

## Risoluzione problemi

### Il ponte non trova la luce, o segnala `senza IP`
- Controlla che `name` in `bridge_devices.json` sia identico a quello in `devices.json`.
- Rilancia `python -m tinytuya scan` per aggiornare gli IP.
- L'app Smart Life aperta sul telefono può occupare la connessione locale: chiudila.

### OpenRGB invia, ma la luce non cambia
- L'universo in OpenRGB deve coincidere con quello di `bridge_devices.json`, e l'IP deve essere `127.0.0.1`.
- Il firewall di Windows deve permettere a Python di ricevere UDP sulla porta 5568.
- Deve esserci una sola istanza del ponte (vedi il comando di controllo sopra).

### Dopo l'aggiornamento a OpenRGB 1.x non vengono più rilevate le RAM RGB (o la scheda madre o la GPU)

Questo problema non dipende dal ponte, ma è capitato sullo stesso PC dopo il passaggio da OpenRGB 1.0rc2 a 1.1. Le due DDR4 **T-Force RGB** (controller ENE, detector `ENE SMBus DRAM` / `T-Force Xtreem DDR4 DRAM`), montate insieme a due DDR4 senza RGB su una MSI PRO Z690-P DDR4, non comparivano più.

**Sintomo.** Nei log del servizio OpenRGB, in `C:\Program Files\OpenRGB\service_config\logs\` (quando OpenRGB gira come servizio) oppure in `%APPDATA%\OpenRGB\logs\`, c'era:

```
Start PawnIO: SmbusI801.bin
Could not open PawnIO, PawnIO initialization aborted
...
One or more I2C/SMBus interfaces failed to initialize.
```

Nessuna interfaccia SMBus Intel veniva registrata, quindi la fase *Detecting I2C DRAM modules* finiva senza trovare nulla.

**Cause.**
1. **Il driver PawnIO non era installato.** Su Windows, OpenRGB 1.x usa PawnIO al posto del vecchio WinRing0 per accedere all'SMBus.
2. **Altri software accedevano all'SMBus**: i residui di MSI Center (servizi Mystic Light e MSI Center, driver `NTIOLib`) e di SignalRGB (servizio e `SignalRgbDriver`), rimasti anche dopo la disinstallazione. Due programmi che scrivono insieme sui controller ENE delle RAM possono anche corromperne il firmware.

**Soluzione**, da una PowerShell aperta come amministratore:

1. Installa PawnIO. È firmato e funziona anche con *Integrità della memoria* (HVCI) attiva, che va lasciata accesa:
   ```powershell
   winget install namazso.PawnIO
   ```
2. Disinstalla MSI Center SDK, se presente:
   ```powershell
   & "C:\Program Files (x86)\MSI\MSI Center\unins000.exe"
   ```
3. Rimuovi i residui di SignalRGB, se il servizio è ancora presente dopo la disinstallazione:
   ```powershell
   Stop-Service SignalRgb.Service -Force; sc.exe delete SignalRgb.Service
   ```
   ```powershell
   sc.exe stop SignalRgbDriver; sc.exe delete SignalRgbDriver
   ```
4. **Riavvia il PC.** In questo modo si scaricano i vecchi driver e il servizio OpenRGB ripete il rilevamento con PawnIO.
5. Controlla il log:
   ```powershell
   Get-ChildItem "C:\Program Files\OpenRGB\service_config\logs" | Sort LastWriteTime | Select -Last 1 | Get-Content | Select-String "PawnIO|I2C interface|DRAM|ENE|T-Force"
   ```
   Non deve più comparire `Could not open PawnIO`, e le RAM devono risultare registrate.

Per controllare che i driver siano a posto:

```powershell
Get-CimInstance Win32_SystemDriver | Where-Object Name -match 'PawnIO|NTIOLib|SignalRgb|WinRing' | Select Name, State
```

Deve comparire solo `PawnIO`, in stato `Running`. Evita anche di tenere aperti HWiNFO o CPU-Z mentre OpenRGB rileva i dispositivi.
