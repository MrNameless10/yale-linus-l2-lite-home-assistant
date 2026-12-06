# Yale Linus L2 Lite + Home Assistant over Bluetooth

[![CI](https://github.com/MrNameless10/yale-linus-l2-lite-home-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/MrNameless10/yale-linus-l2-lite-home-assistant/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Português](README.pt-PT.md)

Run a **Yale Linus Smart Lock L2 Lite** (with the Linus keypad) from Home Assistant through a
~€10 **ESP32 Bluetooth proxy**, and go beyond lock/unlock: **write keypad codes** and **see who
opened the door and how**. Both work on the L2 Lite, but not with the current Bluetooth library
(`yalexs-ble`) as is. This repository has:

- an **ESPHome configuration** for the proxy ([`esphome/`](esphome));
- a small, dependency-free **Python package**, `yale_l2lite`, that adds keypad codes and the activity
  log on top of the `yalexs-ble` lock Home Assistant already manages ([`src/`](src/yale_l2lite));
- **protocol notes** from a real lock, byte by byte ([`docs/protocol.md`](docs/protocol.md)).

Tested in December 2026 with Home Assistant 2026.11, ESPHome 2026.11, `yalexs-ble` 4.1.2 and lock
firmware 1.4.4.

## What works

| | |
|---|---|
| Lock / unlock and lock state | ✅ Home Assistant's built-in *Yale Access Bluetooth* integration |
| Write and delete keypad codes | ✅ `yale_l2lite.set_code` / `clear_code` (verified on the door) |
| Activity log: code and slot used, wrong codes, thumbturn, keypad button, app | ✅ `yale_l2lite.read_log` / `parse` |
| Battery level | ✅ from the activity log (the integration's battery sensor stays empty) |
| Read existing keypad codes | ❌ the lock always answers "empty" |
| Real-time state over Bluetooth without "always connected" | ❌ the lock does not announce changes ([why](docs/protocol.md#advertisements-no-real-time-state)) |

## Hardware

- **Yale Linus Smart Lock L2 Lite** and the Linus keypad.
- An **ESP32** board with Bluetooth. Tested: ESP32 DevKit V1 (ESP32-D0WD-V3, 4 MB, CP2102 USB-C).
- A USB phone charger (5 V, 1 A) **near the door**. A TV's USB port may switch off in standby.

## Proxy setup

### 1. Flash the ESP32

1. Install [ESPHome](https://esphome.io/guides/installing_esphome/): `pip install esphome`.
2. Copy [`esphome/secrets.yaml.example`](esphome/secrets.yaml.example) to `esphome/secrets.yaml`
   and fill it in (the file shows how to generate the key). `secrets.yaml` is git-ignored.
3. Plug the board in by USB and run:
   ```bash
   esphome run esphome/yale-ble-proxy.yaml
   ```
   If it does not connect, hold **BOOT** while the upload starts.

The firmware holds **no Wi-Fi password**. Set it after flashing, either:
- at <https://web.esphome.io> in Chrome: **Connect**, then **⋮ → Configure Wi-Fi**
  (do not press *Install*, it replaces this firmware); or
- by joining the **Yale BLE Proxy** hotspot from a phone and picking your network.

The board must be on **the same network as Home Assistant**, on 2.4 GHz.

### 2. Add it to Home Assistant

Home Assistant discovers the board under *Settings → Devices & services*. Add it with the
`api_encryption_key` from `secrets.yaml`; it then works as a Bluetooth scanner.

### 3. Add the lock

If Home Assistant's **Yale** (cloud) integration is set up with the account that owns the lock, the
lock shows up under **Yale Access Bluetooth** with its offline key already filled in: confirm it.
Otherwise see the [integration docs](https://www.home-assistant.io/integrations/yalexs_ble/).

### 4. Check the signal

*Settings → Devices & services → Bluetooth → Configure → Advertisement monitor*, find the lock and
aim for **better than -75 dBm**. What we measured:

- a **metal case** around the ESP32 cost ~30 dB (-66 → -94 dBm);
- at **-90 dBm**, locking sometimes ended *jammed → unlocked*;
- ESPHome's default scan settings listen ~9% of the time; this configuration listens all the time.

### 5. The board's button (optional)

The BOOT button reports **click** and **double click** as an event entity (e.g. "click → lock the
door"). Holding it **10 s** forgets Wi-Fi and reopens the hotspot. The blue LED blinks while there is
no Wi-Fi or no Home Assistant connection.

## The `yale_l2lite` package

```bash
pip install "yale-l2lite @ git+https://github.com/MrNameless10/yale-linus-l2-lite-home-assistant"
```

No dependencies: it works on the `PushLock` object that `yalexs-ble` (and so Home Assistant's
integration) already manages, so there is only one Bluetooth connection to the lock. For example,
inside a Home Assistant custom integration:

```python
from yale_l2lite import LogReadError, clear_code, describe, parse, read_log, set_code

entry = hass.config_entries.async_loaded_entries("yalexs_ble")[0]
push_lock = entry.runtime_data.lock

await set_code(push_lock, slot=101, pin="4827")  # works on the keypad right away
await clear_code(push_lock, slot=101)

try:
    frames = await read_log(push_lock)
except LogReadError as err:
    frames = err.frames  # already removed from the lock: keep them
for record in filter(None, map(parse, frames)):
    print(record.at, describe(record))  # e.g. "right code on the keypad (slot 26)"
await push_lock.update()  # refresh the lock state on the same connection
```

| API | |
|---|---|
| `set_code(push_lock, slot, pin)` | Store a 4–10 digit code in slot 1–65535, valid at all times. Clears the slot first. Raises `KeypadError` if the lock refuses a step, `ValueError` for a bad slot or code (before connecting). |
| `clear_code(push_lock, slot)` | Delete a slot. |
| `read_log(push_lock, max_records=80)` | New log records, oldest first. **Each record read is removed from the lock.** Raises `LogReadError` carrying the records already read if the connection drops. |
| `parse(frame)` | `KeypadCode`, `WrongCode`, `LockEvent`, `BatteryLevel`, or `None` for records that say nothing about the door. |
| `describe(record)` | A short English sentence. |

Things to know:

- **Reading the log empties it**: the Yale Home app no longer shows what you read.
- Codes cannot be read back, so you cannot see which slots the Yale Home app uses. Keep your own
  range (Yale Home used low numbers on our lock; we use 100–199) and map Yale Home's slot numbers
  to names yourself.
- Codes written this way do not appear in the Yale Home app.
- `PushLock._run_on_lock`, `Lock.session` and the frame layout are private to `yalexs-ble`; the
  compatibility tests pin the version they were checked against.

A ready-made Home Assistant integration (services for codes, an event entity for the log, a battery
sensor) is planned.

## Real-time state

The L2 Lite's Bluetooth advertisement never changes, so Home Assistant only learns about a change
made at the door when it next connects. Options:

- read the log every few minutes and refresh the state on the same connection (cheap, complete,
  a few minutes late) — what we do, every 10 minutes;
- the integration's **always connected** option: immediate, more battery
  ([home-assistant/core#120118](https://github.com/home-assistant/core/issues/120118));
- **Matter over Thread**, which the L2 Lite supports: made for battery devices, needs a Thread
  border router. Not tested yet.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]" "yalexs-ble==4.1.2"   # yalexs-ble only for the compatibility tests
ruff check . && ruff format --check . && mypy && pytest
```

Tests use frames captured from the real lock and a fake `PushLock`, so no lock is needed.
`tests/test_yalexs_compat.py` checks that every frame matches the one `yalexs-ble` builds.

Contributions are welcome, especially **logs from other Linus models or firmware versions**: open an
issue with the lock model, firmware and the frames you saw (remove anything that identifies your
lock).

## Safety

Not affiliated with Yale or ASSA ABLOY. This controls a real door: test with someone at the door,
keep a key or another way in, and remember that anyone with access to your Home Assistant can manage
the door's codes. MIT licence.
