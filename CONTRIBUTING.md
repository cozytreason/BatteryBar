# Contributing to BatteryBar

Thanks for helping! The most valuable contribution is simple: **try BatteryBar with your mouse and tell us what happened.**

## Reporting

- **A mouse works, half-works or doesn't work:** open a [device report](https://github.com/cozytreason/BatteryBar/issues/new?template=device_report.yml).
- **Something's broken:** open a [bug report](https://github.com/cozytreason/BatteryBar/issues/new?template=bug_report.yml).
- Attach a diagnostics report (`BatteryBar.exe --diag`) whenever you can. It contains no serial numbers or Bluetooth addresses.

## Working on the code

```bat
git clone https://github.com/cozytreason/BatteryBar
cd BatteryBar
run_app.bat --demo        :: the app with simulated mice
run.bat diag              :: what BatteryBar sees on your PC
python -m pytest          :: tests (pip install pytest first)
```

Start with [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

### Ground rules

1. **Never invent a reading.** No battery level without a real reply; unknown stays unknown; an asleep mouse is never 0%.
2. **Read-only.** Code must never change a device's settings (DPI, lighting, buttons, polling, firmware).
3. **Exact device IDs.** Only add models that someone has tested; don't assume look-alikes behave the same.
4. **Keep the core UI-free.** `core/` has no Qt and no hardware code; providers return structured readings.
5. **Add tests** with fake devices for any behaviour change, and keep `python -m pytest` green.
6. **Credit sources.** If protocol details come from another project, say so, and don't copy code from projects with incompatible licences.

### Pull requests

- Keep each PR focused on one change, and explain what you tested (which mouse, which connection).
- For device support, include before/after diagnostics and a comparison with the manufacturer's software.

By contributing you agree your work is licensed under the project's [MIT licence](LICENSE).
