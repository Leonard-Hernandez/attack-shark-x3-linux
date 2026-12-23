# Instructions for AI agents

Use this repository when someone wants to configure an **Attack Shark X3** mouse (`1d57:fa60` or `1d57:fa61`) on Linux:
DPI, polling rate, RGB light, buttons, debounce, sleep timers or battery level.
Do not use it for other mice, for Bluetooth, or to create macros.

## Use it for a user

1. Confirm the device: `lsusb -d 1d57:` must show `fa60` (receiver) or `fa61` (cable).
2. Clone to a permanent folder; the installed commands are links to it.
3. Run `./install.sh --no-udev`. It needs no root.
4. Device access needs root once. Show the user this command and let them run or approve it: `./install.sh`
5. Verify with `x3ctl status`. It is read-only.
6. Save a restore point before the first change: `x3ctl backup <new-file>.json`
7. Make the change with one command from the README table, then report the settings it prints.

No install is needed for a quick check: `python3 x3ctl.py status` works from the clone.

## Behavior to rely on

| Topic | Fact |
|---|---|
| Exit code | `0` on success. `1` on failure, with `x3ctl: <reason>` on stderr. `2` for bad arguments |
| Write commands | Read, patch, write, read back. Success means the mouse stores the new values |
| Repeated command | Writes nothing if the mouse already has those values |
| Duration | Usually 2 to 15 seconds over the receiver. Do not run two commands at once |
| Undo | `x3ctl restore` returns to the settings saved before the first change |
| Asleep mouse | Reads fail with `the mouse did not answer`. Ask the user to move it, then retry |
| LED | The mouse cannot report what the LED shows. Ask the user to look |

Run `x3ctl <command> --help` for exact values and `x3ctl actions` for button actions and key names.

## Change the code

| File | Role |
|---|---|
| `x3ctl.py` | Protocol, device access and command line. Standard library only |
| `x3ctl_gui.py`, `style.css` | GTK 4 app. Reuses `x3ctl.py` for all device work |
| `x3ctl_i18n.py` | Spanish and English texts. Add both for every new text |
| `docs/PROTOCOL.md` | What each byte means and how it was verified |

```sh
python3 -m unittest test_x3ctl      # no hardware or display needed
python3 -m unittest                 # adds the app tests; needs GTK and a display
```

Rules:

- Never send a report that did not start as a copy of one read from the mouse. Unknown bytes must be kept.
- Call `seal()` after editing and let `validate()` run before every write.
- Tests use a simulated mouse. Say so, and do not claim hardware results without a real device.
- Do not add vendor binaries or resources.
