# Troubleshooting

### "Windows protected your PC" when installing or opening
BatteryBar isn't code-signed yet (certificates cost money). Click **More info → Run anyway**. You can check the download came from this repository's **Releases** page.

### My mouse shows "Asleep or switched off"
The dongle is plugged in but the mouse isn't answering. Move the mouse or click a button, then press **⟳** in BatteryBar. Wireless mice sleep to save power; that's normal.

### My mouse shows "Not supported yet"
BatteryBar can see the mouse but doesn't know how to read its battery. See [ADDING_A_DEVICE.md](ADDING_A_DEVICE.md); a diagnostics report helps a lot.

### My Bluetooth mouse shows "No battery data"
BatteryBar reads the level Windows keeps for Bluetooth devices. Open **Windows Settings → Bluetooth & devices**: if no battery % appears next to your mouse there, the mouse isn't sharing one with Windows.

### The % is different from my mouse's own software
- Check both at the same moment. Levels update at different times.
- A 1% difference is rounding. BatteryBar rounds down, like Razer Synapse.
- Some mice report different levels per connection (see [COMPATIBILITY.md](COMPATIBILITY.md)).

### The % hasn't changed for hours
Many mice hold one value for a long time and then drop in a jump, especially after charging. If the mouse's own software shows the same number, BatteryBar is right.

### The time left looks wrong
The first estimate uses the manufacturer's rated battery life, which is optimistic. After about 45 minutes of steady use (Razer) it switches to your real drain rate. Hover over the time left to see what it's based on.

### I don't see the tray icon
It may be hidden under the **^** arrow next to the clock. Drag it onto the taskbar to keep it visible.

### Razer mice show nothing
Check **Settings → Read Razer batteries** is on. BatteryBar asks for permission the first time and won't contact a Razer mouse without it.

### Collecting a diagnostics report
Run `BatteryBar.exe --diag` (or `run.bat diag` from source). A report opens in your text editor and's saved as `diagnostics.txt` in `%APPDATA%\BatteryBar`. It lists device IDs and readings, with no serial numbers or Bluetooth addresses. Attach it to an issue.

### Starting fresh
Quit BatteryBar and delete the `%APPDATA%\BatteryBar` folder. This resets settings, history and the Razer permission.
