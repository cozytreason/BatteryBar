"""Razer battery provider (read-only).

Protocol facts come from OpenRazer (driver/razercommon.h, razerchromacommon.c,
razermouse_driver.c/.h, GPL-2.0). No OpenRazer code is copied here; this is
an independent implementation of the documented packet layout.

Packet: 90-byte HID feature report
  [0] status  [1] transaction id  [2:4] remaining packets (BE)  [4] protocol type
  [5] data size  [6] command class  [7] command id  [8:88] arguments
  [88] crc = XOR of bytes 2..87   [89] reserved

Only two commands are ever sent, both pure reads:
  0x07 0x80  get battery level  -> arguments[1] = 0..255
  0x07 0x84  get charging state -> arguments[1] = 1 charging / 0 not

Safety rules enforced here:
* Only exact allowlisted VID/PID pairs are ever queried (CATALOG below).
* Only the two read commands above can be built (see _ALLOWED_COMMANDS).
* Nothing is sent unless the user has approved Razer queries.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable, Optional

from batterybar.core.models import (
    BatteryReading, BatteryType, ChargeState, Compatibility, ConnectionMode,
    DiscoveredMouse, ReadingStatus, raw_to_percent,
)
from batterybar.providers.base import BatteryProvider

log = logging.getLogger(__name__)

RAZER_VID = 0x1532
REPORT_LEN = 90

STATUS_NEW, STATUS_BUSY, STATUS_OK, STATUS_FAILURE, STATUS_TIMEOUT, STATUS_NOT_SUPPORTED = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05

CMD_BATTERY = (0x07, 0x80, 0x02)
CMD_CHARGING = (0x07, 0x84, 0x02)
_ALLOWED_COMMANDS = {CMD_BATTERY, CMD_CHARGING}


@dataclass(frozen=True)
class RazerModel:
    pid: int
    name: str
    connection: ConnectionMode
    battery: BatteryType
    transaction_id: int
    supports_charging_query: bool
    compatibility: Compatibility = Compatibility.EXPERIMENTAL
    model_family: str = ""
    rated_hours: Optional[float] = None   # Razer's published battery life for this mode


# Only the owner's own mice are queried. Similar-looking products are
# deliberately NOT listed: the standard Viper V3 Pro (0x00C0/0x00C1),
# Viper V3 HyperSpeed (0x00B8) and Naga V2 Pro (0x00A7/0x00A8).
#
# Viper V3 Pro SE: OpenRazer does not support it. IDs 0x00DE/0x00DF come from
# Windows hardware-ID listings; the owner's own hardware confirmed (2026-12-11)
# 0x00DF = HyperSpeed dongle (battery read OK), 0x00DE = USB cable.
# Transaction ID 0x1F (from the standard Viper V3 Pro) worked over the dongle.
#
# VERIFIED = owner compared with Razer Synapse on her own hardware (2026-12-11):
#   0x00DE SE cable: 76% + Charging, same as Synapse; survived a live
#          2.4 GHz -> cable switch with the dongle unplugged.
#   0x00B4 Naga receiver: 36%, same as Synapse (after switching to round-down).
#   0x00DF SE dongle: matches Synapse (owner check 2026-12-11, within rounding).
#
# Naga V2 HyperSpeed: receiver ID from OpenRazer's razermouse_driver.h.
#
# Rated battery life (Razer specs, used only as a first guess for time left):
#   Viper V3 Pro SE: up to 95 h at 1000 Hz (bundled HyperSpeed dongle).
#   Naga V2 HyperSpeed: ~250 h on HyperSpeed wireless, ~400 h on Bluetooth,
#   with an alkaline AA cell (Razer support "At a Glance" page).
CATALOG: dict[int, RazerModel] = {
    0x00DE: RazerModel(0x00DE, "Razer Viper V3 Pro SE", ConnectionMode.WIRED_USB,
                       BatteryType.INTERNAL_RECHARGEABLE, 0x1F, True, Compatibility.VERIFIED,
                       model_family="Viper V3 Pro SE"),
    0x00DF: RazerModel(0x00DF, "Razer Viper V3 Pro SE", ConnectionMode.WIRELESS_24GHZ,
                       BatteryType.INTERNAL_RECHARGEABLE, 0x1F, True, Compatibility.VERIFIED,
                       model_family="Viper V3 Pro SE", rated_hours=95),
    0x00B4: RazerModel(0x00B4, "Razer Naga V2 HyperSpeed", ConnectionMode.WIRELESS_24GHZ,
                       BatteryType.REPLACEABLE_CELL, 0x1F, False, Compatibility.VERIFIED,
                       model_family="Naga V2 HyperSpeed", rated_hours=250),
    # Basilisk X HyperSpeed (AA cell, HyperSpeed receiver + Bluetooth). From
    # OpenRazer: receiver ID 0x0083; battery is read with transaction ID 0xFF
    # (not 0x1F); listed as not supporting the charging query. Razer rates it
    # up to 285 h on HyperSpeed and 450 h on Bluetooth. Not yet tested here.
    # NOT the newer Basilisk V3 X HyperSpeed (a different product).
    0x0083: RazerModel(0x0083, "Razer Basilisk X HyperSpeed", ConnectionMode.WIRELESS_24GHZ,
                       BatteryType.REPLACEABLE_CELL, 0xFF, False, Compatibility.EXPERIMENTAL,
                       model_family="Basilisk X HyperSpeed", rated_hours=285),
}


# ---------------------------------------------------------------- packets
def crc(report: bytes) -> int:
    value = 0
    for b in report[2:88]:
        value ^= b
    return value


def build_request(transaction_id: int, cmd_class: int, cmd_id: int, data_size: int) -> bytes:
    if (cmd_class, cmd_id, data_size) not in _ALLOWED_COMMANDS:
        raise ValueError("BatteryBar only sends the documented read-only battery/charging queries")
    buf = bytearray(REPORT_LEN)
    buf[1] = transaction_id & 0xFF
    buf[5] = data_size
    buf[6] = cmd_class
    buf[7] = cmd_id
    buf[88] = crc(buf)
    return bytes(buf)


@dataclass(frozen=True)
class RazerResponse:
    status: int
    cmd_class: int
    cmd_id: int
    arguments: bytes
    crc_ok: bool
    transaction_id: int = 0

    def matches(self, request: bytes) -> bool:
        """True if this is the answer to `request` (same command class and id)."""
        return (self.cmd_class, self.cmd_id) == (request[6], request[7])

    def describe(self) -> str:
        return (f"status 0x{self.status:02X}, command 0x{self.cmd_class:02X}/0x{self.cmd_id:02X}, "
                f"transaction 0x{self.transaction_id:02X}, args {self.arguments[:4].hex(' ')}")


def parse_response(data: bytes) -> Optional[RazerResponse]:
    """Accepts 90 bytes, or 91 with a leading report-ID byte (what Windows returns)."""
    data = bytes(data)
    if len(data) == REPORT_LEN + 1:
        data = data[1:]
    if len(data) != REPORT_LEN:
        return None
    return RazerResponse(data[0], data[6], data[7], data[8:88], data[88] == crc(data), data[1])


# ---------------------------------------------------------------- transport
class RazerTransport:
    """Thin wrapper over cython-hidapi so tests can swap it out."""

    def __init__(self, hid_module=None, wait_s: float = 0.06, max_polls: int = 8):
        self._hid = hid_module
        self.wait_s = wait_s
        self.max_polls = max_polls

    def query(self, path: bytes, request: bytes) -> Optional[RazerResponse]:
        dev = self._hid.device()
        dev.open_path(path)
        try:
            dev.send_feature_report(bytes([0x00]) + request)   # report ID 0 + 90 bytes
            resp = None
            for _ in range(self.max_polls):
                time.sleep(self.wait_s)
                got = parse_response(bytes(dev.get_feature_report(0x00, REPORT_LEN + 1)))
                if got is None:
                    return resp
                resp = got
                if resp.status in (STATUS_BUSY, STATUS_NEW):
                    continue
                if resp.status == STATUS_OK and not resp.matches(request):
                    continue      # an answer to some other question (stale, or another app's): keep waiting
                return resp
            return resp
        finally:
            dev.close()


# ---------------------------------------------------------------- provider
class RazerProvider(BatteryProvider):
    name = "Razer protocol"

    def __init__(self, transport: Optional[RazerTransport], approved: Callable[[], bool]):
        self.transport = transport
        self._approved = approved
        self._good_path: dict[str, bytes] = {}   # interface_key -> path that answered
        self.probe_log: list[str] = []           # what each interface replied, for `diag`

    def availability(self) -> tuple[bool, str]:
        if self.transport is None:
            return False, "hidapi is not installed"
        if not self._approved():
            return False, "Razer battery queries not approved by the user"
        return True, "ok"

    def handles(self, mouse: DiscoveredMouse) -> bool:
        i = mouse.info
        return i.vendor_id == RAZER_VID and i.product_id in CATALOG and bool(mouse.interfaces)

    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        model = CATALOG[mouse.info.product_id]
        key = mouse.interface_key
        if self.transport is None:
            return BatteryReading(ReadingStatus.UNSUPPORTED, source=self.name, interface_key=key,
                                  message="Install hidapi to read Razer batteries (run.bat does this).")
        if not self._approved():
            return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key,
                                  message="Razer battery queries are switched off (run with --approve-razer).")

        resp, path_err = self._query_any_path(mouse, model, CMD_BATTERY)
        if resp is None:
            if path_err == "permission":
                return BatteryReading(ReadingStatus.PERMISSION_DENIED, source=self.name, interface_key=key,
                                      message="Windows refused access to the mouse's control interface.")
            return BatteryReading(ReadingStatus.ERROR, source=self.name, interface_key=key,
                                  message="No valid reply from the mouse's control interface.")

        # Treat "not known to be a cable" like a receiver: the mouse may be asleep.
        receiver = model.connection != ConnectionMode.WIRED_USB
        if resp.status == STATUS_TIMEOUT:
            msg = ("Receiver connected, but the mouse isn't responding (asleep or switched off)."
                   if receiver else "Mouse didn't answer in time.")
            return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, interface_key=key, message=msg)
        if resp.status == STATUS_NOT_SUPPORTED:
            return BatteryReading(ReadingStatus.UNSUPPORTED, source=self.name, interface_key=key,
                                  message="Mouse said it doesn't support the battery query.")
        if resp.status != STATUS_OK or (resp.cmd_class, resp.cmd_id) != CMD_BATTERY[:2]:
            return BatteryReading(ReadingStatus.ERROR, source=self.name, interface_key=key,
                                  message=f"Unexpected reply ({resp.describe()}). Run `diag` and send the output.")

        raw = resp.arguments[1]
        if raw == 0 and receiver:
            # A receiver can answer "0" when the mouse is off. Never show that as 0 %.
            return BatteryReading(ReadingStatus.UNAVAILABLE, source=self.name, raw_value=raw, interface_key=key,
                                  message="Receiver reported no battery value; the mouse is probably asleep or off.")

        charge = ChargeState.UNKNOWN
        if model.supports_charging_query:
            cresp, _ = self._query_any_path(mouse, model, CMD_CHARGING)
            if cresp and cresp.status == STATUS_OK and (cresp.cmd_class, cresp.cmd_id) == CMD_CHARGING[:2]:
                charge = ChargeState.CHARGING if cresp.arguments[1] == 1 else ChargeState.NOT_CHARGING
        elif model.battery == BatteryType.REPLACEABLE_CELL:
            charge = ChargeState.NOT_APPLICABLE

        return BatteryReading(
            ReadingStatus.CURRENT, percent=raw_to_percent(raw, 255), charge_state=charge,
            source=self.name, raw_value=raw, interface_key=key, level_precise=raw * 100 / 255,
            resolution="from 0-255 scale" + (", AA level is an estimate" if model.battery == BatteryType.REPLACEABLE_CELL else ""),
        )

    # Try the remembered path first, then candidate interfaces of THIS device only.
    def _query_any_path(self, mouse: DiscoveredMouse, model: RazerModel, cmd) -> tuple[Optional[RazerResponse], str]:
        request = build_request(model.transaction_id, *cmd)
        paths = _candidate_paths(mouse.interfaces)
        remembered = self._good_path.get(mouse.interface_key)
        if remembered in paths:
            paths.remove(remembered)
            paths.insert(0, remembered)
        last_err = "none"
        fallback = None
        by_path = {h.path: h for h in mouse.interfaces}
        for path in paths[:4]:
            h = by_path.get(path)
            label = (f"{mouse.info.display_name} 1532:{mouse.info.product_id:04X} cmd 0x{cmd[0]:02X}/0x{cmd[1]:02X} "
                     f"via iface {getattr(h, 'interface_number', '?')} usage "
                     f"{getattr(h, 'usage_page', 0):02X}/{getattr(h, 'usage', 0):02X}")
            try:
                resp = self.transport.query(path, request)
            except (OSError, IOError) as exc:
                msg = str(exc).lower()
                last_err = "permission" if ("denied" in msg or "access" in msg) else "io"
                self._log_probe(f"{label}: error {exc}")
                continue
            self._log_probe(f"{label}: {resp.describe() if resp else 'no/short reply'}")
            if resp is None or resp.status == STATUS_NEW:
                continue
            if resp.status == STATUS_OK and not resp.matches(request):
                fallback = fallback or resp     # wrong answer here: try the next interface
                continue
            self._good_path[mouse.interface_key] = path
            return resp, "ok"
        return (fallback, "ok") if fallback else (None, last_err)

    def _log_probe(self, line: str) -> None:
        log.info("razer probe: %s", line)
        self.probe_log.append(line)
        del self.probe_log[:-40]


def _candidate_paths(interfaces: list) -> list:
    """Order HID collections so the most likely control interface comes first:
    the mouse collection (usage page 1, usage 2) on interface 0 carries the
    90-byte feature report on known Razer mice."""
    def score(h) -> tuple:
        return (
            0 if (h.usage_page, h.usage) == (0x01, 0x02) else 1,
            0 if h.interface_number == 0 else 1,
        )
    return [h.path for h in sorted(interfaces, key=score)]
