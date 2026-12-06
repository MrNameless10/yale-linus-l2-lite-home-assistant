"""A stand-in for the parts of yalexs-ble the package uses, so tests run without a lock."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from typing import Any, TypeVar

T = TypeVar("T")


def frame(hex_string: str) -> bytes:
    return bytes.fromhex(hex_string.replace(" ", ""))


def answer(kind: int, opcode: int, result: int = 0x00) -> bytes:
    """An 18-byte answer frame with ``result`` at byte 0x0F."""
    data = bytearray(18)
    data[0], data[1], data[0x0F] = kind, opcode, result
    return bytes(data)


class FakeSession:
    """Records every command and answers from a script.

    For each command, the frames in ``script`` are offered to the response matcher in order; frames
    it rejects are skipped (like unsolicited notifications), the first it accepts is returned.
    """

    def __init__(self, script: Iterable[bytes]) -> None:
        self._script = list(script)
        self.sent: list[tuple[str, bytes]] = []

    def build_command(self, opcode: int) -> bytearray:
        command = bytearray(18)
        command[0], command[1], command[0x10] = 0xEE, opcode, 0x02
        return command

    async def execute(
        self,
        command: bytearray,
        command_name: str,
        response_matcher: Callable[[bytes], bool] | None = None,
    ) -> bytes:
        self.sent.append((command_name, bytes(command)))
        while self._script:
            candidate = self._script.pop(0)
            if response_matcher is None or response_matcher(candidate):
                return candidate
        raise TimeoutError(f"no answer to {command_name}")


class FakeLock:
    def __init__(self, session: FakeSession | None) -> None:
        self.session = session


class FakePushLock:
    def __init__(self, session: FakeSession | None) -> None:
        self.lock = FakeLock(session)
        self.operations: list[str] = []

    async def _run_on_lock(self, name: str, operation: Callable[[Any], Awaitable[T]]) -> T:
        self.operations.append(name)
        return await operation(self.lock)
