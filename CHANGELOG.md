# Changelog

## 0.1.0 — 2026-12-06

First release, from testing one Yale Linus L2 Lite (firmware 1.4.4) with the Linus keypad.

- `set_code` / `clear_code`: write and delete keypad codes, accepting the L2 Lite's `0xAA` answer
  that makes yalexs-ble 4.1.2 time out. Verified on the door.
- `read_log` / `parse`: read and decode the activity log (keypad code and slot, wrong code,
  thumbturn, keypad button, Bluetooth, battery), keeping records already read if the connection
  drops.
- ESPHome Bluetooth proxy configuration that listens all the time.
- Protocol notes in `docs/protocol.md`.
