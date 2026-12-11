# Compatibility

What BatteryBar can read today, and how sure we are.

| Status | Meaning |
|---|---|
| ✅ **Verified** | Tested on real hardware and checked against the manufacturer's software (e.g. Razer Synapse). |
| 🟡 **Experimental** | Code exists and should work, but hasn't been confirmed on real hardware yet. |
| ⚪ **Detected only** | Shown in BatteryBar, but its battery can't be read (yet). |
| ⛔ **Unsupported** | Deliberately not queried. |

## Mice

| Mouse | Connection | USB ID | Battery | Charging | Status | Notes |
|---|---|---|---|---|---|---|
| Razer Viper V3 Pro SE | 2.4 GHz (HyperSpeed dongle) | `1532:00DF` | ✅ matches Synapse | ✅ | ✅ Verified | |
| Razer Viper V3 Pro SE | USB cable | `1532:00DE` | ✅ matches Synapse | ✅ shows *Charging* | ✅ Verified | Right after plugging in, the first reply can be stale; BatteryBar ignores it. |
| Razer Viper V3 Pro SE | HyperPolling dongle (sold separately) | unknown | — | — | ⚪ Detected only | Not tested yet. A diagnostics report would let us add it. |
| Razer Naga V2 HyperSpeed | 2.4 GHz receiver | `1532:00B4` | ✅ matches Synapse | n/a (AA cell) | ✅ Verified | |
| Razer Naga V2 HyperSpeed | Bluetooth | `068E:00B5` ("Naga V2 HS") | ✅ matches Synapse | n/a (AA cell) | ✅ Verified | The mouse reports a different level on Bluetooth than on its receiver (52% vs 36% at the same moment, same in Synapse), so the % can jump when you switch mode. |
| Razer Basilisk X HyperSpeed | 2.4 GHz receiver | `1532:0083` | 🟡 from OpenRazer | n/a (AA cell) | 🟡 Experimental | Uses transaction ID `0xFF` (unlike the mice above). Not yet tested on real hardware: please send a device report. |
| Razer Basilisk X HyperSpeed | Bluetooth | name match | 🟡 if Windows has the level | n/a (AA cell) | 🟡 Experimental | Matched by its Bluetooth name until someone sends its Bluetooth ID. |
| Other Bluetooth mice | Bluetooth | any | 🟡 if Windows shows a battery % in *Settings → Bluetooth & devices* | unknown | 🟡 Experimental | BatteryBar reads the level Windows already has. |
| Other mice | any | any | — | — | ⚪ Detected only | Shown as *Not supported yet*. |

### Deliberately not queried

These look similar to supported mice but are different products, so BatteryBar won't send them anything until someone tests them:

| Mouse | USB IDs |
|---|---|
| Razer Viper V3 Pro (non-SE) | `1532:00C0`, `1532:00C1` |
| Razer Viper V3 HyperSpeed | `1532:00B8` |
| Razer Naga V2 Pro | `1532:00A7`, `1532:00A8` |
| Razer Basilisk V3 X HyperSpeed | (different product from the Basilisk X HyperSpeed) |

## How to read the table

- **"One card per mouse":** when a supported mouse is on its dongle and its cable (or Bluetooth) at the same time, BatteryBar shows one card and uses whichever connection answers. You can turn this off in Settings if you use two identical mice at once.
- **Battery levels come from the mouse.** BatteryBar doesn't adjust them. AA-cell levels in particular are the mouse's own estimate.
- **Keyboards with a "mouse" interface:** many keyboards and combo receivers present a mouse-type interface. BatteryBar keeps those off the main list unless they're known mice. `--diag` lists them.
- **Wired-only mice:** from USB information alone, a plain wired mouse looks the same as a wireless receiver, so BatteryBar shows *Not supported yet* rather than claiming *no battery*.

## Sources

- Razer USB IDs and the read-only battery and charging commands (`0x07/0x80`, `0x07/0x84`, transaction ID `0x1F`) are from [OpenRazer](https://github.com/openrazer/openrazer)'s driver documentation (GPL-2.0, no code copied). The Viper V3 Pro SE isn't in OpenRazer: its IDs and behaviour were confirmed on real hardware.
- Rated battery life used for first estimates: Viper V3 Pro SE up to 95 h at 1000 Hz; Naga V2 HyperSpeed about 250 h on 2.4 GHz and 400 h on Bluetooth with an alkaline AA; Basilisk X HyperSpeed up to 285 h on HyperSpeed and 450 h on Bluetooth (Razer specifications).

Tested a mouse? Please [open a device report](https://github.com/cozytreason/BatteryBar/issues/new?template=device_report.yml), even if it didn't work.
