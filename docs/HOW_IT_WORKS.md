# How BatteryBar works

A tour of the code for anyone curious or wanting to contribute.

## The big picture

```
 ┌─────────────── every refresh (30 s – 5 min) ───────────────┐
 │                                                             │
 │  Discovery ──► which mice are connected?                    │
 │     │          (Windows HID list, grouped per physical      │
 │     │           device, cable/dongle/Bluetooth joined)      │
 │     ▼                                                       │
 │  Providers ──► what is each battery level?                  │
 │     │          (Razer protocol, Windows Bluetooth level)    │
 │     ▼                                                       │
 │  Monitor ────► decides what to show: current, last known,   │
 │     │          asleep, disconnected; alerts; time left      │
 │     ▼                                                       │
 │  App window, tray icon, notifications, history chart        │
 └─────────────────────────────────────────────────────────────┘
```

Hardware work runs on a background thread, so the window never freezes while a mouse is slow to answer.

## Folder map

| Path | What's there |
|---|---|
| `src/batterybar/core/` | No hardware, no UI: data model, monitor, alerts, estimates, settings, history |
| `src/batterybar/providers/` | Talking to Windows and devices: discovery, Razer, Bluetooth, demo/mock devices |
| `src/batterybar/gui/` | The desktop app (PySide6): window, cards, chart, tray, settings |
| `src/batterybar/cli.py` | Console version and the diagnostics report |
| `tests/` | 90+ automated tests using fake devices; no hardware needed |
| `packaging/`, `installer/`, `build.bat` | Building `BatteryBar.exe` and the installer |
| `.github/workflows/build.yml` | GitHub builds a release when a version tag is pushed |

## 1. Discovery: which mice are there?

`providers/windows_hid.py` asks Windows for its list of HID devices (only the descriptions, never input), then:

1. **Keeps mice:** HID interfaces with usage *Generic Desktop / Mouse* on USB or Bluetooth. Laptop touchpads (I²C) are ignored.
2. **Groups interfaces per physical device** using Windows' *ContainerId*, so one mouse with five interfaces is one card.
3. **Recognises known models** by exact USB ID (e.g. `1532:00DF`), or Bluetooth ID and name.
4. **Joins connections of one mouse** (cable, dongle, Bluetooth) into one card for known models, since a receiver stays listed even when its mouse is on cable or Bluetooth.
5. **Sets aside uncertain devices:** something with both a mouse and a keyboard interface that isn't a known mouse might be a keyboard, so it's kept off the main list.

## 2. Providers: reading the battery

| Provider | How | Used for |
|---|---|---|
| `providers/razer.py` | Razer's 90-byte HID feature report, read-only commands only: *get battery* `0x07/0x80` (0–255) and *get charging* `0x07/0x84` | Razer mice in the catalog, after the user approves |
| `providers/bluetooth.py` | Reads the battery level Windows already keeps for Bluetooth devices (the number shown in Windows Settings) | Bluetooth mice |

**Safety rules built into the code:**
- `razer.build_request()` refuses to build anything except the two read commands. There is no code path for DPI, lighting, buttons, polling rate or firmware.
- Only exact allowlisted USB IDs are ever queried; look-alike models are excluded on purpose.
- Nothing is sent to a Razer mouse until the user says yes.
- A receiver reporting *0* or *timeout* means "mouse asleep or off", never "0 %".

## 3. Monitor: deciding what to show

`core/monitor.py` runs one refresh:

- **Current / last known / asleep / disconnected:** a missing reply shows the last good level as *Last known* instead of inventing a value. A device that disappears shows *Disconnected* for 10 minutes, then goes away.
- **Mode switches:** if a mouse moves from dongle to cable, any late reply from the old connection is thrown away.
- **Backoff:** a mouse that keeps failing is asked less often, then retried.
- **One broken device never blocks the others.**

## 4. Time-left estimates

`core/estimates.py`:

1. Records each fresh level, counting only time while BatteryBar was running ("hours of use"), so a PC that was off overnight doesn't stretch the estimate.
2. Fits a straight line through the readings since the last charge. The slope is the drain rate.
3. Uses it only if it's believable: the line must explain the readings well, and the implied battery life must be within ¼× to 4× the rated life.
4. Falls back in order: **measured** → **rate learned last charge** → **manufacturer's rated life**.
5. Never estimates while charging, for wired-only mice, or from stale data.

Razer mice report 0–255, finer than whole percent, so estimates are ready after about 45 minutes of use instead of 2 hours.

## 5. Alerts

`core/notifications.py` fires one low and one critical alert per drop, re-arming only after the level recovers by 5 points or the mouse charges, with a cooldown. Stale or unknown readings never trigger an alert.

## 6. The app

`gui/app.py` holds the window, tray icon, single-instance guard (opening it twice brings up the existing window), the first-run Razer permission dialog, and launch-at-startup (a per-user *Run* registry entry, no admin rights). `gui/present.py` turns a reading into the words and colours on a card. It's plain Python, so it's unit-tested.

## Data files

All in `%APPDATA%\BatteryBar`:

| File | Contents |
|---|---|
| `settings.json` | Your settings |
| `history.json` | Readings used for time-left estimates |
| `history_log.json` | 7 days of levels for the History chart |
| `batterybar.log` | Warnings and errors (verbose with `--debug`) |
| `diagnostics.txt` | Written by `--diag` |

No serial numbers or Bluetooth addresses are stored.

## Design decisions

The reasoning behind the main choices (why PySide6, why cards merge, why estimates are bounded, …) is in [development/DECISIONS.md](development/DECISIONS.md).
