#!/usr/bin/env python3
"""Configure the Attack Shark X3 mouse (1d57:fa60 receiver, 1d57:fa61 cable).

Every change is a read-modify-write: the current report is read from the mouse,
only the requested bytes are patched, and the result is read back and compared.
"""
import argparse
import errno
import fcntl
import json
import os
import select
import sys
import time
from pathlib import Path

SENSOR, POWER, POLLING, BUTTONS, VERSION = 0x04, 0x05, 0x06, 0x08, 0x0B
LENGTH = {SENSOR: 56, POWER: 15, POLLING: 9, BUTTONS: 59, VERSION: 8}
CHECKSUM_AT = {SENSOR: 50, POWER: 11, BUTTONS: 57}
SETTINGS = (SENSOR, POWER, POLLING, BUTTONS)
LEAD = bytes.fromhex("0c0a01fe01fe00000000")
RATES = {1000: 1, 500: 2, 250: 4, 125: 8}
BUTTON_SLOTS = {"left": 0, "right": 1, "middle": 2, "forward": 6, "back": 7}
ACTIONS = {
    "off": 0x01, "left": 0x02, "right": 0x03, "middle": 0x04, "back": 0x05,
    "forward": 0x06, "double-click": 0x07, "fire": 0x08, "scroll-up": 0x09,
    "scroll-down": 0x0A, "dpi-cycle": 0x0D, "dpi-up": 0x0E, "dpi-down": 0x0F,
    "media-player": 0x15, "previous-track": 0x16, "next-track": 0x17,
    "play-pause": 0x18, "stop": 0x19, "mute": 0x1A, "volume-up": 0x1B,
    "volume-down": 0x1C, "calculator": 0x1D,
}
# Report 0x05 also carries the lighting, which the vendor app hides on the X3.
LIGHT_MODES = ("off", "static", "breathing", "neon", "color-breathing", "static-dpi", "breathing-dpi")
MODIFIERS = {"ctrl": 1, "shift": 2, "alt": 4, "super": 8}
KEYS = {chr(97 + i): 4 + i for i in range(26)}
KEYS.update({str((i + 1) % 10): 0x1E + i for i in range(10)})
KEYS.update({f"f{i + 1}": 0x3A + i for i in range(12)})
KEYS.update({
    "enter": 0x28, "esc": 0x29, "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
    "print": 0x46, "insert": 0x49, "home": 0x4A, "pageup": 0x4B, "delete": 0x4C,
    "end": 0x4D, "pagedown": 0x4E, "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
})
ORIGINAL = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "x3ctl/original.json"


class X3Error(Exception):
    pass


class AccessError(X3Error):
    pass


# --- Report encoding ---------------------------------------------------------

def checksum(report):
    at = CHECKSUM_AT[report[0]]
    return (sum(report[3:at]) & 0xFFFF).to_bytes(2, "big")


def seal(report):
    at = CHECKSUM_AT[report[0]]
    report[at:at + 2] = checksum(report)
    return report


def validate(report):
    """Reject anything that does not look like a known X3 report."""
    rid = report[0] if report else None
    if rid not in SETTINGS or len(report) != LENGTH[rid] or report[1:3] != bytes([LENGTH[rid], 1]):
        raise X3Error("unrecognized report header")
    if rid == POLLING:
        if report[3] not in RATES.values() or report[4] != 0xFF - report[3]:
            raise X3Error("invalid polling report")
        return
    at = CHECKSUM_AT[rid]
    if report[at:at + 2] != checksum(report):
        raise X3Error(f"bad checksum in report 0x{rid:02x}")
    if rid == SENSOR:
        active = report[24]
        if not 1 <= active <= 6 or report[5] & ~0x3F or not report[5] >> (active - 1) & 1:
            raise X3Error("unsupported DPI layout")
    if rid == BUTTONS and not any(report[3 + 3 * s] == ACTIONS["left"] for s in BUTTON_SLOTS.values()):
        raise X3Error("at least one button must stay assigned to left click")


def get_dpi(sensor):
    return [((sensor[16 + i] << 8 | sensor[8 + i]) + 1) * 50 for i in range(6)]


def set_dpi_value(sensor, index, dpi):
    if not 50 <= dpi <= 26000 or dpi % 50:
        raise X3Error("DPI must be 50-26000 in steps of 50")
    raw = dpi // 50 - 1
    sensor[8 + index], sensor[16 + index] = raw & 0xFF, raw >> 8


def set_dpi(sensor, stages, active=None):
    if not 1 <= len(stages) <= 6:
        raise X3Error("give between 1 and 6 DPI stages")
    for i, dpi in enumerate(stages):
        set_dpi_value(sensor, i, dpi)
    sensor[5] = (1 << len(stages)) - 1
    set_stage(sensor, min(sensor[24], len(stages)) if active is None else active)


def set_stage(sensor, active):
    if not 1 <= active <= 6 or not sensor[5] >> (active - 1) & 1:
        raise X3Error(f"DPI stage {active} is not enabled")
    sensor[24] = active


def stage_color(sensor):
    at = 25 + 3 * (sensor[24] - 1)
    return bytes(sensor[at:at + 3])


def set_polling(report, hz):
    report[3], report[4] = RATES[hz], 0xFF - RATES[hz]


def set_debounce(power, ms):
    if not 2 <= ms <= 50 or ms % 2:
        raise X3Error("debounce must be an even number from 2 to 50 ms")
    power[10] = ms // 2


def set_sleep(power, minutes):
    ticks = minutes * 2
    if not 1 <= ticks <= 60 or ticks != int(ticks):
        raise X3Error("sleep must be 0.5-30 minutes in steps of 0.5")
    power[9] = int(ticks)


def set_deep_sleep(power, minutes):
    if not 1 <= minutes <= 60:
        raise X3Error("deep sleep must be 1-60 minutes")
    # Split over two high nibbles; the low nibbles belong to other fields.
    power[4] = minutes & 0xF0 | power[4] & 0x0F
    power[5] = (minutes & 0x0F) << 4 | power[5] & 0x0F


def get_light(power):
    """Return (mode, brightness 1-8, speed 1-5, rgb)."""
    return power[3] >> 4, power[5] & 0x0F, 6 - (power[4] & 0x0F), bytes(power[6:9])


def set_light(power, mode=None, brightness=None, speed=None, rgb=None):
    if mode is not None:
        power[3] = mode << 4 | power[3] & 0x0F
    if brightness is not None:
        if not 1 <= brightness <= 8:
            raise X3Error("brightness must be 1-8")
        power[5] = power[5] & 0xF0 | brightness
    if speed is not None:
        if not 1 <= speed <= 5:
            raise X3Error("speed must be 1-5")
        # The vendor app stores the speed inverted: 1 is the fastest.
        power[4] = power[4] & 0xF0 | 6 - speed
    if rgb is not None:
        power[6:9] = rgb


def parse_color(text):
    try:
        rgb = bytes.fromhex(text.removeprefix("#"))
    except ValueError:
        rgb = b""
    if len(rgb) != 3:
        raise X3Error(f"invalid color '{text}' (example: ff8800)")
    return rgb


def light_mode_name(mode):
    return LIGHT_MODES[mode] if mode < len(LIGHT_MODES) else f"unknown ({mode})"


def parse_battery(data):
    """Decode the periodic `03 10 40 <awake> <level 1-10>` report into (percent, awake)."""
    if len(data) < 5 or data[:3] != b"\x03\x10\x40":
        return None
    return (data[4] * 10 if 1 <= data[4] <= 10 else None), bool(data[3])


def parse_action(text):
    text = text.lower()
    if text in ACTIONS:
        return bytes([ACTIONS[text], 0, 0])
    if not text.startswith("key:"):
        raise X3Error(f"unknown action '{text}' (see: x3ctl actions)")
    *mods, key = text[4:].split("+")
    if key not in KEYS or any(m not in MODIFIERS for m in mods):
        raise X3Error(f"unknown shortcut '{text}' (example: key:ctrl+shift+s)")
    return bytes([0x11, sum(MODIFIERS[m] for m in set(mods)), KEYS[key]])


def describe_action(raw):
    if raw[0] == 0x11:
        names = [n for n, bit in MODIFIERS.items() if raw[1] & bit]
        names.append(next((n for n, code in KEYS.items() if code == raw[2]), f"0x{raw[2]:02x}"))
        return "key:" + "+".join(names)
    if raw[1:] == b"\0\0":
        for name, code in ACTIONS.items():
            if code == raw[0]:
                return name
    return "raw " + raw.hex(" ")


def set_button(buttons, name, action):
    at = 3 + 3 * BUTTON_SLOTS[name]
    buttons[at:at + 3] = parse_action(action)


# --- Device access -----------------------------------------------------------

def find_device(sysfs=Path("/sys/class/hidraw")):
    """Return (path, wireless), preferring the cable when both are connected."""
    found = []
    for node in sorted(sysfs.glob("hidraw*")):
        try:
            uevent = (node / "device/uevent").read_text().upper()
            descriptor = (node / "device/report_descriptor").read_bytes()
        except OSError:
            continue
        # The configuration interface declares usage page 0x0B, usage 0x00.
        if bytes.fromhex("050b0900a101") not in descriptor:
            continue
        if "00001D57:0000FA61" in uevent:
            found.append((False, f"/dev/{node.name}"))
        elif "00001D57:0000FA60" in uevent:
            found.append((True, f"/dev/{node.name}"))
    if not found:
        raise X3Error("no Attack Shark X3 found")
    wireless, path = min(found)
    return path, wireless


class Mouse:
    def __init__(self, path, wireless):
        self.wireless = wireless
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError:
            raise AccessError(f"no permission to open {path}; install 70-x3ctl.rules") from None

    def close(self):
        os.close(self.fd)

    def _ioctl(self, number, buffer):
        return fcntl.ioctl(self.fd, 3 << 30 | len(buffer) << 16 | ord("H") << 8 | number, buffer, True)

    def _set(self, data):
        self._ioctl(0x06, bytearray(data))

    def _get(self, rid, size):
        buffer = bytearray(size)
        buffer[0] = rid
        return bytes(buffer[:self._ioctl(0x07, buffer)])

    def _set_retrying(self, data):
        """A SET right after a GET can stall. Only used for harmless packets."""
        for delay in (0.1, 0.5):
            try:
                return self._set(data)
            except OSError as error:
                if error.errno not in (errno.EPIPE, errno.ETIMEDOUT):
                    raise
                time.sleep(delay)
        self._set(data)

    def read(self, rid):
        """Ask for a report through the 0xA0 mailbox and wait until it is ready."""
        logical = LENGTH[rid]
        size = logical + (2 if self.wireless else 0)
        for _ in range(3):
            self._set_retrying(bytes([0xA0, rid, logical, 0, 1, 0, 0, 0]))
            time.sleep(0.5)
            for _ in range(10):
                try:
                    if self._get(0xA0, 8)[:2] == b"\xa0\x01":
                        frame = self._get(rid, size)
                        if len(frame) == size and frame[:3] == bytes([rid, size, 1]):
                            return bytearray([rid, logical]) + frame[2:logical]
                except OSError as error:
                    if error.errno not in (errno.EPIPE, errno.ETIMEDOUT):
                        raise
                time.sleep(0.1)
        raise X3Error(f"the mouse did not answer for report 0x{rid:02x}; move it to wake it and retry")

    def read_all(self):
        version = self.read(VERSION)
        if version[3] != 0x10:
            raise X3Error(f"unsupported firmware signature {version[3:5].hex()}")
        reports = {rid: self.read(rid) for rid in SETTINGS}
        for report in reports.values():
            validate(report)
        return reports

    def write(self, reports):
        for report in reports:
            validate(report)
        delay = 0.5 if self.wireless else 0.015
        self._set_retrying(LEAD)
        time.sleep(delay)
        for report in reports:
            self._set(report)
            time.sleep(delay)
        for report in reports:
            if self.read(report[0]) != report:
                raise X3Error(f"report 0x{report[0]:02x} was sent but the mouse reports other values")

    def battery(self, timeout=6):
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            if select.select([self.fd], [], [], left)[0]:
                status = parse_battery(os.read(self.fd, 64))
                if status and status[0]:
                    return status[0]
        return None


# --- Command line ------------------------------------------------------------

def dump(reports):
    return json.dumps({f"{rid:02x}": report.hex() for rid, report in reports.items()}, indent=2) + "\n"


def load(text):
    try:
        reports = {int(rid, 16): bytearray.fromhex(data) for rid, data in json.loads(text).items()}
    except (ValueError, AttributeError, TypeError):
        raise X3Error("not a valid x3ctl backup") from None
    if set(reports) != set(SETTINGS) or any(not r or r[0] != rid for rid, r in reports.items()):
        raise X3Error("not a valid x3ctl backup")
    for report in reports.values():
        validate(report)
    return reports


def show(reports, wireless):
    sensor, power, polling, buttons = (reports[rid] for rid in SETTINGS)
    onoff = lambda value: "on" if value else "off"
    print(f"Connection    {'2.4 GHz' if wireless else 'USB cable'}")
    print(f"Polling rate  {next(hz for hz, code in RATES.items() if code == polling[3])} Hz")
    stages = [f"{'*' if i + 1 == sensor[24] else ''}{i + 1}:{dpi}"
              for i, dpi in enumerate(get_dpi(sensor)) if sensor[5] >> i & 1]
    print(f"DPI stages    {'  '.join(stages)}  (* = active)")
    print(f"Lift-off      {2 if sensor[3] else 1} mm")
    print(f"Ripple        {onoff(sensor[4])}")
    print(f"Angle snap    {onoff(sensor[6])}")
    print(f"Motion sync   {onoff(sensor[7])}")
    print(f"Debounce      {power[10] * 2} ms")
    print(f"Sleep         {power[9] / 2:g} min")
    print(f"Deep sleep    {power[4] & 0xF0 | power[5] >> 4} min")
    mode, brightness, speed, rgb = get_light(power)
    print(f"Light         {light_mode_name(mode)}, brightness {brightness}, speed {speed}, color {rgb.hex()}")
    for name, slot in BUTTON_SLOTS.items():
        print(f"Button {name:8}{describe_action(bytes(buttons[3 + 3 * slot:6 + 3 * slot]))}")


def save(mouse, current, wanted):
    """Write only the reports that differ. Return True if something was sent."""
    if not ORIGINAL.exists():
        ORIGINAL.parent.mkdir(parents=True, exist_ok=True)
        ORIGINAL.write_text(dump(current))
    changed = [wanted[rid] for rid in SETTINGS if wanted[rid] != current[rid]]
    if changed:
        mouse.write(changed)
    color = stage_color(wanted[SENSOR])
    if get_light(wanted[POWER])[0] in (5, 6) and color != stage_color(current[SENSOR]):
        # The LED only reloads the stage color when the light mode changes, so
        # pass through a static light of that same color.
        static = bytearray(wanted[POWER])
        set_light(static, 1, rgb=color)
        mouse.write([seal(static)])
        time.sleep(1)
        mouse.write([wanted[POWER]])
    return bool(changed)


def apply_changes(reports, args):
    if args.command == "polling":
        set_polling(reports[POLLING], args.hz)
    elif args.command == "dpi":
        set_dpi(reports[SENSOR], args.stages, args.active)
    elif args.command == "stage":
        set_stage(reports[SENSOR], args.number)
    elif args.command == "button":
        set_button(reports[BUTTONS], args.name, args.action)
    elif args.command == "light":
        set_light(reports[POWER], None if args.mode is None else LIGHT_MODES.index(args.mode),
                  args.brightness, args.speed, None if args.color is None else parse_color(args.color))
    elif args.command == "set":
        sensor, power = reports[SENSOR], reports[POWER]
        if args.lod is not None:
            sensor[3] = args.lod - 1
        for at, value in ((4, args.ripple), (6, args.angle_snap), (7, args.motion_sync)):
            if value is not None:
                sensor[at] = value == "on"
        if args.debounce is not None:
            set_debounce(power, args.debounce)
        if args.sleep is not None:
            set_sleep(power, args.sleep)
        if args.deep_sleep is not None:
            set_deep_sleep(power, args.deep_sleep)
    for rid in CHECKSUM_AT:
        seal(reports[rid])


def build_parser():
    parser = argparse.ArgumentParser(prog="x3ctl", description="Configure the Attack Shark X3 mouse.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="show the settings stored in the mouse")
    sub.add_parser("battery", help="show the battery level (2.4 GHz only)")
    sub.add_parser("actions", help="list button actions")
    p = sub.add_parser("polling", help="set the polling rate")
    p.add_argument("hz", type=int, choices=sorted(RATES))
    p = sub.add_parser("dpi", help="set the DPI stages (1 to 6 values)")
    p.add_argument("stages", type=int, nargs="+")
    p.add_argument("--active", type=int, help="stage to select")
    p = sub.add_parser("stage", help="select a DPI stage")
    p.add_argument("number", type=int)
    p = sub.add_parser("button", help="assign a button")
    p.add_argument("name", choices=BUTTON_SLOTS)
    p.add_argument("action", help="an action name or key:ctrl+c")
    p = sub.add_parser("light", help="change the LED")
    p.add_argument("mode", choices=LIGHT_MODES, nargs="?")
    p.add_argument("--color", help="hex color for static and breathing, such as ff8800")
    p.add_argument("--brightness", type=int, help="1-8")
    p.add_argument("--speed", type=int, help="1-5")
    p = sub.add_parser("set", help="change sensor and power options")
    p.add_argument("--lod", type=int, choices=(1, 2), help="lift-off distance in mm")
    for flag in ("--ripple", "--angle-snap", "--motion-sync"):
        p.add_argument(flag, choices=("on", "off"))
    p.add_argument("--debounce", type=int, help="2-50 ms, even")
    p.add_argument("--sleep", type=float, help="0.5-30 minutes")
    p.add_argument("--deep-sleep", type=int, help="1-60 minutes")
    p = sub.add_parser("backup", help="save the mouse settings to a new file")
    p.add_argument("file", type=Path)
    p = sub.add_parser("restore", help=f"write a backup (default: {ORIGINAL})")
    p.add_argument("file", type=Path, nargs="?", default=ORIGINAL)
    return parser


def run(args):
    if args.command == "actions":
        print("\n".join(ACTIONS))
        print("key:[ctrl+][shift+][alt+][super+]KEY, with KEY one of:\n  " + " ".join(KEYS))
        return
    wanted = load(args.file.read_text()) if args.command == "restore" else None
    path, wireless = find_device()
    mouse = Mouse(path, wireless)
    if args.command == "battery":
        level = mouse.battery() if wireless else None
        print(f"{level}%" if level else "not reported" + ("" if wireless else " over the USB cable"))
        return
    current = mouse.read_all()
    if args.command == "backup":
        with args.file.open("x") as file:
            file.write(dump(current))
        return
    if args.command != "status":
        if wanted is None:
            wanted = {rid: bytearray(report) for rid, report in current.items()}
            apply_changes(wanted, args)
        save(mouse, current, wanted)
        current = wanted
    show(current, wireless)


def main():
    try:
        run(build_parser().parse_args())
    except (X3Error, OSError) as error:
        sys.exit(f"x3ctl: {error}")


if __name__ == "__main__":
    main()
