"""The two small contracts every hardware module follows.

* A DiscoverySource answers "which mice are connected right now?"
* A BatteryProvider answers "what is this particular mouse's battery?"

They are separate on purpose: a wired-only mouse needs discovery but no
battery provider, and a hybrid mouse may need different providers in
different connection modes.

Providers return structured BatteryReading objects, never display strings
or raw packets. They must not raise for ordinary problems (mouse asleep,
unsupported reply); they return a reading with the right status instead.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from batterybar.core.models import BatteryReading, DiscoveredMouse


class DiscoverySource(ABC):
    name: str = "discovery"

    def availability(self) -> tuple[bool, str]:
        """(usable, explanation). Used by diagnostics."""
        return True, "ok"

    @abstractmethod
    def discover(self) -> list[DiscoveredMouse]:
        ...

    def close(self) -> None:
        pass


class BatteryProvider(ABC):
    name: str = "provider"

    def availability(self) -> tuple[bool, str]:
        return True, "ok"

    @abstractmethod
    def handles(self, mouse: DiscoveredMouse) -> bool:
        """True only if this provider has a verified/approved way to read this mouse."""

    @abstractmethod
    def read(self, mouse: DiscoveredMouse) -> BatteryReading:
        ...

    def close(self) -> None:
        """Release any open device handles."""
