"""Keypad code commands, checked byte by byte against what the L2 Lite accepted on a real door."""

from __future__ import annotations

import asyncio

import pytest

from yale_l2lite import KeypadError, clear_code, encode_pin, set_code

from .fakes import FakePushLock, FakeSession, answer

CLEAR, SET, ACCESS, COMMIT = 0x28, 0x27, 0x2B, 0x2C
ACK, RESULT = 0xAA, 0xBB

# What the L2 Lite answered: 0xAA to "clear", 0xBB to the other steps.
L2_LITE_ANSWERS = [
    answer(ACK, CLEAR),
    answer(RESULT, SET),
    answer(RESULT, ACCESS),
    answer(RESULT, COMMIT),
]


def test_encode_pin_is_bcd_padded_with_f() -> None:
    assert encode_pin("1234").hex() == "1234ffffffffff"
    assert encode_pin("0012345678").hex() == "0012345678ffff"


@pytest.mark.parametrize("pin", ["", "123", "12345678901", "12a4", " 1234", "１２３４"])  # noqa: RUF001
def test_encode_pin_rejects_bad_codes(pin: str) -> None:
    with pytest.raises(ValueError, match="4 to 10 digits"):
        encode_pin(pin)


def test_set_code_sends_the_four_steps() -> None:
    session = FakeSession(L2_LITE_ANSWERS)
    push_lock = FakePushLock(session)
    asyncio.run(set_code(push_lock, 0x0165, "4827"))

    assert push_lock.operations == ["set_keycode"]
    names = [name for name, _ in session.sent]
    assert names == ["clear_keycode", "set_keycode", "keycode_access", "commit_keycode"]
    clear, set_, access, commit = (sent for _, sent in session.sent)

    assert clear[1] == CLEAR
    assert clear[4:11] == b"\xff" * 7
    assert (clear[0x0B], clear[0x0C], clear[0x0D]) == (0x65, 0x00, 0x01)

    assert set_[1] == SET
    assert set_[4:11].hex() == "4827ffffffffff"
    assert set_[0x0C] == 0x00

    assert access[1] == ACCESS
    assert (access[0x0C], access[0x0D]) == (0x80, 0x00)

    assert commit[1] == COMMIT
    assert commit[4:11].hex() == "4827ffffffffff"
    assert (commit[0x0B], commit[0x0C], commit[0x0D]) == (0x65, 0x00, 0x01)


def test_answers_to_other_commands_are_not_taken_for_ours() -> None:
    stray = answer(RESULT, 0x02)
    session = FakeSession([stray, *L2_LITE_ANSWERS])
    asyncio.run(set_code(FakePushLock(session), 101, "4827"))
    assert len(session.sent) == 4


def test_clear_code() -> None:
    session = FakeSession([answer(ACK, CLEAR)])
    push_lock = FakePushLock(session)
    asyncio.run(clear_code(push_lock, 101))
    assert push_lock.operations == ["clear_keycode"]
    ((name, sent),) = session.sent
    assert (name, sent[1], sent[0x0B], sent[0x0D]) == ("clear_keycode", CLEAR, 101, 0)


def test_refused_step_raises_and_stops() -> None:
    session = FakeSession([answer(ACK, CLEAR), answer(RESULT, SET, result=0x06)])
    with pytest.raises(KeypadError) as caught:
        asyncio.run(set_code(FakePushLock(session), 101, "4827"))
    assert (caught.value.step, caught.value.result) == ("set_keycode", 0x06)
    assert len(session.sent) == 2


@pytest.mark.parametrize("slot", [0, -1, 0x10000])
def test_bad_slot_is_refused_before_connecting(slot: int) -> None:
    push_lock = FakePushLock(FakeSession([]))
    with pytest.raises(ValueError, match="keypad slot"):
        asyncio.run(set_code(push_lock, slot, "4827"))
    with pytest.raises(ValueError, match="keypad slot"):
        asyncio.run(clear_code(push_lock, slot))
    assert push_lock.operations == []


def test_bad_code_is_refused_before_connecting() -> None:
    push_lock = FakePushLock(FakeSession([]))
    with pytest.raises(ValueError, match="4 to 10 digits"):
        asyncio.run(set_code(push_lock, 101, "12"))
    assert push_lock.operations == []


def test_needs_a_connected_lock() -> None:
    with pytest.raises(RuntimeError):
        asyncio.run(clear_code(FakePushLock(None), 101))
