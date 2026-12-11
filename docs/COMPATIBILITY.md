# Compatibility

Status words: **Verified** (tested on physical hardware, reproducible), **Experimental** (code exists, not yet physically validated), **Reported working**, **Unsupported**, **Unknown**. Verified rows were compared with Razer Synapse by the owner on her own hardware (Windows, 2026-12-11).

Protocol source for the Naga row: OpenRazer (GPL-2.0) driver headers/sources — product IDs, transaction ID 0x1F, commands 0x07/0x80 (battery) and 0x07/0x84 (charging). Documentation only; no code copied. This is *evidence from another project*, not our own test.

| Mouse | Mode | USB ID | Discovery | Battery | Charging state | Status | Notes |
|---|---|---|---|---|---|---|---|
| Razer Viper V3 Pro SE | Wired USB | 1532:00DE | Verified | Verified: 76%, same as Synapse | Verified: Charging, same as Synapse | **Verified** | Not in OpenRazer. Live 2.4 GHz → cable switch: no crash; old dongle card shows Disconnected. One early mismatched reply right after plugging in (now filtered) |
| Razer Viper V3 Pro SE | 2.4 GHz (HyperSpeed dongle) | 1532:00DF | Verified | Verified: matches Synapse (owner check 2026-12-11) | Verified: Not charging | **Verified** | Transaction ID 0x1F works |
| Razer Viper V3 Pro SE | HyperPolling dongle (sold separately) | unknown | Not yet | — | — | Unknown | Only if the owner uses one |
| Razer Naga V2 HyperSpeed | 2.4 GHz (receiver) | 1532:00B4 | Verified | Verified: 36%, same as Synapse | n/a (AA cell) | **Verified** | OpenRazer lists only a receiver ID for this model |
| Razer Naga V2 HyperSpeed | Bluetooth | 068E:00B5 "Naga V2 HS" | Verified | Verified: 52%, same as Synapse (owner check 2026-12-11) | n/a (AA cell) | **Verified** | Level comes from Windows. The mouse reports a different level on Bluetooth than on its receiver (52% vs 36% at the same time; Synapse shows the same), so the % can jump when switching mode |
| Ordinary wired-only mouse | Wired USB | any | Not yet | n/a | n/a | Unknown | Can't be proven battery-less from USB data alone, so shown as "Unknown", not "no battery" |
| Razer Viper V3 Pro (non-SE), Viper V3 HyperSpeed, Naga V2 Pro | any | 00C0, 00C1 / 00B8 / 00A7, 00A8 | Detected only | Unsupported | — | Unsupported | Deliberately not queried — different products |

Known gap: the console build cannot prove a mouse is wired-only. It labels unrecognised USB mice "Unknown connection" with battery "not supported yet" rather than claiming "no battery". A verified wired-only list is a Phase 2 follow-up.

The owner's mouse is the **Viper V3 Pro SE**, not the standard Viper V3 Pro. They are different products and are not treated as interchangeable.

Owner check 2026-12-11: the AULA Hero 68 HE keyboard (has a mouse-type HID interface) is correctly kept off the main list as an uncertain device.

UGREEN MU008 (owner asked 2026-12-11): no published battery protocol; on 2.4 GHz it is treated as a generic mouse (detected, battery not supported). Not pursued over Bluetooth.
