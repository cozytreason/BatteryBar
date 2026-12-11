"""Core data model for BatteryBar.

Everything the rest of the app knows about a mouse lives in these classes.
Rules that the model enforces (see the project brief, sections 12-13):

* Unknown stays unknown. We never use 0, False or "" to mean "we don't know".
* A battery percentage only exists on a reading whose status is CURRENT
  (or STALE, which is an older CURRENT reading).
* A wired-only mouse has battery_type NONE and gets a NOT_APPLICABLE reading,
  never a percentage.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Optional


class ConnectionMode(Enum):
    """How the MOUSE talks to the PC."""
    WIRED_USB = "Wired USB"
    WIRELESS_24GHZ = "2.4 GHz wireless"
    BLUETOOTH = "Bluetooth"
    UNKNOWN = "Unknown"


class HostTransport(Enum):
    """How the device Windows sees is attached. A 2.4 GHz receiver is USB,
    so this is NOT the same thing as ConnectionMode."""
    USB = "USB"
    BLUETOOTH = "Bluetooth"
    UNKNOWN = "Unknown"


class BatteryType(Enum):
    INTERNAL_RECHARGEABLE = "Internal rechargeable"
    REPLACEABLE_CELL = "Replaceable cell"
    NONE = "No battery"
    UNKNOWN = "Unknown"


class ChargeState(Enum):
    CHARGING = "Charging"
    NOT_CHARGING = "Not charging"
    FULL = "Full"
    NOT_APPLICABLE = "Not applicable"
    UNKNOWN = "Unknown"


class ReceiverState(Enum):
    PRESENT = "Present"
    ABSENT = "Absent"
    NOT_APPLICABLE = "Not applicable"
    UNKNOWN = "Unknown"


class ReadingStatus(Enum):
    CURRENT = "current"                 # fresh, genuine reading
    STALE = "stale"                     # last good reading, older than the freshness window
    UNAVAILABLE = "unavailable"         # supported, but no answer right now (asleep, off...)
    UNSUPPORTED = "unsupported"         # we have no safe way to read this mouse
    NOT_APPLICABLE = "not_applicable"   # verified wired-only mouse
    DISCONNECTED = "disconnected"       # mouse was seen earlier, now gone
    PERMISSION_DENIED = "permission_denied"
    ERROR = "error"                     # communication failure / unexpected response


class Compatibility(Enum):
    VERIFIED = "Verified"
    EXPERIMENTAL = "Experimental"
    REPORTED_WORKING = "Reported working"
    UNSUPPORTED = "Unsupported"
    UNKNOWN = "Unknown"


@dataclass(frozen=True)
class MouseInfo:
    """Identity and static facts about one physical mouse (or receiver slot)."""
    device_id: str                      # stable internal ID; never just the product name
    display_name: str
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    vendor_id: Optional[int] = None
    product_id: Optional[int] = None
    connection_mode: ConnectionMode = ConnectionMode.UNKNOWN
    host_transport: HostTransport = HostTransport.UNKNOWN
    battery_type: BatteryType = BatteryType.UNKNOWN
    receiver_state: ReceiverState = ReceiverState.UNKNOWN
    compatibility: Compatibility = Compatibility.UNKNOWN
    simulated: bool = False             # True only for mock devices
    # Manufacturer's rated battery life for this connection mode (hours of
    # continuous use), used only as a first guess before BatteryBar has
    # learned the real drain. None = no published figure we trust.
    rated_battery_hours: Optional[float] = None
    kind: str = "mouse"                 # "mouse" or (experimental) "controller"


@dataclass(frozen=True)
class BatteryReading:
    status: ReadingStatus
    percent: Optional[int] = None       # 0-100, only for CURRENT / STALE
    charge_state: ChargeState = ChargeState.UNKNOWN
    source: Optional[str] = None        # which provider produced this
    resolution: Optional[str] = None    # e.g. "derived from device 0-255 scale"
    message: Optional[str] = None       # plain-English explanation for the user
    raw_value: Optional[int] = None     # raw device value, for diagnostics only
    interface_key: Optional[str] = None # which connection produced it (hybrid-mode guard)
    level_precise: Optional[float] = None  # finer level for trend maths only, never displayed
    coarse_level: Optional[str] = None     # e.g. "Low"/"Medium"/"Full" when no percentage exists
    timestamp: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.percent is not None:
            if not isinstance(self.percent, int) or isinstance(self.percent, bool):
                raise ValueError(f"percent must be an int, got {self.percent!r}")
            if not 0 <= self.percent <= 100:
                raise ValueError(f"percent out of range: {self.percent}")
            if self.status not in (ReadingStatus.CURRENT, ReadingStatus.STALE):
                raise ValueError(f"a {self.status.value} reading cannot carry a percentage")
        if self.level_precise is not None and not 0.0 <= self.level_precise <= 100.0:
            raise ValueError(f"level_precise out of range: {self.level_precise}")

    @property
    def has_level(self) -> bool:
        return self.percent is not None and self.status in (ReadingStatus.CURRENT, ReadingStatus.STALE)

    def as_stale(self) -> "BatteryReading":
        return replace(self, status=ReadingStatus.STALE)


@dataclass
class DiscoveredMouse:
    """What a discovery source hands to the monitor each refresh."""
    info: MouseInfo
    interface_key: str                  # changes when the connection path changes
    interfaces: list = field(default_factory=list)   # provider-specific handles (HID paths etc.)
    note: Optional[str] = None          # extra context for the user
    # Other connection paths of the SAME physical mouse (e.g. its 2.4 GHz
    # receiver while it's on Bluetooth). The monitor uses whichever answers.
    alternates: list = field(default_factory=list)

    @property
    def device_id(self) -> str:
        return self.info.device_id


@dataclass(frozen=True)
class MouseStatus:
    """One row on screen: who the mouse is + the reading we decided to show."""
    info: MouseInfo
    reading: BatteryReading
    connected: bool
    last_seen: float
    note: Optional[str] = None
    estimate: Optional[object] = None   # core.estimates.Estimate, or None


def raw_to_percent(raw: int, scale_max: int) -> int:
    """Convert a device value on a documented 0..scale_max scale to a percentage.

    Rounds DOWN, so we never show more charge than the mouse reported. This also
    matches Razer Synapse (owner comparison 2026-12-11: Naga showed 36% in
    Synapse, 37% with round-to-nearest)."""
    if scale_max <= 0:
        raise ValueError("scale_max must be positive")
    if not 0 <= raw <= scale_max:
        raise ValueError(f"raw value {raw} outside 0..{scale_max}")
    return (raw * 100) // scale_max
