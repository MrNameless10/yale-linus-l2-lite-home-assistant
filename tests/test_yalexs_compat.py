"""The frames built here must match yalexs-ble's own, byte for byte.

Skipped when yalexs-ble is not installed (the package itself does not depend on it); CI runs it.
"""

from __future__ import annotations

from typing import Any

import pytest

yalexs_ble = pytest.importorskip("yalexs_ble")

from yalexs_ble import util as yale_util  # noqa: E402
from yalexs_ble.const import Commands  # noqa: E402
from yalexs_ble.lock import Lock as YaleLock  # noqa: E402
from yalexs_ble.session import Session as YaleSession  # noqa: E402

from yale_l2lite import _protocol, encode_pin  # noqa: E402
from yale_l2lite.keypad import access_command, set_command, slot_command  # noqa: E402


class _Builder:
    """Uses yalexs-ble's own build_command (it does not touch the session's state)."""

    def build_command(self, opcode: int) -> bytearray:
        command: bytearray = YaleSession.build_command(self, opcode)  # type: ignore[arg-type]
        return command

    async def execute(self, *args: Any, **kwargs: Any) -> bytes:
        raise NotImplementedError


class _YaleLockShim:
    session = _Builder()


def test_opcodes_match() -> None:
    assert Commands.KEYCODE_SET.value == _protocol.OP_KEYCODE_SET
    assert Commands.KEYCODE_CLEAR.value == _protocol.OP_KEYCODE_CLEAR
    assert Commands.KEYCODE_ACCESS.value == _protocol.OP_KEYCODE_ACCESS
    assert Commands.KEYCODE_COMMIT.value == _protocol.OP_KEYCODE_COMMIT
    assert Commands.LOCK_ACTIVITY.value == _protocol.OP_LOCK_ACTIVITY


@pytest.mark.parametrize("pin", ["1234", "0000", "4827193650"])
def test_pin_encoding_matches(pin: str) -> None:
    assert encode_pin(pin) == yale_util.encode_keycode_pin(pin)


@pytest.mark.parametrize("slot", [1, 101, 0x0165, 0xFFFF])
@pytest.mark.parametrize("opcode", [Commands.KEYCODE_CLEAR.value, Commands.KEYCODE_COMMIT.value])
def test_slot_commands_match(slot: int, opcode: int) -> None:
    pin = encode_pin("4827")
    ours = slot_command(_Builder(), opcode, pin, slot)
    theirs = YaleLock._keycode_slot_command(_YaleLockShim(), opcode, pin, slot)  # type: ignore[arg-type]
    assert ours == theirs


def test_set_and_access_commands_match_the_library_steps() -> None:
    pin = encode_pin("4827")
    expected_set = _Builder().build_command(Commands.KEYCODE_SET.value)
    yale_util._copy(expected_set, pin, destLocation=0x04)
    expected_set[0x0C] = 0x00
    assert set_command(_Builder(), pin) == expected_set

    expected_access = _Builder().build_command(Commands.KEYCODE_ACCESS.value)
    expected_access[0x0C], expected_access[0x0D] = 0x80, 0x00
    assert access_command(_Builder()) == expected_access
