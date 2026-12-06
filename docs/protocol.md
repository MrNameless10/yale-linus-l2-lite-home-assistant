# Yale Linus L2 Lite over Bluetooth: what works and how

Notes from testing one **Yale Linus Smart Lock L2 Lite** (firmware 1.4.4) with the **Yale Linus keypad**,
Home Assistant 2026.11 and its built-in *Yale Access Bluetooth* integration, which uses
[`yalexs-ble`](https://github.com/Yale-Libs/yalexs-ble) 4.1.2. The lock was reached through an ESPHome
Bluetooth proxy (see [`../esphome`](../esphome)). Tested in December 2026.

Everything below was observed on a real lock and door. Byte offsets count from 0 in the **decrypted**
18-byte frames that `yalexs-ble` sends and receives on the lock's session (the same channel the
library uses for keypad commands). Times are Unix seconds, little endian, UTC.

## Summary

| Feature | Works with `yalexs-ble` 4.1.2 as is? | Works on the L2 Lite? |
|---|---|---|
| Lock / unlock, lock state | ✅ | ✅ |
| Offline key from the Yale cloud integration | ✅ | ✅ (picked up automatically) |
| **Write a keypad code** (`set_keycode`) | ❌ times out | ✅ with a small change (below) |
| **Delete a keypad code** (`clear_keycode`) | ❌ times out | ✅ with the same change |
| Read a keypad code (`get_keycode`) | ❌ times out | ❌ always answers "empty" |
| **Activity log** (who / how the door was used) | ❌ "did not end within 32 reads" | ✅ with a small parser (below) |
| Battery (`sensor.*_battery`) | ❌ stays unknown | ✅ from the activity log |
| Real-time state from Bluetooth advertisements | ❌ | ❌ the advertisement never changes |
| Real-time state over Matter / Thread | not tested | the L2 Lite supports Matter over Thread |

## Keypad codes

The library writes a code in four steps, each answered by the lock with a result frame:

| Step | Opcode | Request | L2 Lite answer |
|---|---|---|---|
| Clear the slot | `0x28` | blank code (`0xFF` × 7) at `[4:11]`, slot low byte at `[0x0B]`, `0x00` (PIN) at `[0x0C]`, slot high byte at `[0x0D]` | **`0xAA`** frame, result `[0x0F]` = `0x00` |
| Set the code | `0x27` | code as BCD at `[4:11]` (first digit in the high nibble, padded with `0xF`), `0x00` at `[0x0C]` | `0xBB` frame, result `0x00` |
| Access "always" | `0x2B` | `0x80` at `[0x0C]`, `0x00` at `[0x0D]` | `0xBB` frame, result `0x00` |
| Commit | `0x2C` | same layout as *clear*, with the code | `0xBB` frame, result `0x00` |

`yalexs-ble` only accepts `0xBB` result frames for keypad commands, so it waits for an answer to
*clear* that never comes in the expected form and gives up with a timeout. Because `set_keycode`
starts by clearing the slot, writing fails too.

**Fix:** accept either `0xAA` or `0xBB` as long as byte `[1]` is the command's opcode, and check the
result at `[0x0F]`. See [`keypad.py`](../src/yale_l2lite/keypad.py).

Verified on the door: a 10-digit code written this way to slot 250, and later a code in slot 101,
opened the lock from the Linus keypad; after *clear*, the same code was refused.

### Reading codes does not work

`KEYCODE_GET` (`0x39`, slot at `[4:6]`) gets a quick `0xAA 0x39` answer with the slot echoed at `[4:6]`
and result `0x00`, but the code bytes `[6:13]` are **always zero** — for every slot tried (1–12, 20,
100, 255), including slots that held codes created in the Yale Home app. So there is no way to see
which slots are free. Yale Home put its codes in low slots (26 and 27 here); a separate range such as
100–199 avoids them.

## Activity log

Each `LOCK_ACTIVITY` request (`0x2D`, no arguments) returns **the oldest record and removes it from the
lock**. A record with `0x80` at `[4]` means the log is empty. Answers are `0xBB` frames.

**Reading the log empties it: the Yale Home app no longer shows what was read.**

| Type `[4]` | Meaning | Fields |
|---|---|---|
| `0x00` | Lock or unlock | source `[5]`, state `[6]` (`0x03` unlocked, `0x05` locked), remote type `[7]`, time `[8:12]` |
| `0x0E` | Code entered on the keypad | time `[5:9]`, slot `[10:12]`, result `[12]`: `0x03` right code, `0xF3` wrong code (slot 0). Slot 0 with `0x05` appears when codes are managed: ignore |
| `0x01` | Code entered, without a slot number (seen with a code in slot 250) | time `[5:9]` |
| `0x17` | Battery | time `[5:9]`, **percent `[15]`** (100 and 99 on a new lock) |
| `0x04` | Keypad woke up (before a code) | time `[5:9]` |
| `0x15` | Periodic, every 3 hours | time `[5:9]` |
| `0x0D` | Unknown, rare | |
| `0x80` | End of log | |

Sources of a lock/unlock record (`0x00`), checked one by one at the door:

| Source `[5]` | What happened |
|---|---|
| `0x00` | Over Bluetooth (an app or Home Assistant). `[7]` was `0x02` when Home Assistant sent it |
| `0x05` | Keypad, right after a `0x0E` code record (a few seconds later) |
| `0x0B` | Lock button on the keypad |
| `0x0C` | Thumbturn by hand (inside) |
| `0x01` | Also the thumbturn by hand (turning it or pressing its button; both values were seen) |

Example (a code in slot 26 followed by the unlock it caused):

```
bb 2d 00 9f 04 36 0e 10 6b b4 00 00 00 00 00 00 02 00   0x04 keypad woke up
bb 2d 00 5e 0e 3a 0e 10 6b 00 1a 00 03 00 a8 22 02 00   0x0E code, slot 0x001a = 26, right code
bb 2d 00 6a 00 05 03 00 3f 0e 10 6b a8 22 12 00 02 00   0x00 source 0x05 (keypad), unlocked
bb 2d 00 94 80 02 00 00 00 00 00 00 00 00 00 00 02 00   0x80 end of log
```

Why the library gives up: it reads at most 32 records per pass and expects to reach `0x80`. Our lock
had ~130 records stored since installation, and most sources and types above are unknown to the
library. Reading up to 80 records per pass and parsing the types above works; after the first
drain only a few new records arrive between reads. See [`activity.py`](../src/yale_l2lite/activity.py).

How the lock was used, from this log: *code on the keypad* → entered (the keypad is outside),
*thumbturn* → left, *keypad button* → locked from outside, *Bluetooth* → an app (Home Assistant can
match it to the user who pressed the button by time).

## Advertisements: no real-time state

The lock advertises every ~0.7–6 s (seen through a proxy that listens all the time) with:

- the service UUID `0000fe24-0000-1000-8000-00805f9b34fb`;
- manufacturer data for company `0x01D1` (465), alternating a 1-byte value and an 18-byte value
  (two zero bytes + the lock's 16-byte cloud ID);
- its Bluetooth name.

`yalexs-ble` treats a change in the 1-byte value as "something happened, connect and read the state".
On the L2 Lite that byte was **always `0x01`**: locked or unlocked, by hand, keypad or app, and before
and after reading the activity log. The rest of the advertisement never changed either, and there were
no bursts of advertisements after an event.

So, without the "always connected" option, Home Assistant only learns the state when it connects
(a command from Home Assistant, or a periodic read). With "always connected" the lock pushes changes,
but it keeps a Bluetooth connection open, which uses more battery
([home-assistant/core#120118](https://github.com/home-assistant/core/issues/120118)).

What we do instead: read the activity log every 10 minutes and, on the same connection, ask
`yalexs-ble` to refresh the state. That is cheap on the battery and complete, but up to 10 minutes late.

The L2 Lite also supports **Matter over Thread**, which is designed for battery devices and pushes
state changes. That needs a Thread border router; not tested yet.

## Other things we learned

- **A metal case around the ESP32 killed the signal**: -94 dBm with the case, -66 dBm without, same
  place. At -90 dBm and below, locking sometimes ended in *jammed → unlocked* (the command was retried
  after the lock had already locked).
- **ESPHome's default scan settings** (30 ms out of 320 ms) missed most advertisements; listening all
  the time (`interval` = `window` = 1100 ms) fixed it.
- The **offline key** was taken from Home Assistant's *Yale* (cloud) integration automatically: the
  lock was discovered by *Yale Access Bluetooth* ready to add, with no manual key.
