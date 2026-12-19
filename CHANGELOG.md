# Changelog

## 0.3.2
- Razer Basilisk X HyperSpeed on Bluetooth is now ✅ verified (matches Synapse and Windows).
- Small internal improvements.

## 0.3.1
- **Razer Basilisk X HyperSpeed** support (AA cell, battery level only): Bluetooth ✅ verified against Synapse and Windows; HyperSpeed receiver (`1532:0083`) 🟡 experimental, using OpenRazer's documented read-only command. Receiver device reports welcome.
- GitHub releases now publish automatically (build permission fix).

## 0.3.0 — Desktop app
- New desktop app: Overview, History and Settings tabs in a dark design.
- Tray icon that fills and changes colour with your lowest battery; hover for every level.
- Windows notifications for low and critical battery.
- 7-day battery history chart, with charging shown separately.
- Settings: check interval, alert levels, launch at startup, keep running in tray, Razer permission, one card per mouse.
- `BatteryBar-Setup.exe` installer (per-user, no admin) and a portable zip, built automatically on GitHub.
- `BatteryBar.exe --diag` writes a shareable diagnostics report.

## 0.2.x — Smarter readings
- Time-left estimates: measured drain rate, falling back to the last charge's rate, then the manufacturer's rated life.
- Estimates use Razer's finer 0–255 levels (ready after ~45 min) and reject implausible rates (fixed an "about 24330 h" estimate after a flat stretch).
- One card per mouse across dongle, cable and Bluetooth; uses whichever connection answers.
- Razer Naga V2 HyperSpeed over Bluetooth recognised (`068E:00B5`).
- Battery % rounds down, matching Razer Synapse.
- Clearer disconnected cards; console view updates in place.

## 0.1.x — First version (console)
- Mouse discovery on Windows; Razer battery and charging via read-only commands; Bluetooth battery via Windows.
- Razer Viper V3 Pro SE (dongle `1532:00DF`, cable `1532:00DE`) and Naga V2 HyperSpeed verified against Synapse.
- Honest states: last known, asleep, disconnected, not supported; never a fake 0%.
