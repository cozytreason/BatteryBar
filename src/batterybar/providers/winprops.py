"""Tiny read-only helpers around Windows' Configuration Manager (cfgmgr32.dll).

Used for two things:
* the device's ContainerId, which Windows gives every interface of ONE
  physical device, so we don't show duplicate cards;
* the Bluetooth battery level Windows itself shows in Settings
  (DEVPKEY_Bluetooth_Battery).

Every function returns None on any failure and never raises, so the app
keeps working on systems where a property doesn't exist.
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from typing import Optional

IS_WINDOWS = sys.platform == "win32"

CR_SUCCESS = 0x00
CR_BUFFER_SMALL = 0x1A
DEVPROP_TYPE_BYTE = 0x03
DEVPROP_TYPE_GUID = 0x0D
DEVPROP_TYPE_STRING = 0x12

if IS_WINDOWS:
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class _DEVPROPKEY(ctypes.Structure):
        _fields_ = [("fmtid", _GUID), ("pid", wintypes.ULONG)]

    def _key(guid: str, pid: int) -> "_DEVPROPKEY":
        k = _DEVPROPKEY()
        k.fmtid = _GUID.from_buffer_copy(uuid.UUID(guid).bytes_le)
        k.pid = pid
        return k

    try:
        _cfg = ctypes.WinDLL("cfgmgr32")
        _cfg.CM_Get_Device_Interface_PropertyW.argtypes = [
            wintypes.LPCWSTR, ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
        _cfg.CM_Get_Device_Interface_PropertyW.restype = wintypes.ULONG
        _cfg.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
        _cfg.CM_Locate_DevNodeW.restype = wintypes.ULONG
        _cfg.CM_Get_DevNode_PropertyW.argtypes = [
            wintypes.DWORD, ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
        _cfg.CM_Get_DevNode_PropertyW.restype = wintypes.ULONG
        _cfg.CM_Get_Parent.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, wintypes.ULONG]
        _cfg.CM_Get_Parent.restype = wintypes.ULONG
    except (OSError, AttributeError):
        _cfg = None

    KEY_INSTANCE_ID = _key("78c34fc8-104a-4aca-9ea4-524d52996e57", 256)
    KEY_CONTAINER_ID = _key("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", 2)
    KEY_NAME = _key("b725f130-47ef-101a-a5f1-02608c9ebac0", 10)
    KEY_BT_BATTERY = _key("104ea319-6ee2-4701-bd47-8ddbf425bbe5", 2)
else:
    _cfg = None


def _decode(ptype: int, buf) -> object:
    raw = bytes(buf)
    if ptype == DEVPROP_TYPE_STRING:
        return raw.decode("utf-16-le", errors="replace").rstrip("\x00")
    if ptype == DEVPROP_TYPE_GUID and len(raw) >= 16:
        return str(uuid.UUID(bytes_le=raw[:16]))
    if ptype == DEVPROP_TYPE_BYTE and raw:
        return raw[0]
    return None


def _interface_prop(path: str, key) -> object:
    if _cfg is None:
        return None
    ptype, size = wintypes.ULONG(0), wintypes.ULONG(0)
    cr = _cfg.CM_Get_Device_Interface_PropertyW(path, ctypes.byref(key), ctypes.byref(ptype), None, ctypes.byref(size), 0)
    if cr not in (CR_SUCCESS, CR_BUFFER_SMALL) or size.value == 0:
        return None
    buf = (ctypes.c_ubyte * size.value)()
    cr = _cfg.CM_Get_Device_Interface_PropertyW(path, ctypes.byref(key), ctypes.byref(ptype), buf, ctypes.byref(size), 0)
    return _decode(ptype.value, buf) if cr == CR_SUCCESS else None


def _node_prop(devinst: int, key) -> object:
    if _cfg is None:
        return None
    ptype, size = wintypes.ULONG(0), wintypes.ULONG(0)
    cr = _cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(key), ctypes.byref(ptype), None, ctypes.byref(size), 0)
    if cr not in (CR_SUCCESS, CR_BUFFER_SMALL) or size.value == 0:
        return None
    buf = (ctypes.c_ubyte * size.value)()
    cr = _cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(key), ctypes.byref(ptype), buf, ctypes.byref(size), 0)
    return _decode(ptype.value, buf) if cr == CR_SUCCESS else None


def path_to_instance_id(path: str) -> Optional[str]:
    """Device-interface path -> device instance ID."""
    if not IS_WINDOWS:
        return None
    try:
        got = _interface_prop(path, KEY_INSTANCE_ID)
        if isinstance(got, str) and got:
            return got
    except Exception:
        pass
    # Fallback: \\?\HID#VID_1532&PID_00C1&MI_00#7&abc&0&0000#{guid}  ->  HID\VID_...\7&abc&0&0000
    p = path
    if p.startswith("\\\\?\\"):
        p = p[4:]
    if "#{" in p:
        p = p[: p.rfind("#{")]
    return p.replace("#", "\\") or None


def _locate(instance_id: str) -> Optional[int]:
    if _cfg is None:
        return None
    node = wintypes.DWORD(0)
    return node.value if _cfg.CM_Locate_DevNodeW(ctypes.byref(node), instance_id, 0) == CR_SUCCESS else None


def container_id(instance_id: Optional[str]) -> Optional[str]:
    if not instance_id or _cfg is None:
        return None
    try:
        node = _locate(instance_id)
        got = _node_prop(node, KEY_CONTAINER_ID) if node is not None else None
        # {00000000-0000-0000-ffff-ffffffffffff} is Windows' "no container" placeholder
        if isinstance(got, str) and not got.startswith("00000000-0000-0000-ffff"):
            return got
    except Exception:
        pass
    return None


def bluetooth_battery(instance_id: Optional[str], max_levels: int = 5) -> Optional[int]:
    """Walk from a HID node up through its Bluetooth parents looking for the
    battery percentage Windows publishes. Returns 0-100 or None."""
    if not instance_id or _cfg is None:
        return None
    try:
        node = _locate(instance_id)
        for _ in range(max_levels):
            if node is None:
                return None
            val = _node_prop(node, KEY_BT_BATTERY)
            if isinstance(val, int) and 0 <= val <= 100:
                return val
            parent = wintypes.DWORD(0)
            if _cfg.CM_Get_Parent(ctypes.byref(parent), node, 0) != CR_SUCCESS:
                return None
            node = parent.value
    except Exception:
        return None
    return None
