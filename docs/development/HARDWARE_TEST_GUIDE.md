> Developer notes kept for maintainers; user documentation is in the README and docs/.

# Owner test guide (first real-hardware run)

Nothing in this project has been run against real mice yet. These steps produce the evidence we need. Record what you see; don't skip the "what to send back" parts.

## 0. Setup
1. Install Python 3.10+ from python.org (tick "Add python.exe to PATH").
2. Double-click `run.bat --mock` once. You should see simulated mice. Press Q.

## 1. Look only (nothing is sent to any mouse)
`run.bat diag`
Send back the whole output (serial numbers are not printed). Do this three times: Viper V3 Pro SE on its dongle only; Viper V3 Pro SE on cable only (this tells us which of 1532:00DE / 00DF is which); Naga on 2.4 GHz only.

## 2. Allow the read-only Razer questions
`run.bat once --approve-razer` (or answer `y` at the prompt). It sends only "get battery" and "get charging state".

For each row, compare with Razer Synapse (a reference, not ground truth):
| Mouse / mode | BatteryBar % | Synapse % | Charging shown? | Notes |
|---|---|---|---|---|
| Viper V3 Pro SE, dongle | | | | |
| Viper V3 Pro SE, cable | | | | |
| Naga V2 HyperSpeed, 2.4 GHz | | | | |
| Naga V2 HyperSpeed, Bluetooth | | | | |

## 3. State changes (live view: `run.bat`, press R to refresh)
- Switch each mouse off / let it sleep: it must NOT show 0%; expect "unavailable" then "last known".
- Unplug the receiver: mouse card should become "Disconnected", never stay "connected".
- Viper V3 Pro SE: unplug the cable while running: one card, mode changes, no duplicate.
- If Synapse is open and BatteryBar misbehaves, note it (the two may compete for the device).

## 4. Safety stop
If anything odd happens to the mouse (DPI/lighting change, freeze), unplug it, run `run.bat --revoke-razer`, and tell me exactly what happened.
