"""Write and delete keypad codes on a Yale Linus L2 Lite.

The lock takes a new code in four steps: clear the slot, set the code, give it "always" access and
commit. yalexs-ble 4.1.2 sends the same steps but only accepts ``0xBB`` answers; the L2 Lite answers
"clear" with an ``0xAA`` frame, so the library times out. Here both kinds are accepted.

Verified on a real door: a code written with :func:`set_code` opened the lock from the Linus keypad,
and after :func:`clear_code` it was refused. Reading codes back is not possible on the L2 Lite (it
always answers "empty"), so keep track of the slots you use.
"""

from __future__ import annotations

import re

from ._protocol import (
    OP_KEYCODE_ACCESS,
    OP_KEYCODE_CLEAR,
    OP_KEYCODE_COMMIT,
    OP_KEYCODE_SET,
    RESULT_BYTE,
    RESULT_OK,
    Lock,
    PushLock,
    Session,
    answer_to,
    session_of,
)

MIN_SLOT = 1
MAX_SLOT = 0xFFFF
#: Code lengths accepted here. The protocol has room for 14 digits; Yale keypads use 4 to 10.
MIN_DIGITS = 4
MAX_DIGITS = 10

PIN_BYTES = 7
ACCESS_ALWAYS = 0x80
CREDENTIAL_PIN = 0x00

_PIN_OFFSET = 0x04
_SLOT_LOW = 0x0B
_CREDENTIAL = 0x0C
_SLOT_HIGH = 0x0D
_ACCESS_CREDENTIAL = 0x0D

_DIGITS = re.compile(rf"[0-9]{{{MIN_DIGITS},{MAX_DIGITS}}}")


class KeypadError(Exception):
    """The lock refused a step: the result byte was not 0 (for example, the code already exists)."""

    def __init__(self, step: str, result: int) -> None:
        super().__init__(f"{step} refused by the lock (result 0x{result:02x})")
        self.step = step
        self.result = result


def encode_pin(pin: str) -> bytes:
    """Pack a code as 7 BCD bytes, first digit in the high nibble, padded with ``0xF``.

    >>> encode_pin("1234").hex()
    '1234ffffffffff'
    """
    if not _DIGITS.fullmatch(pin):
        raise ValueError(f"a keypad code is {MIN_DIGITS} to {MAX_DIGITS} digits")
    return bytes.fromhex(pin.ljust(PIN_BYTES * 2, "f"))


def check_slot(slot: int) -> int:
    """Return ``slot`` if it is a valid keypad slot (1 to 65535)."""
    if not MIN_SLOT <= slot <= MAX_SLOT:
        raise ValueError(f"a keypad slot is {MIN_SLOT} to {MAX_SLOT}")
    return slot


def slot_command(session: Session, opcode: int, pin: bytes, slot: int) -> bytearray:
    """A "clear" or "commit" frame: code, slot (low byte, credential type, high byte)."""
    command = session.build_command(opcode)
    command[_PIN_OFFSET : _PIN_OFFSET + PIN_BYTES] = pin
    command[_SLOT_LOW] = slot & 0xFF
    command[_CREDENTIAL] = CREDENTIAL_PIN
    command[_SLOT_HIGH] = slot >> 8
    return command


def set_command(session: Session, pin: bytes) -> bytearray:
    """The "set" frame: the code to store."""
    command = session.build_command(OP_KEYCODE_SET)
    command[_PIN_OFFSET : _PIN_OFFSET + PIN_BYTES] = pin
    command[_CREDENTIAL] = CREDENTIAL_PIN
    return command


def access_command(session: Session) -> bytearray:
    """The "access" frame: the code works at all times."""
    command = session.build_command(OP_KEYCODE_ACCESS)
    command[_CREDENTIAL] = ACCESS_ALWAYS
    command[_ACCESS_CREDENTIAL] = CREDENTIAL_PIN
    return command


async def _send(session: Session, step: str, command: bytearray) -> bytes:
    frame = bytes(await session.execute(command, step, answer_to(command[1])))
    if frame[RESULT_BYTE] != RESULT_OK:
        raise KeypadError(step, frame[RESULT_BYTE])
    return frame


async def _clear(session: Session, slot: int) -> None:
    blank = b"\xff" * PIN_BYTES
    await _send(session, "clear_keycode", slot_command(session, OP_KEYCODE_CLEAR, blank, slot))


async def clear_code(push_lock: PushLock, slot: int) -> None:
    """Delete the code in ``slot``. Clearing an empty slot succeeds."""
    check_slot(slot)

    async def operation(lock: Lock) -> None:
        await _clear(session_of(lock), slot)

    await push_lock._run_on_lock("clear_keycode", operation)


async def set_code(push_lock: PushLock, slot: int, pin: str) -> None:
    """Store ``pin`` in ``slot``, valid at all times, replacing whatever the slot held.

    The slot is cleared first, so if a later step fails the slot is left empty, never half written.

    :raises ValueError: the slot or the code is not valid (checked before connecting).
    :raises KeypadError: the lock refused a step.
    """
    check_slot(slot)
    encoded = encode_pin(pin)

    async def operation(lock: Lock) -> None:
        session = session_of(lock)
        await _clear(session, slot)
        await _send(session, "set_keycode", set_command(session, encoded))
        await _send(session, "keycode_access", access_command(session))
        await _send(
            session, "commit_keycode", slot_command(session, OP_KEYCODE_COMMIT, encoded, slot)
        )

    await push_lock._run_on_lock("set_keycode", operation)
