> Developer notes kept for maintainers; user documentation is in the README and docs/.

# Decisions
1. Console first, GUI later (owner request); core is UI-independent so a PySide6 front end can reuse it.
2. Single `hidapi` dependency; Windows properties via `ctypes` (no extra packages).
3. Razer queries gated by an explicit first-run approval, stored in settings.
4. Unknown USB mice are never labelled wired-only/no-battery; that needs a verified list.
5. Razer protocol re-implemented from OpenRazer's documented layout, not copied (GPL-2.0).
6. LICENSE left for the owner to choose.
7. Time-left estimates count only time BatteryBar was running (gaps capped at 15 min), so PC-off periods don't inflate them; shown as hours of use, never calendar dates.
8. No-wait estimates: after a charge/new cells use the previously learned drain rate; before any learning use the manufacturer's rated life. Always labelled with its basis.
9. One card per known multi-mode mouse (owner request): catalogued Razer models with one device present, or exactly one cable + one dongle of the same model, share one ID; the cable is used when both are plugged in. Two dongles of one model stay separate. Setting merge_connection_modes=false turns this off for owners of two identical mice. This overrides the brief's 'no merging on model alone' default by owner decision.
10. Extends 9: a known mouse's connections (cable, Bluetooth, receiver; at most one of each) form one card. Paths are tried cable > Bluetooth > receiver, then the one that answered last is tried first; the first CURRENT reading wins. Needed because a receiver stays listed while its mouse is on Bluetooth or cable.
11. Estimate sanity checks (owner bug: 'about 24330 h'): a drain rate is used only if the line fit explains the readings (R^2 >= 0.6) and the implied full-battery life is within rated/4..rated*4 (or 1..2000 h without a rating). Bad rates saved by older versions are ignored. Display caps at '1000+ h'.
12. Desktop app on PySide6 (Qt): native tray + notifications, renders offscreen so the UI can be screenshot-checked without Windows. PyInstaller one-folder + Inno Setup per-user installer (no admin). Unused Qt parts stripped in the spec.
