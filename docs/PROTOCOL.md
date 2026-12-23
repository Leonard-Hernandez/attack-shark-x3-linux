# Attack Shark X3 USB HID protocol

What `x3ctl` relies on. "Hardware" means seen on a real X3 through the 2.4 GHz receiver;
"vendor" means read from the vendor's `X3.exe`; "projects" means documented by the projects credited in the README.

## Transport

Configuration uses HID **feature reports** on USB interface 2, the one whose descriptor contains usage page `0x0B`, usage `0x00`.

| Report | Length | Content |
|---|---|---|
| `0x0C` | 10 | Fixed lead, sent before a group of writes: `0c 0a 01 fe 01 fe 00 00 00 00` |
| `0x04` | 56 | DPI stages, stage colors and sensor options |
| `0x05` | 15 | Light, sleep timers and debounce |
| `0x06` | 9 | Polling rate |
| `0x08` | 59 | Buttons |
| `0x0B` | 8 | Firmware signature; byte 3 is `0x10` |
| `0xA0` | 8 | Read request and status |

Every report starts with `[id, length, 0x01]`. Reports `04`, `05` and `08` carry a 16-bit big-endian sum of the bytes
from offset 3 up to the checksum, at offsets 50, 11 and 57.

**Write:** send `0C`, then only the reports that changed. Wait 500 ms after each one over the receiver, 15 ms over the cable.
The mouse acknowledges each with the input report `03 10 50 00 <id>` (hardware).

**Read:** send `A0 <id> <length> 00 01 00 00 00`, wait 500 ms, poll `A0` until it starts with `A0 01`, then get the report.
Over the receiver the reply and its declared length are 2 bytes longer.

## Report 0x04: DPI and sensor

| Offset | Meaning |
|---|---|
| 3 | Lift-off distance: 0 = 1 mm, 1 = 2 mm |
| 4, 6, 7 | Ripple control, angle snapping, motion sync |
| 5 | Enabled stages, one bit each |
| 8–15, 16–23 | Low and high bytes of `DPI / 50 - 1` for 8 stages (the X3 uses 6) |
| 24 | Active stage, from 1. It follows the button on the mouse (hardware) |
| 25–48 | RGB color of each stage |

## Report 0x05: light, power and debounce

| Offset | Meaning |
|---|---|
| 3 | High nibble: light mode |
| 4 | High nibble: deep sleep minutes, high part. Low nibble: light speed, 1–5 |
| 5 | High nibble: deep sleep minutes, low part. Low nibble: brightness, 1–8 |
| 6–8 | RGB color for the static and breathing modes |
| 9 | Sleep time in half minutes |
| 10 | Debounce in units of 2 ms |

Light modes: 0 off, 1 static, 2 breathing, 3 neon, 4 color breathing, 5 static with the DPI stage color,
6 breathing with the DPI stage color.

The vendor app builds these fields but hides its light panel for the X3 (vendor). The LED does respond to them:
mode 5 was seen working (hardware). The vendor stores speed as `9 - slider`, so x3ctl treats 1 as the fastest;
the X11 notes describe the opposite order, and this has not been confirmed by eye.

### The LED does not reload stage colors by itself

In modes 5 and 6, writing a new stage color to report `04` stores it, but the LED keeps showing the old one (hardware).
Sending an unchanged `05`, or the full set of reports, does not help. Two things do:

- pressing the DPI button on the mouse;
- changing the light mode. x3ctl writes `04`, then `05` in static mode, then `05` in the wanted mode.

## Report 0x06: polling rate

Byte 3 is `1000 / Hz` (1, 2, 4 or 8) and byte 4 is `0xFF - byte 3`.

## Report 0x08: buttons

18 slots of 3 bytes from offset 3. The X3 uses slots 0 left, 1 right, 2 middle, 6 forward and 7 back.
The first byte is the action (see `ACTIONS` in `x3ctl.py`). A shortcut is `11 <modifiers> <HID key usage>`.

## Battery: input report 0x03

`03 10 40 <awake> <level>`, about every 2 seconds, only over the receiver (hardware).
`level` goes from 1 to 10, in steps of 10%. `awake` is 0 while the mouse sleeps (projects).
