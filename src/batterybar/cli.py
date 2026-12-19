"""BatteryBar console preview.

    python -m batterybar                 live view, refreshes on a timer
    python -m batterybar once            one scan, print, exit
    python -m batterybar diag            diagnostics report (safe to share)
    python -m batterybar --mock          simulated mice, no hardware touched

Keys in the live view (Windows): R = refresh now, Q = quit. Ctrl+C also quits.
"""

from __future__ import annotations

import argparse
import logging
import os
import platform
import sys
import time
from logging.handlers import RotatingFileHandler
from typing import Optional

from batterybar import __version__
from batterybar.core.models import (
    BatteryType, HostTransport, ChargeState, Compatibility, ConnectionMode, MouseStatus, ReadingStatus,
)
from batterybar.core.monitor import Monitor, Snapshot
from batterybar.core.notifications import Alert, NotificationTracker
from batterybar.core.settings import ALLOWED_INTERVALS, Settings, default_settings_path, load_settings, save_settings

log = logging.getLogger("batterybar")
WIDTH = 78


# ---------------------------------------------------------------- setup helpers
def load_hid():
    """Returns the cython-hidapi module, or None with a reason."""
    try:
        import hid  # provided by the 'hidapi' pip package
    except ImportError:
        return None, "the 'hidapi' package is not installed (run.bat installs it)"
    if not (hasattr(hid, "device") and hasattr(hid, "enumerate")):
        return None, "a different 'hid' package is installed; run: pip uninstall hid  then  pip install hidapi"
    return hid, None


def setup_logging(debug: bool) -> Optional[str]:
    log_path = default_settings_path().with_name("batterybar.log")
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(log_path, maxBytes=512_000, backupCount=1, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.WARNING)
    return str(log_path)


class Style:
    def __init__(self, enabled: bool):
        self.on = enabled

    def _c(self, code, s):
        return f"\x1b[{code}m{s}\x1b[0m" if self.on else s

    def dim(self, s): return self._c("2", s)
    def bold(self, s): return self._c("1", s)
    def green(self, s): return self._c("32", s)
    def amber(self, s): return self._c("33", s)
    def red(self, s): return self._c("31", s)
    def cyan(self, s): return self._c("36", s)


def enable_ansi() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if sys.platform != "win32":
        return sys.stdout.isatty()
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if not k32.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(k32.SetConsoleMode(h, mode.value | 0x0004))  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        return False


# ---------------------------------------------------------------- rendering
def ago(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 10:
        return "just now"
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60} min ago"
    return f"{s // 3600} h ago"


def bar(pct: int, width: int = 20) -> str:
    filled = int(round(pct * width / 100))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def level_tag(pct: int, s: Settings) -> str:
    if pct <= s.critical_threshold:
        return "CRITICAL"
    if pct <= s.low_threshold:
        return "LOW"
    return ""


def unique_names(mice: list[MouseStatus]) -> dict[str, str]:
    counts: dict[str, int] = {}
    names = {}
    # Number only CONNECTED mice that share a name (two real SEs -> "#2").
    # A disconnected card keeps the plain name; its "(disconnected)" label
    # already tells it apart from the live one.
    for m in mice:
        n = m.info.display_name
        if not m.connected:
            names[m.info.device_id] = n
            continue
        counts[n] = counts.get(n, 0) + 1
        names[m.info.device_id] = n if counts[n] == 1 else f"{n} #{counts[n]}"
    return names


def render_mouse(m: MouseStatus, name: str, s: Settings, st: Style, now: float) -> list[str]:
    r, info = m.reading, m.info
    mode = info.connection_mode.value if m.connected else f"{info.connection_mode.value} (disconnected)"
    head = f" {st.bold(name)}"
    pad = WIDTH - 1 - len(name) - len(mode)
    lines = [head + " " * max(2, pad) + (st.cyan(mode) if m.connected else st.dim(mode))]

    if r.has_level:
        pct = r.percent
        tag = level_tag(pct, s)
        colour = st.red if tag == "CRITICAL" else st.amber if tag == "LOW" else st.green
        parts = [colour(bar(pct)), colour(f"{pct:>3}%")]
        if tag:
            parts.append(colour(tag))
        if r.charge_state not in (ChargeState.NOT_APPLICABLE,):
            parts.append(r.charge_state.value if r.charge_state != ChargeState.UNKNOWN else "Charging: unknown")
        if r.status == ReadingStatus.STALE:
            parts.append(st.amber(f"LAST KNOWN, {ago(now - r.timestamp)}"))
        else:
            parts.append(st.dim(f"updated {ago(now - r.timestamp)}"))
        lines.append("   " + "  ".join(parts))
    elif r.coarse_level and r.status in (ReadingStatus.CURRENT, ReadingStatus.STALE):
        lvl = r.coarse_level
        colour = st.red if lvl == "Empty" else st.amber if lvl == "Low" else st.green
        parts = [colour(f"Battery: {lvl}")]
        if r.status == ReadingStatus.STALE:
            parts.append(st.amber(f"LAST KNOWN, {ago(now - r.timestamp)}"))
        else:
            parts.append(st.dim(f"updated {ago(now - r.timestamp)}"))
        lines.append("   " + "  ".join(parts))
    elif r.status == ReadingStatus.NOT_APPLICABLE:
        lines.append("   USB powered - no battery")
    elif r.status == ReadingStatus.DISCONNECTED:
        lines.append("   " + st.dim(f"Disconnected (last seen {ago(now - m.last_seen)})"))
    elif r.status == ReadingStatus.UNSUPPORTED:
        lines.append("   Battery: not supported yet")
    elif r.status == ReadingStatus.UNAVAILABLE:
        lines.append("   Battery: unavailable right now")
    else:
        lines.append("   " + st.amber("Battery: couldn't read"))

    from batterybar.core.estimates import describe
    est_line = describe(m.estimate) if m.connected else None
    if est_line:
        ready = getattr(m.estimate, "status", "") == "ready"
        lines.append("   " + (est_line if ready else st.dim(est_line)))
    if r.message and r.status != ReadingStatus.NOT_APPLICABLE:
        lines.append("   " + st.dim(r.message))
    if m.note and m.connected:
        lines.append("   " + st.dim(m.note))
    # Short on purpose so it fits one console line; full detail lives in `diag`.
    detail = [info.compatibility.value] if info.compatibility != Compatibility.UNKNOWN else ["Not in compatibility list"]
    short_battery = {
        BatteryType.INTERNAL_RECHARGEABLE: "rechargeable",
        BatteryType.REPLACEABLE_CELL: "replaceable cell" + (", level is an estimate" if r.has_level else ""),
        BatteryType.NONE: "no battery",
    }.get(info.battery_type)
    if short_battery:
        detail.append(short_battery)
    if r.source:
        detail.append(r.source)
    text = " | ".join(detail)
    if len(text) > WIDTH - 4:           # keep it on one line in a standard console
        text = text[: WIDTH - 7] + "..."
    lines.append("   " + st.dim(text))
    return lines


def render(snapshot: Snapshot, s: Settings, st: Style, *, mock: bool, interval: int,
           next_in: Optional[int], alerts: list[tuple[float, Alert]], hidden_uncertain: int,
           problems: list[str]) -> str:
    now = snapshot.timestamp
    out = []
    title = f" BatteryBar {__version__}  -  console preview"
    out.append(st.bold(title))
    if mock:
        out.append(st.amber(" SIMULATED DATA (--mock): none of these mice are real hardware."))
    keys = "R refresh | Q quit" if sys.platform == "win32" else "Ctrl+C quit"
    timing = f"refresh every {interval}s" + (f" | next in {next_in}s" if next_in is not None else "")
    out.append(st.dim(f" {timing} | {keys}"))
    out.append(" " + "=" * (WIDTH - 1))

    shown = [m for m in snapshot.mice if s.show_unidentified_mice or m.info.compatibility != Compatibility.UNKNOWN]
    battery = [m for m in shown if m.connected and m.info.battery_type != BatteryType.NONE]
    attention = [m for m in battery if m.reading.status == ReadingStatus.CURRENT
                 and m.reading.percent is not None and m.reading.percent <= s.low_threshold]
    low = snapshot.lowest()
    names = unique_names(shown)

    if not shown:
        out += [
            "",
            " No mice detected.",
            "",
            "  * Plug in a wired mouse, insert a wireless receiver, or wake your mouse",
            "    by moving it, then press R.",
            "  * Some mice don't share their battery level with Windows at all.",
            "  * Run  python -m batterybar diag  to see what BatteryBar can see,",
            "    and check docs/COMPATIBILITY.md for supported models.",
        ]
    else:
        reporting = [m for m in battery if m.reading.has_level or m.reading.coarse_level]
        connected = [m for m in shown if m.connected]
        n_mice = sum(1 for m in connected if m.info.kind == "mouse")
        n_ctrl = len(connected) - n_mice
        counts = f"{n_mice} {'mouse' if n_mice == 1 else 'mice'}"
        if n_ctrl:
            counts += f" | {n_ctrl} controller{'s' if n_ctrl != 1 else ''}"
        summary = f" {counts} | {len(reporting)} reporting battery | {len(attention)} need attention"
        if low is not None:
            stale = " (last known)" if low.reading.status == ReadingStatus.STALE else ""
            summary += f" | lowest: {names.get(low.info.device_id, low.info.display_name)} {low.reading.percent}%{stale}"
        elif battery:
            summary += " | no battery readings yet"
        elif shown:
            summary += " | no battery-powered mice being monitored"
        out.append(summary)
        out.append("")
        for m in shown:
            out += render_mouse(m, names[m.info.device_id], s, st, now)
            out.append("")

    if hidden_uncertain:
        out.append(st.dim(f" {hidden_uncertain} other device(s) have a mouse interface but may be keyboards or"))
        out.append(st.dim("   combo receivers. Run with --all to list them, or `diag` for details."))
    for p in problems:
        out.append(st.amber(" ! " + p))
    if alerts:
        out.append(" " + "-" * (WIDTH - 1))
        out.append(st.bold(" Recent alerts"))
        for ts, a in alerts[-5:]:
            colour = st.red if a.level == "critical" else st.amber
            out.append(colour(f"  {time.strftime('%H:%M', time.localtime(ts))}  {a.title} - {a.body}"))
    return "\n".join(out)


# ---------------------------------------------------------------- building the app
def build_monitor(args, settings: Settings, hid_mod):
    from batterybar.providers.bluetooth import WindowsBluetoothBatteryProvider
    from batterybar.providers.razer import RazerProvider, RazerTransport
    from batterybar.providers.windows_hid import WindowsHidDiscovery

    from batterybar.core.estimates import MOCK_CONFIG, RuntimeEstimator
    tracker = NotificationTracker(settings.low_threshold, settings.critical_threshold, settings.notification_cooldown_min)
    estimator = None
    if settings.estimates_enabled and not args.no_estimates:
        if args.mock:   # simulated mice drain in seconds; never mix them into the real history file
            estimator = RuntimeEstimator(None, MOCK_CONFIG)
        else:
            estimator = RuntimeEstimator(default_settings_path().with_name("history.json"))
    if getattr(args, "demo", False):
        from batterybar.core.estimates import RuntimeEstimator
        from batterybar.providers.mock import DemoWorld
        world = DemoWorld()
        return Monitor([world], [world], args.interval, tracker, estimator=RuntimeEstimator(None)), None
    if args.mock:
        from batterybar.providers.mock import MockWorld
        world = MockWorld()
        return Monitor([world], [world], args.interval, tracker, estimator=estimator), None
    discovery = WindowsHidDiscovery(hid_mod, include_uncertain=args.all,
                                    merge_modes=settings.merge_connection_modes,
                                    controllers=settings.experimental_controllers)
    razer = RazerProvider(RazerTransport(hid_mod) if hid_mod else None, lambda: bool(settings.razer_queries_approved))
    providers = [razer, WindowsBluetoothBatteryProvider()]
    sources = [discovery]
    if settings.experimental_controllers:
        from batterybar.providers.dualshock4 import DualShock4Provider
        from batterybar.providers.windows_hid import MICROSOFT_VID
        from batterybar.providers.xinput import XInputControllers
        providers.insert(1, DualShock4Provider(hid_mod))      # before the Windows Bluetooth provider
        # Only Microsoft controllers can also appear in XInput, so only they count here.
        pads = XInputControllers(bluetooth_controllers=lambda: sum(
            1 for p in discovery.last_controllers
            if p.info.vendor_id == MICROSOFT_VID
            and any(getattr(i, "transport", None) == HostTransport.BLUETOOTH for i in p.interfaces)))
        sources.append(pads)
        providers.append(pads)
    return Monitor(sources, providers, args.interval, tracker, estimator=estimator), discovery


def maybe_ask_razer_approval(discovery, settings: Settings, args) -> None:
    """Brief 7.5 / Phase 0: never send Razer packets without the owner's OK."""
    from batterybar.providers.razer import CATALOG, RAZER_VID
    if args.approve_razer:
        settings.razer_queries_approved = True
        save_settings(settings)
        return
    if args.revoke_razer:
        settings.razer_queries_approved = False
        save_settings(settings)
        return
    if settings.razer_queries_approved is not None or discovery is None:
        return
    try:
        found = [m for m in discovery.discover() if m.info.vendor_id == RAZER_VID and m.info.product_id in CATALOG]
    except Exception:
        return
    if not found or not sys.stdin.isatty():
        return
    print()
    print(" BatteryBar found:")
    for m in found:
        print(f"   - {m.info.display_name} ({m.info.connection_mode.value}, USB ID 1532:{m.info.product_id:04X})")
    print()
    print(" To read the battery, BatteryBar asks the mouse two read-only questions using")
    print(" Razer's documented protocol (the 'get battery level' and 'get charging state'")
    print(" requests that OpenRazer uses). It never changes DPI, lighting, buttons,")
    print(" polling rate, profiles or firmware, and only talks to the exact models above.")
    if any(CATALOG[m.info.product_id].model_family == "Viper V3 Pro SE" for m in found):
        print()
        print(" Note: OpenRazer doesn't cover the Viper V3 Pro SE, so its settings are")
        print(" borrowed from the standard Viper V3 Pro and not yet confirmed. If they're")
        print(" wrong, the mouse simply answers 'not supported'; nothing is changed.")
    print()
    answer = input(" Allow these read-only battery queries? [y/N] ").strip().lower()
    settings.razer_queries_approved = answer in ("y", "yes")
    save_settings(settings)
    print(" Saved. Change it later with --approve-razer or --revoke-razer.\n")
    time.sleep(1)


def problems_for(args, hid_err, settings: Settings) -> list[str]:
    out = []
    if args.mock:
        return out
    if hid_err:
        out.append(f"Can't scan USB/Bluetooth mice: {hid_err}.")
    if sys.platform != "win32":
        out.append("Not running on Windows: real hardware scanning is Windows-only. Try --mock.")
    if settings.razer_queries_approved is False:
        out.append("Razer battery queries are off. Run with --approve-razer to turn them on.")
    return out


# ---------------------------------------------------------------- commands
def cmd_diag(args, settings: Settings, hid_mod, hid_err) -> int:
    from batterybar.providers.windows_hid import short_hash
    monitor, discovery = build_monitor(args, settings, hid_mod)
    print(f"BatteryBar {__version__} diagnostics")
    print(f"Python {platform.python_version()} | {platform.platform()}")
    hid_ver = getattr(hid_mod, "__version__", "unknown") if hid_mod else f"not available ({hid_err})"
    print(f"hidapi: {hid_ver}")
    print(f"Razer queries approved: {settings.razer_queries_approved}")
    seen_parts = []
    for p in monitor.sources + monitor.providers:
        if any(p is q for q in seen_parts):      # a part can be both source and provider
            continue
        seen_parts.append(p)
        ok, why = p.availability()
        print(f"  {p.name}: {'available' if ok else 'unavailable'} ({why})")
    snap = monitor.refresh()
    if discovery is not None:
        print("\nHID collections on USB/Bluetooth (serials and addresses removed):")
        print("  VID:PID    usage    if  transport  device-group  product")
        for h in sorted(discovery.last_interfaces, key=lambda x: (x.vendor_id, x.product_id, x.interface_number)):
            grp = short_hash(h.container)[:6] if h.container else "none"
            print(f"  {h.vendor_id:04X}:{h.product_id:04X}  {h.usage_page:02X}/{h.usage:02X}  {h.interface_number:>3}  "
                  f"{h.transport.value:<9}  {grp:<12}  {h.product[:30]}")
    print("\nMice:")
    for m in snap.mice:
        r = m.reading
        print(f"  - {m.info.display_name} | {m.info.connection_mode.value} | {m.info.compatibility.value}"
              f" | reading={r.status.value} pct={r.percent} raw={r.raw_value} charge={r.charge_state.value}"
              f" | source={r.source} | {r.resolution or ''} | {r.message or ''}")
    if not snap.mice:
        print("  (none)")
    for prov in monitor.providers:
        probes = getattr(prov, "probe_log", None)
        if probes:
            print(f"\n{prov.name} replies (newest last):")
            for line in probes:
                print("  " + line)
    if discovery is not None and discovery.last_uncertain and not args.all:
        print("\nUncertain (mouse interface + keyboard interface, not in catalog):")
        for m in discovery.last_uncertain:
            print(f"  - {m.info.display_name} ({m.info.vendor_id:04X}:{m.info.product_id:04X})")
    for e in snap.source_errors:
        print(f"\nDiscovery error: {e}")
    monitor.close()
    return 0


# Full-window screen handling. The live view uses the console's "alternate
# screen" (like full-screen console tools): it updates in place instead of
# piling copies into the scrollback, and the normal window returns on exit.
ALT_SCREEN_ON = "\x1b[?1049h\x1b[?25l\x1b[2J"    # switch screen, hide cursor, clear
ALT_SCREEN_OFF = "\x1b[?25h\x1b[?1049l"           # show cursor, switch back


def frame_in_place(screen: str) -> str:
    """Overwrite the previous frame from the top-left, line by line, then
    erase anything left below it. Nothing is pushed into the scrollback."""
    body = "\n".join(line + "\x1b[K" for line in screen.split("\n"))
    return "\x1b[H" + body + "\x1b[J"


def run_live(args, settings: Settings, hid_mod, hid_err, once: bool) -> int:
    vt = enable_ansi()                     # can the console handle screen-control codes?
    st = Style(vt and not args.no_color)
    in_place = vt and not once
    monitor, discovery = build_monitor(args, settings, hid_mod)
    if not args.mock:
        maybe_ask_razer_approval(discovery, settings, args)
    alerts: list[tuple[float, Alert]] = []
    kb = None
    if sys.platform == "win32":
        import msvcrt
        kb = msvcrt
    try:
        if in_place:
            sys.stdout.write(ALT_SCREEN_ON)
            sys.stdout.flush()
        while True:
            snap = monitor.refresh()
            for a in snap.alerts:
                alerts.append((snap.timestamp, a))
                log.warning("alert: %s", a.title)
            hidden = len(discovery.last_uncertain) if (discovery is not None and not args.all) else 0
            problems = problems_for(args, hid_err, settings) + [f"{e}" for e in snap.source_errors]
            if once:
                print(render(snap, settings, st, mock=args.mock, interval=args.interval, next_in=None,
                             alerts=alerts, hidden_uncertain=hidden, problems=problems))
                return 0
            deadline = time.monotonic() + args.interval
            bell = "\a" if snap.alerts else ""
            last_drawn = None
            while True:
                remaining = int(round(deadline - time.monotonic()))
                # In-place mode: redraw each second for the countdown.
                # Fallback mode (old consoles): draw once per refresh only.
                if remaining != last_drawn and (in_place or last_drawn is None):
                    screen = render(snap, settings, st, mock=args.mock, interval=args.interval,
                                    next_in=max(0, remaining), alerts=alerts, hidden_uncertain=hidden,
                                    problems=problems)
                    if in_place:
                        sys.stdout.write(frame_in_place(screen) + bell)
                    else:
                        if sys.platform == "win32":
                            os.system("cls")
                        sys.stdout.write(screen + "\n" + bell)
                    sys.stdout.flush()
                    bell = ""
                    last_drawn = remaining
                if remaining <= 0:
                    break
                if kb is not None and kb.kbhit():
                    ch = kb.getwch().lower()
                    if ch == "q":
                        return 0
                    if ch == "r":
                        break
                time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    finally:
        monitor.close()
        if in_place:
            sys.stdout.write(ALT_SCREEN_OFF)
            sys.stdout.flush()
        if not once:
            print("BatteryBar stopped.")


def main(argv: Optional[list[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    p = argparse.ArgumentParser(prog="batterybar", description="BatteryBar console preview: mouse battery monitor.")
    p.add_argument("command", nargs="?", default="watch", choices=["watch", "once", "diag"],
                   help="watch (default): live view | once: print and exit | diag: diagnostics")
    p.add_argument("--mock", action="store_true", help="use simulated mice instead of real hardware")
    p.add_argument("--interval", type=int, help=f"refresh seconds: {', '.join(map(str, ALLOWED_INTERVALS))} (mock also allows 5)")
    p.add_argument("--all", action="store_true", help="also list devices that may be keyboards/combo receivers")
    p.add_argument("--approve-razer", action="store_true", help="allow read-only Razer battery queries")
    p.add_argument("--revoke-razer", action="store_true", help="stop sending Razer battery queries")
    p.add_argument("--no-color", action="store_true")
    p.add_argument("--no-estimates", action="store_true", help="hide time-left estimates")
    p.add_argument("--debug", action="store_true", help="verbose log file")
    args = p.parse_args(argv)

    log_path = setup_logging(args.debug)
    settings, warn = load_settings()
    if warn:
        print(" ! " + warn)
    allowed = ALLOWED_INTERVALS + ((5,) if args.mock else ())
    if args.interval is None:
        args.interval = 5 if args.mock else settings.refresh_interval
    elif args.interval not in allowed:
        p.error(f"--interval must be one of {', '.join(map(str, allowed))}")

    hid_mod, hid_err = (None, None) if args.mock else load_hid()
    log.info("start v%s mock=%s log=%s", __version__, args.mock, log_path)

    if args.command == "diag":
        if args.approve_razer or args.revoke_razer:
            settings.razer_queries_approved = bool(args.approve_razer)
            save_settings(settings)
        return cmd_diag(args, settings, hid_mod, hid_err)
    return run_live(args, settings, hid_mod, hid_err, once=(args.command == "once"))
