"""Frame layout and the small part of the yalexs-ble API this package relies on.

Every frame exchanged with the lock is 18 bytes once decrypted. Requests start with ``0xEE`` and
the opcode at byte 1. Answers start with ``0xBB`` (operation result) or ``0xAA`` (acknowledgement),
again with the opcode at byte 1 and, for keypad commands, the result code at byte ``0x0F``.

The objects passed to this package are the ones yalexs-ble already manages (``PushLock`` and the
``Lock`` it hands to operations). They are described with ``Protocol`` classes instead of being
imported, so the package has no runtime dependencies and can be tested without a lock.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, TypeVar

T = TypeVar("T")

FRAME_LENGTH = 18
RESULT_BYTE = 0x0F
RESULT_OK = 0x00

RESULT_FRAME = 0xBB
ACK_FRAME = 0xAA

OP_KEYCODE_SET = 0x27
OP_KEYCODE_CLEAR = 0x28
OP_KEYCODE_ACCESS = 0x2B
OP_KEYCODE_COMMIT = 0x2C
OP_LOCK_ACTIVITY = 0x2D

ResponseMatcher = Callable[[bytes], bool]


class Session(Protocol):
    """``yalexs_ble.session.Session``: builds and sends encrypted frames."""

    def build_command(self, opcode: int) -> bytearray: ...

    async def execute(
        self,
        command: bytearray,
        command_name: str,
        response_matcher: ResponseMatcher | None = None,
    ) -> bytes: ...


class Lock(Protocol):
    """``yalexs_ble.lock.Lock``: a connected lock."""

    @property
    def session(self) -> Session | None: ...


class PushLock(Protocol):
    """``yalexs_ble.PushLock``: owns the connection and runs operations one at a time.

    In Home Assistant it is ``entry.runtime_data.lock`` of a loaded ``yalexs_ble`` config entry.
    ``_run_on_lock`` is private in yalexs-ble; it connects if needed, retries on Bluetooth errors
    and serialises operations with lock and unlock commands.
    """

    async def _run_on_lock(self, name: str, operation: Callable[[Any], Awaitable[T]]) -> T: ...


def session_of(lock: Lock) -> Session:
    """The lock's session, or an error if yalexs-ble handed over a lock that is not connected."""
    session = lock.session
    if session is None:
        raise RuntimeError("the lock is not connected")
    return session


def answer_to(opcode: int) -> ResponseMatcher:
    """Match the lock's answer to ``opcode``, as an ``0xBB`` or an ``0xAA`` frame."""

    def matches(frame: bytes) -> bool:
        return (
            len(frame) == FRAME_LENGTH
            and frame[0] in (RESULT_FRAME, ACK_FRAME)
            and frame[1] == opcode
        )

    return matches
