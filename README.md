# BatteryBar

Every mouse. One battery dashboard. Shows connected mice, how they're connected, and battery where it can genuinely be read. Runs in the system tray and warns you before a battery runs out.

**Status: experimental. Not yet tested on real hardware.** See `docs/COMPATIBILITY.md`.

## Desktop app (Windows 10/11)
- **Installed app:** run `BatteryBar-Setup.exe` (from a GitHub release, or build it yourself below). No admin rights needed.
- **From source:** double-click `run_app.bat` (first run installs what it needs into `.venv`). `run_app.bat --demo` shows three simulated devices.
- **Build the exe yourself:** double-click `build.bat` -> `dist\BatteryBar\BatteryBar.exe`. If Inno Setup 6 is installed it also makes `dist\BatteryBar-Setup.exe`.
- **GitHub:** pushing a tag like `v0.3.0` builds the installer and a portable zip and attaches them to a release (`.github/workflows/build.yml`).

Tabs: **Overview** (every device, level, time left), **History** (battery over the last 24 h / 7 days), **Settings** (refresh interval, alert levels, launch at startup, keep running in tray, Razer permission).
`BatteryBar.exe --diag` writes a diagnostics report and opens it.

## Console version
1. Install Python 3.10+ (python.org, tick "Add to PATH").
2. Double-click `run.bat` (first run sets up a private `.venv`).

| Command | What it does |
|---|---|
| `run.bat` | Live view, refreshes every 60 s. `R` refresh, `Q` quit |
| `run.bat once` | One scan, then exit |
| `run.bat diag` | Diagnostics report (no serial numbers/addresses) |
| `run.bat --mock` | Simulated mice, no hardware touched |
| `--interval 30/60/120/300` | Refresh seconds |
| `--approve-razer` / `--revoke-razer` | Allow / stop read-only Razer battery queries |
| `--no-estimates` | Hide the time-left estimates |

## Time-left estimates
Shown as "about N h of use". The line says where the number comes from:
- **(dropping ~X%/h)**: measured from this charge's readings. Razer mice need about
  45 minutes of use and a 1.5-point drop; other mice about 2 hours and 3 points.
- **(from your last charge / last batteries)**: right after charging or new AA cells,
  the drain rate learned last time is used, so there is no wait.
- **(Razer's rated life, until learned)**: the very first time only, from Razer's specs
  (Viper V3 Pro SE 95 h at 1000 Hz; Naga V2 HyperSpeed 250 h on 2.4 GHz, 400 h on Bluetooth).
Time when the PC is off or BatteryBar is closed doesn't count. No estimate while charging,
for wired-only mice, or from stale readings. AA-cell estimates are marked "rough".
History is kept in `%APPDATA%\BatteryBar\history.json` (device IDs, times and levels only).

One mouse = one card: a known mouse moving between its cable and its dongle keeps a single card. Own two of the same model? Set `"merge_connection_modes": false` in settings.json.

Local only: no network, no accounts, no admin rights. Settings: `%APPDATA%\BatteryBar\settings.json`.

Developers: `pip install pytest` then `pytest`. First hardware test: `docs/OWNER_TEST_GUIDE.md`.
