# Attack Shark X3 on Linux: x3ctl

Configure the **Attack Shark X3** gaming mouse on Linux without Windows, Wine or the vendor driver.
Set DPI, polling rate, RGB light, buttons and power options, and see the battery level, from a command line or a desktop app.
Settings are stored in the mouse itself.

> **Note:** this project was made to test Claude Opus 5.6. The model did the reverse engineering, code, tests and docs, working with the owner of the mouse, who checked the LED and the app on a real mouse.

![Battery page](docs/battery.png)

*Screenshots use a simulated mouse.*

## Is this your mouse?

```sh
lsusb -d 1d57:
```

| USB ID | Connection | Status |
|---|---|---|
| `1d57:fa60` | 2.4 GHz receiver | Tested on real hardware |
| `1d57:fa61` | USB cable | Implemented, tested only against a simulated mouse |
| Bluetooth | | Not supported |

Other mice share these IDs. x3ctl checks the firmware signature, layout and checksums, and stops before writing if they do not match an X3.

## Quick path

```sh
git clone https://github.com/Leonard-Hernandez/attack-shark-x3-linux
cd attack-shark-x3-linux
./install.sh        # uses sudo only for the udev rule
x3ctl status        # read-only: prints the settings stored in the mouse
```

Keep the cloned folder: the installed commands link to it. If `x3ctl` is not found, add `~/.local/bin` to your `PATH`.

**Requirements:** Linux and Python 3.10 or newer. The command line has no other dependencies.
The desktop app also needs GTK 4, libadwaita 1.6+, Pango 1.56+ and PyGObject
(Arch: `sudo pacman -S gtk4 libadwaita python-gobject`).

## Command line

| Goal | Command |
|---|---|
| Show all settings | `x3ctl status` |
| Battery level (receiver only) | `x3ctl battery` |
| Set DPI stages and the active one | `x3ctl dpi 800 1600 3200 --active 1` |
| Select a DPI stage | `x3ctl stage 2` |
| Polling rate: 125, 250, 500 or 1000 | `x3ctl polling 1000` |
| Static light | `x3ctl light static --color ff8800 --brightness 8` |
| Light that follows the DPI stage color | `x3ctl light static-dpi` |
| Turn the light off | `x3ctl light off` |
| Remap a button | `x3ctl button back key:ctrl+c` |
| List button actions | `x3ctl actions` |
| Sensor and power options | `x3ctl set --lod 1 --motion-sync on --debounce 4 --sleep 5` |
| Save the settings to a file | `x3ctl backup my-x3.json` |
| Go back to a backup | `x3ctl restore my-x3.json` |
| Undo everything x3ctl changed | `x3ctl restore` |

## Desktop app

Open **Attack Shark X3** from your launcher, or run `x3ctl-gui`. It is available in Spanish and English, follows the battery live, and writes to the mouse only when you press **Apply**.

![DPI page](docs/dpi.png)

## Safety

- Every change reads the mouse first, edits only the requested values, and reads them back to verify.
- The first change saves your original settings to `~/.local/state/x3ctl/original.json`.
- A button layout without a left click is rejected.
- x3ctl never touches the firmware and never uses the network.

## Troubleshooting

| Message or symptom | What to do |
|---|---|
| `no permission to open /dev/hidrawN` | Run `./install.sh`, or press **Grant access** in the app |
| `no Attack Shark X3 found` | Check `lsusb -d 1d57:`, then reconnect the receiver or cable |
| `the mouse did not answer` | Move the mouse to wake it and retry |
| Stage colors do not show | They stay on only in the `static-dpi` and `breathing-dpi` light modes |
| No battery level | The mouse does not report it over the cable |

## Limits

- No macros. A button that already has one keeps it.
- No per-stage colors from the command line; use the app.
- The battery level comes in steps of 10%. The mouse does not report wear, cycles or voltage.

## More

- [AGENTS.md](AGENTS.md): instructions for AI agents that use or change this repository.
- [docs/PROTOCOL.md](docs/PROTOCOL.md): the USB HID protocol, including the light fields and the LED reload quirk.

To uninstall, delete `~/.local/bin/x3ctl`, `~/.local/bin/x3ctl-gui`, `~/.local/share/applications/io.github.x3ctl.desktop` and `/etc/udev/rules.d/70-x3ctl.rules`.

## En español

Configura el mouse **Attack Shark X3** en Linux, sin Windows ni Wine: DPI, tasa de sondeo, luz RGB, botones, ahorro de energía y nivel de batería. Clona el repositorio, ejecuta `./install.sh` y abre **Attack Shark X3**. La app está en español e inglés.

**Nota:** este proyecto se hizo para probar Claude Opus 5.6.

## Credits

The protocol was checked against the vendor application and two independent MIT projects:
[prodmutant/Attack-Shark-X3](https://github.com/prodmutant/Attack-Shark-X3) and
[enthonyaraujo/attack-shark-x3-linux](https://github.com/enthonyaraujo/attack-shark-x3-linux), a Rust app that also supports macros.
The light fields match the notes in [HarukaYamamoto0/attack-shark-x11-driver](https://github.com/HarukaYamamoto0/attack-shark-x11-driver).

Unofficial project, not affiliated with Attack Shark. It contains no vendor code or files.
Code under the [MIT license](LICENSE); the fonts in `fonts/` are under the SIL Open Font License.
