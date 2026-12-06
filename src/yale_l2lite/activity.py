"""Read and decode the activity log of a Yale Linus L2 Lite.

Each ``LOCK_ACTIVITY`` request returns the oldest record **and removes it from the lock**; a record
of type ``0x80`` means the log is empty. Reading the log therefore empties the history the Yale Home
app shows.

yalexs-ble 4.1.2 gives up on the L2 Lite ("did not end within 32 reads"): the lock can hold more
than a hundred records and uses record types and sources the library does not know. The layout
below was checked one action at a time on a real door; see ``docs/protocol.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum

from ._protocol import FRAME_LENGTH, OP_LOCK_ACTIVITY, RESULT_FRAME, Lock, PushLock, session_of

#: Records read per call. Whatever is left stays on the lock and is read next time.
DEFAULT_MAX_RECORDS = 80


class RecordType(IntEnum):
    """Byte 4 of an activity record."""

    LOCK = 0x00
    CODE_WITHOUT_SLOT = 0x01
    KEYPAD_WAKE = 0x04
    UNKNOWN_0D = 0x0D
    CODE = 0x0E
    PERIODIC = 0x15
    BATTERY = 0x17
    END = 0x80


class LockSource(IntEnum):
    """Byte 5 of a lock/unlock record: how the lock was operated."""

    BLUETOOTH = 0x00  #: an app or Home Assistant
    THUMBTURN_ALT = 0x01  #: the thumbturn by hand (seen alongside 0x0C)
    KEYPAD_CODE = 0x05  #: the keypad, right after a code record
    KEYPAD_BUTTON = 0x0B  #: the lock button on the keypad
    THUMBTURN = 0x0C  #: the thumbturn by hand, inside


class LockAction(StrEnum):
    LOCK = "lock"
    UNLOCK = "unlock"
    JAMMED = "jammed"


_LOCK_STATES = {0x03: LockAction.UNLOCK, 0x05: LockAction.LOCK, 0x07: LockAction.JAMMED}
_CODE_OK = 0x03
_CODE_WRONG = 0xF3
_REMOTE_HOME_ASSISTANT = 0x02
_SOURCE_TEXT: dict[int, str] = {
    LockSource.KEYPAD_CODE: "with a keypad code",
    LockSource.KEYPAD_BUTTON: "with the keypad button",
    LockSource.THUMBTURN: "by hand",
    LockSource.THUMBTURN_ALT: "by hand",
}


@dataclass(frozen=True, slots=True)
class LockEvent:
    """The lock was locked or unlocked (or jammed)."""

    at: datetime
    action: LockAction
    source: LockSource | int  #: an ``int`` when the source is not one we know
    remote_type: int  #: byte 7; ``0x02`` when Home Assistant sent the command

    @property
    def by_hand(self) -> bool:
        return self.source in (LockSource.THUMBTURN, LockSource.THUMBTURN_ALT)


@dataclass(frozen=True, slots=True)
class KeypadCode:
    """A right code was typed on the keypad. ``slot`` is ``None`` for records that carry none."""

    at: datetime
    slot: int | None


@dataclass(frozen=True, slots=True)
class WrongCode:
    """A code that does not exist was typed on the keypad."""

    at: datetime


@dataclass(frozen=True, slots=True)
class BatteryLevel:
    at: datetime
    percent: int


Record = LockEvent | KeypadCode | WrongCode | BatteryLevel


class LogReadError(Exception):
    """Reading stopped halfway. ``frames`` holds what was read: it is already gone from the lock."""

    def __init__(self, frames: list[bytes]) -> None:
        super().__init__(f"reading the activity log stopped after {len(frames)} records")
        self.frames = frames


def _time(frame: bytes, start: int) -> datetime:
    return datetime.fromtimestamp(int.from_bytes(frame[start : start + 4], "little"), UTC)


def is_activity_frame(frame: bytes) -> bool:
    return len(frame) == FRAME_LENGTH and frame[0] == RESULT_FRAME and frame[1] == OP_LOCK_ACTIVITY


def is_end(frame: bytes) -> bool:
    return frame[4] == RecordType.END


def parse(frame: bytes) -> Record | None:
    """Decode one record, or return ``None`` for records that say nothing about the door.

    :raises ValueError: ``frame`` is not an activity record.
    """
    if not is_activity_frame(frame):
        raise ValueError("not an activity log record")
    kind = frame[4]
    if kind == RecordType.LOCK:
        action = _LOCK_STATES.get(frame[6])
        if action is None:
            return None
        source: LockSource | int = (
            LockSource(frame[5]) if frame[5] in LockSource._value2member_map_ else frame[5]
        )
        return LockEvent(at=_time(frame, 8), action=action, source=source, remote_type=frame[7])
    if kind == RecordType.CODE:
        result = frame[12]
        if result == _CODE_OK:
            return KeypadCode(at=_time(frame, 5), slot=int.from_bytes(frame[10:12], "little"))
        if result == _CODE_WRONG:
            return WrongCode(at=_time(frame, 5))
        return None  # slot 0 with result 0x05 appears while codes are being managed
    if kind == RecordType.CODE_WITHOUT_SLOT:
        return KeypadCode(at=_time(frame, 5), slot=None)
    if kind == RecordType.BATTERY and 0 < frame[15] <= 100:
        return BatteryLevel(at=_time(frame, 5), percent=frame[15])
    return None


def describe(record: Record) -> str:
    """A short English sentence for a record."""
    match record:
        case KeypadCode(slot=None):
            return "right code on the keypad"
        case KeypadCode(slot=slot):
            return f"right code on the keypad (slot {slot})"
        case WrongCode():
            return "wrong code on the keypad"
        case BatteryLevel(percent=percent):
            return f"battery {percent}%"
        case LockEvent(action=action, source=source, remote_type=remote):
            if source == LockSource.BLUETOOTH:
                how = (
                    "from Home Assistant" if remote == _REMOTE_HOME_ASSISTANT else "over Bluetooth"
                )
            else:
                how = _SOURCE_TEXT.get(int(source), f"by source 0x{int(source):02x}")
            return f"{action} {how}"


async def read_log(push_lock: PushLock, max_records: int = DEFAULT_MAX_RECORDS) -> list[bytes]:
    """Read new records, oldest first, until the log is empty or ``max_records`` were read.

    Every record read is removed from the lock.

    :raises LogReadError: the connection failed halfway; the records already read are attached.
    """
    if max_records < 1:
        raise ValueError("max_records must be at least 1")
    frames: list[bytes] = []

    async def operation(lock: Lock) -> None:
        session = session_of(lock)
        for _ in range(max_records):
            command = session.build_command(OP_LOCK_ACTIVITY)
            frame = bytes(await session.execute(command, "lock_activity", is_activity_frame))
            if is_end(frame):
                return
            frames.append(frame)

    try:
        await push_lock._run_on_lock("lock_activity", operation)
    except Exception as err:
        raise LogReadError(frames) from err
    return frames
