<p align="center">
  <img src="docs/images/banner.png" alt="BatteryBar: every mouse, one battery dashboard" width="100%">
</p>

<p align="center">
  <a href="https://github.com/cozytreason/BatteryBar/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/cozytreason/BatteryBar?label=download&color=6fcf97"></a>
  <a href="https://github.com/cozytreason/BatteryBar/actions/workflows/build.yml"><img alt="Build" src="https://github.com/cozytreason/BatteryBar/actions/workflows/build.yml/badge.svg"></a>
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0f1115">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/github/license/cozytreason/BatteryBar?color=0f1115"></a>
</p>

**BatteryBar** shows the battery level of all your gaming mice in one small, free Windows app, without opening each brand's heavy software. It sits in the system tray, warns you before a mouse runs flat, and estimates how many hours of use are left.

> [!NOTE]
> BatteryBar is a young project. Supported mice are listed in [Supported mice](#supported-mice). Everything else is still detected and shown, just without a battery level.

## Download

1. Go to the **[latest release](https://github.com/cozytreason/BatteryBar/releases/latest)**.
2. Download **`BatteryBar-Setup.exe`** and run it. No admin rights needed.
3. Windows may say *"Windows protected your PC"* because the app isn't code-signed yet. Click **More info → Run anyway**.

Prefer no installer? Download **`BatteryBar-portable.zip`**, unzip it anywhere, and run `BatteryBar.exe`. Keep the `_internal` folder next to it.

## What it looks like

| Overview | History | Settings |
|---|---|---|
| <img src="docs/images/overview.png" alt="Overview tab" width="300"> | <img src="docs/images/history.png" alt="History tab" width="300"> | <img src="docs/images/settings.png" alt="Settings tab" width="300"> |

*Screenshots use BatteryBar's built-in demo data.*

## Features

- **Every mouse on one screen:** level, connection (2.4 GHz, Bluetooth or cable), charging state and time left.
- **One card per mouse:** a mouse that switches between its dongle, Bluetooth and cable stays one card.
- **Tray icon:** a small battery that fills and changes colour with your lowest mouse. Hover over it for every level.
- **Low-battery notifications:** one Windows notification per drop, at levels you choose. No repeated nagging.
- **Time-left estimates:** learned from how fast each battery actually drains. It starts from the manufacturer's rated battery life and switches to your real usage once it has enough readings.
- **History:** a battery-over-time chart for the last 24 hours or 7 days, with charging shown separately.
- **Honest readings:** a mouse that's asleep shows *"Asleep or switched off"* with its last known level, never a made-up 0%. A mouse BatteryBar can't read says so instead of guessing.
- **Light and local:** around 40–70 MB of memory, no account, no internet, no telemetry.
- **Launch at startup** and **keep running in the tray**, both optional.

## Supported mice

| Mouse | 2.4 GHz dongle | USB cable | Bluetooth |
|---|---|---|---|
| Razer Viper V3 Pro SE | ✅ Verified | ✅ Verified (+ charging) | — |
| Razer Naga V2 HyperSpeed | ✅ Verified | — | ✅ Verified |
| Razer Basilisk X HyperSpeed | 🟡 Experimental | — | 🟡 Experimental |
| Other Bluetooth mice | — | — | 🟡 If Windows knows the level |
| Any other mouse | Detected, battery not supported yet | | |

**Verified** means checked against Razer Synapse on real hardware. **Experimental** means it should work but hasn't been confirmed yet. If you own one, a [device report](https://github.com/cozytreason/BatteryBar/issues/new?template=device_report.yml) would help. Details, USB IDs and known quirks are in **[docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)**.

Want your mouse supported? See **[docs/ADDING_A_DEVICE.md](docs/ADDING_A_DEVICE.md)**. A diagnostics report from you is usually all that's needed to start.

## Using BatteryBar

- **Closing the window** keeps BatteryBar running in the tray (you can change this in Settings). To quit, right-click the tray icon and choose **Quit BatteryBar**.
- **Hover over** a card's time left to see what the estimate is based on.
- **Settings:** check interval (30 s – 5 min), low and critical alert levels, notifications, launch at startup, keep running in the tray, and permission to read Razer batteries.
- **Diagnostics:** run `BatteryBar.exe --diag` to create a report you can attach to an issue. It contains no serial numbers or Bluetooth addresses.

## FAQ

<details>
<summary><b>Why does my mouse show a different % on Bluetooth than on its dongle?</b></summary>

Some mice report their battery differently in each mode. The Razer Naga V2 HyperSpeed, for example, reported 52% over Bluetooth and 36% over its receiver at the same moment, and Razer Synapse showed the same split. BatteryBar passes on exactly what the mouse says and doesn't adjust it.
</details>

<details>
<summary><b>The percentage hasn't dropped for hours. Is it stuck?</b></summary>

Probably not. Mouse batteries are measured by the mouse itself, and many gauges hold a value for a long time (especially just after charging), then drop in a jump. If Razer Synapse shows the same number, BatteryBar is reading correctly.
</details>

<details>
<summary><b>Why does the time left say "Razer's rated life, until learned"?</b></summary>

Before BatteryBar has watched your mouse drain for a while, it uses the manufacturer's rated battery life, which is usually optimistic. Once it has seen a steady drop (about 45 minutes of use for Razer mice), it switches to your real rate. After each charge it starts from the rate it learned last time.
</details>

<details>
<summary><b>Do I need Razer Synapse?</b></summary>

No. BatteryBar reads supported Razer mice directly. It's fine to run both at once.
</details>

<details>
<summary><b>Is it safe? Does it change my mouse settings?</b></summary>

BatteryBar only *asks* for the battery level and charging state. It can't send any other kind of command to a mouse: there's no code for changing DPI, lighting, buttons, polling rate or firmware. It asks for your permission before it talks to a Razer mouse at all. It never reads your mouse movements or clicks.
</details>

More help: **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)**.

## Privacy

Everything stays on your PC. BatteryBar has no account, makes no network connections and collects no telemetry. Settings, battery history and logs are stored in `%APPDATA%\BatteryBar` (open it from **Settings → Open data folder**). Delete that folder to remove all of BatteryBar's data.

## Building from source

Requirements: Windows 10/11 and Python 3.10+.

| What | How |
|---|---|
| Run the app from source | double-click `run_app.bat` (add `--demo` for simulated mice) |
| Console version and diagnostics | `run.bat`, `run.bat diag` |
| Build `BatteryBar.exe` | double-click `build.bat` → `dist\BatteryBar\BatteryBar.exe` |
| Build the installer too | install [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run `build.bat` |
| Run the tests | `pip install pytest`, then `python -m pytest` |

Pushing a tag such as `v0.3.1` makes GitHub Actions build the installer and portable zip and attach them to a release.

How the code is organised, and why: **[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)**.

## Contributing

Bug reports, device reports and pull requests are welcome. See **[CONTRIBUTING.md](CONTRIBUTING.md)**. The most useful thing you can do is test BatteryBar with your mouse and report what happens.

## Acknowledgements

- Razer battery protocol details (packet layout and the read-only battery and charging commands) come from the documentation in [OpenRazer](https://github.com/openrazer/openrazer) (GPL-2.0). BatteryBar's implementation is independent and contains no OpenRazer code.
- Built with [PySide6 / Qt](https://www.qt.io/qt-for-python) and [hidapi](https://github.com/trezor/cython-hidapi).

BatteryBar isn't affiliated with Razer or any other mouse maker. Product names are trademarks of their owners.

## Licence

[MIT](LICENSE) © cozytreason
