# Getting your mouse supported

BatteryBar only reads a battery in ways that are documented or proven safe. It never guesses at commands. Adding a mouse usually goes like this:

1. **You collect a diagnostics report** with the mouse connected in each mode you use (dongle, cable, Bluetooth): run `BatteryBar.exe --diag`. It has no serial numbers or addresses.
2. **You open a [device report](https://github.com/cozytreason/BatteryBar/issues/new?template=device_report.yml)** with the reports attached, plus what the mouse's own software shows for its battery at the same time.
3. **We check whether there's a documented way** to read that mouse (e.g. OpenRazer for Razer, or the standard Bluetooth Battery Service).
4. **A test build is added as 🟡 Experimental.** You try it and compare with the mouse's own software.
5. **Once it matches, it becomes ✅ Verified** in [COMPATIBILITY.md](COMPATIBILITY.md).

### What usually works

- **Razer mice that OpenRazer documents:** usually a small catalog entry in `src/batterybar/providers/razer.py` (exact USB ID, connection mode, battery type, rated life).
- **Bluetooth mice that show a battery % in Windows Settings:** often work already. If not, we add the Bluetooth name or ID so the card gets the right name and battery type.

### What usually doesn't (yet)

- **Mice with no documented protocol** on their 2.4 GHz receiver (many budget mice). Over Bluetooth they may still work.
- **Brands that only expose battery through their own software.** These need a documented, read-only way first. BatteryBar won't reverse-engineer unknown commands without careful testing, because a wrong command could change device settings.

### For contributors

- Catalog entries must use **exact USB IDs**. Never add a similar model "because it's probably the same".
- New providers implement `providers/base.py` (`handles()` and `read()`), return a structured `BatteryReading`, and must not raise for normal problems like a sleeping mouse.
- Add tests with fake replies (see `tests/test_hardware_logic.py`).
