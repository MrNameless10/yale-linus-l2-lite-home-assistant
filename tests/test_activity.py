"""Activity log records captured from a real Yale Linus L2 Lite (December 2026)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from yale_l2lite import (
    BatteryLevel,
    KeypadCode,
    LockAction,
    LockEvent,
    LockSource,
    LogReadError,
    WrongCode,
    describe,
    parse,
    read_log,
)

from .fakes import FakePushLock, FakeSession, frame

KEYPAD_WAKE = frame("bb 2d 00 9f 04 36 0e 10 6b b4 00 00 00 00 00 00 02 00")
CODE_SLOT_26 = frame("bb 2d 00 5e 0e 3a 0e 10 6b 00 1a 00 03 00 a8 22 02 00")
KEYPAD_UNLOCK = frame("bb 2d 00 6a 00 05 03 00 3f 0e 10 6b a8 22 12 00 02 00")
KEYPAD_BUTTON_LOCK = frame("bb 2d 00 46 00 0b 05 00 63 15 10 6b 9a 22 11 00 02 00")
THUMBTURN_UNLOCK = frame("bb 2d 00 c6 00 0c 03 00 a1 f5 0f 6b ff 22 10 00 02 00")
WRONG_CODE = frame("bb 2d 00 e1 0e f3 f4 0f 6b 00 00 00 f3 64 4c 23 02 00")
CODE_WITHOUT_SLOT = frame("bb 2d 00 e2 01 aa 87 10 6b 98 31 cf 95 ce 7b 11 02 00")
BATTERY = frame("bb 2d 00 ca 17 27 f8 0f 6b 86 00 0f ea 0e ab 64 02 00")
PERIODIC = frame("bb 2d 00 ac 15 8a 8a 10 6b 96 22 10 ff ff 00 00 02 00")
END = frame("bb 2d 00 94 80 02 00 00 00 00 00 00 00 00 00 00 02 00")


def at(timestamp: int) -> datetime:
    return datetime.fromtimestamp(timestamp, UTC)


def test_keypad_code_with_slot() -> None:
    assert parse(CODE_SLOT_26) == KeypadCode(at=at(0x6B100E3A), slot=26)


def test_unlock_by_keypad_follows_the_code() -> None:
    event = parse(KEYPAD_UNLOCK)
    assert event == LockEvent(
        at=at(0x6B100E3F), action=LockAction.UNLOCK, source=LockSource.KEYPAD_CODE, remote_type=0
    )
    assert isinstance(event, LockEvent)
    assert not event.by_hand


def test_lock_with_keypad_button() -> None:
    event = parse(KEYPAD_BUTTON_LOCK)
    assert isinstance(event, LockEvent)
    assert (event.action, event.source) == (LockAction.LOCK, LockSource.KEYPAD_BUTTON)


def test_thumbturn_is_by_hand() -> None:
    event = parse(THUMBTURN_UNLOCK)
    assert isinstance(event, LockEvent)
    assert event.by_hand
    assert describe(event) == "unlock by hand"


def test_wrong_code() -> None:
    assert parse(WRONG_CODE) == WrongCode(at=at(0x6B0FF4F3))


def test_code_without_slot() -> None:
    assert parse(CODE_WITHOUT_SLOT) == KeypadCode(at=at(0x6B1087AA), slot=None)


def test_battery_percent() -> None:
    assert parse(BATTERY) == BatteryLevel(at=at(0x6B0FF827), percent=100)


@pytest.mark.parametrize("record", [KEYPAD_WAKE, PERIODIC, END])
def test_records_without_door_meaning_are_skipped(record: bytes) -> None:
    assert parse(record) is None


def test_unknown_source_is_kept_as_a_number() -> None:
    data = bytearray(KEYPAD_UNLOCK)
    data[5] = 0x42
    event = parse(bytes(data))
    assert isinstance(event, LockEvent)
    assert event.source == 0x42
    assert describe(event) == "unlock by source 0x42"


def test_bluetooth_from_home_assistant() -> None:
    data = bytearray(KEYPAD_BUTTON_LOCK)
    data[5], data[7] = LockSource.BLUETOOTH, 0x02
    event = parse(bytes(data))
    assert isinstance(event, LockEvent)
    assert describe(event) == "lock from Home Assistant"


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        KEYPAD_UNLOCK[:-1],
        bytes([0xAA]) + KEYPAD_UNLOCK[1:],
        KEYPAD_UNLOCK[:1] + b"\x39" + KEYPAD_UNLOCK[2:],
    ],
)
def test_parse_rejects_other_frames(bad: bytes) -> None:
    with pytest.raises(ValueError, match="not an activity log record"):
        parse(bad)


def test_describe() -> None:
    assert describe(KeypadCode(at=at(0), slot=26)) == "right code on the keypad (slot 26)"
    assert describe(KeypadCode(at=at(0), slot=None)) == "right code on the keypad"
    assert describe(WrongCode(at=at(0))) == "wrong code on the keypad"
    assert describe(BatteryLevel(at=at(0), percent=99)) == "battery 99%"


def test_read_log_until_end() -> None:
    session = FakeSession([KEYPAD_WAKE, CODE_SLOT_26, KEYPAD_UNLOCK, END])
    frames = asyncio.run(read_log(FakePushLock(session)))
    assert frames == [KEYPAD_WAKE, CODE_SLOT_26, KEYPAD_UNLOCK]
    assert len(session.sent) == 4
    assert all(sent[1] == 0x2D for _, sent in session.sent)


def test_read_log_ignores_unrelated_notifications() -> None:
    notification = frame("aa 02 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00")
    session = FakeSession([notification, CODE_SLOT_26, END])
    assert asyncio.run(read_log(FakePushLock(session))) == [CODE_SLOT_26]


def test_read_log_stops_at_max_records() -> None:
    session = FakeSession([KEYPAD_WAKE, CODE_SLOT_26, KEYPAD_UNLOCK, END])
    assert asyncio.run(read_log(FakePushLock(session), max_records=2)) == [
        KEYPAD_WAKE,
        CODE_SLOT_26,
    ]


def test_read_log_keeps_what_was_read_when_it_fails() -> None:
    session = FakeSession([KEYPAD_WAKE, CODE_SLOT_26])  # no end: the third read times out
    with pytest.raises(LogReadError) as caught:
        asyncio.run(read_log(FakePushLock(session)))
    assert caught.value.frames == [KEYPAD_WAKE, CODE_SLOT_26]
    assert isinstance(caught.value.__cause__, TimeoutError)


def test_read_log_needs_a_connected_lock() -> None:
    with pytest.raises(LogReadError) as caught:
        asyncio.run(read_log(FakePushLock(None)))
    assert isinstance(caught.value.__cause__, RuntimeError)


def test_read_log_rejects_zero_records() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        asyncio.run(read_log(FakePushLock(FakeSession([])), max_records=0))
