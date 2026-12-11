> Developer notes kept for maintainers; user documentation is in the README and docs/.

# HANDOFF

- Version: 0.3.1 (adds experimental Basilisk X HyperSpeed: 1532:0083, transaction 0xFF, no charging query; Bluetooth by name)
- Previously 0.3.0 (desktop app: src/batterybar/gui, PySide6; console kept) (one card per mouse across cable, dongle and Bluetooth) (console preview + time-left estimates: measured / previous-charge / rated-life fallbacks). Verified vs Synapse: SE cable 00DE, Naga receiver 00B4. SE dongle 00DF still Experimental.. Phase: Phase 1 foundation plus an early, **unverified** Phase 2 slice, built at the owner's request (console first, GUI later).
- First hardware run (2026-12-11, owner): SE dongle 00DF read 73% / not charging; SE cable 00DE answered status 0x02 with a non-matching command (fix: wait for matching reply, try other interfaces, log replies in `diag`); Naga receiver answered timeout (mouse asleep?). Nothing yet Verified against Synapse. 35 automated tests pass using fakes/mocks on Linux.
- Implemented: models, settings (JSON, corruption-safe), monitor (stale/backoff/hybrid-mode guard), notification logic, mock provider, Windows HID discovery with ContainerId grouping, Razer provider (read-only, allowlisted), Bluetooth via Windows' own battery value, console UI (`watch`/`once`/`diag`).
- Desktop app (0.3.0): window matching owner's mockup, tray icon showing lowest level, Windows notifications via tray, close-to-tray, launch at startup (HKCU Run, exe only), 7-day history chart (core/history.py), single instance, first-run Razer permission dialog, --diag report. Packaging: build.bat + packaging/BatteryBar.spec (PyInstaller one-folder) + installer/BatteryBar.iss (Inno Setup, per-user) + GitHub Actions. The Windows exe has NOT been built or run yet (built from Linux only to validate the spec).
- Not implemented: LICENSE (owner decision pending), code signing (SmartScreen will warn on first run).
- Owner's mouse is the Viper V3 Pro SE (not the standard V3 Pro). SE IDs 00DE/00DF are from Windows hardware-ID listings; cable vs dongle mapping and transaction ID 0x1F are unconfirmed.
- Hypotheses to verify on hardware: feature-report handling through hidapi on Windows (report-ID byte, which HID collection answers); Viper/Naga response byte positions; Naga Bluetooth battery exposure; interaction with Synapse running.
- Restrictions: mice only; Razer packets only after user approval; allowlist is 1532:00DE/00DF (Viper V3 Pro SE) and 1532:00B4 (Naga V2 HyperSpeed) only; no other commands can be built (`razer.build_request`).
- Next: owner runs `docs/development/HARDWARE_TEST_GUIDE.md`, sends results, fix protocol details, then tray/GUI.
- Time-left estimates: linear fit over samples since last charge, on 'use time' (gaps > 15 min capped). Needs 45 min + 1.5 points with Razer 0-255 levels (2 h + 3 points otherwise); falls back to last learned rate, then Razer rated life. Not yet checked against real drain on the owner's mice.
- All owner hardware Verified vs Synapse: SE dongle 00DF, SE cable 00DE, Naga receiver 00B4.
