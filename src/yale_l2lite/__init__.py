"""Keypad codes and the activity log of a Yale Linus L2 Lite, on top of yalexs-ble.

Works with the ``PushLock`` that Home Assistant's Yale Access Bluetooth integration already keeps,
so there is a single Bluetooth connection to the lock::

    from yale_l2lite import read_log, parse, set_code

    push_lock = hass.config_entries.async_loaded_entries("yalexs_ble")[0].runtime_data.lock
    await set_code(push_lock, 101, "4827")
    records = [r for frame in await read_log(push_lock) if (r := parse(frame))]
"""

from .activity import (
    BatteryLevel,
    KeypadCode,
    LockAction,
    LockEvent,
    LockSource,
    LogReadError,
    Record,
    RecordType,
    WrongCode,
    describe,
    parse,
    read_log,
)
from .keypad import KeypadError, clear_code, encode_pin, set_code

__all__ = [
    "BatteryLevel",
    "KeypadCode",
    "KeypadError",
    "LockAction",
    "LockEvent",
    "LockSource",
    "LogReadError",
    "Record",
    "RecordType",
    "WrongCode",
    "clear_code",
    "describe",
    "encode_pin",
    "parse",
    "read_log",
    "set_code",
]
__version__ = "0.1.0"
