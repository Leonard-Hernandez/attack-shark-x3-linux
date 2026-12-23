import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import x3ctl as x

# Packets captured from the vendor application (prodmutant/Attack-Shark-X3).
SENSOR = bytearray.fromhex(
    "04380101003f00000f1f2f3f7f070000000000000002000002ff000000ff000000ff"
    "ffff0000ffffff00ffff4000ffffff010e9a00000000")


def factory():
    slots = [2, 3, 4, 0x0D, 0x3C, 0x0F, 6, 5, 0x3C] + [1] * 7 + [0x0A, 0x09]
    buttons = bytearray([8, 59, 1]) + b"".join(bytes([s, 0, 0]) for s in slots) + b"\0\0"
    return {
        x.SENSOR: bytearray(SENSOR),
        x.POWER: x.seal(bytearray.fromhex("050f010003a80000ff01040000" "0000")),
        x.POLLING: bytearray.fromhex("06090101fe00000000"),
        x.BUTTONS: x.seal(buttons),
    }


class FakeMouse(x.Mouse):
    def __init__(self, wireless=False, ignore_writes=False):
        self.wireless, self.ignore_writes = wireless, ignore_writes
        self.memory = factory()
        self.memory[x.VERSION] = bytearray.fromhex("0b08011000000000")
        self.sent = []

    def _set(self, data):
        if data[0] != 0xA0:
            self.sent.append(bytes(data))
            if data[0] in self.memory and not self.ignore_writes:
                self.memory[data[0]] = bytearray(data)

    def _get(self, rid, size):
        if rid == 0xA0:
            return b"\xa0\x01" + bytes(6)
        frame = bytes(self.memory[rid]).ljust(size, b"\0")
        return bytes([rid, size]) + frame[2:]


class Encoding(unittest.TestCase):
    def test_captured_packet_is_valid_and_decodes(self):
        x.validate(SENSOR)
        self.assertEqual(x.get_dpi(SENSOR), [800, 1600, 2400, 3200, 6400, 26000])

    def test_stage_change_matches_vendor_capture(self):
        s = bytearray(SENSOR)
        s[3] = 0
        x.set_stage(s, 5)
        self.assertEqual(x.seal(s)[50:52].hex(), "0e9c")

    def test_dpi(self):
        s = bytearray(SENSOR)
        x.set_dpi(s, [400, 26000])
        self.assertEqual((x.get_dpi(s)[:2], s[5], s[24]), ([400, 26000], 3, 2))
        for bad in ([], [825], [0], [26050], [800] * 7):
            with self.assertRaises(x.X3Error):
                x.set_dpi(s, bad)
        with self.assertRaises(x.X3Error):
            x.set_stage(s, 3)

    def test_power_keeps_unrelated_nibbles(self):
        p = factory()[x.POWER]
        for minutes, high, low in ((1, 0x03, 0x18), (18, 0x13, 0x28), (60, 0x33, 0xC8)):
            x.set_deep_sleep(p, minutes)
            self.assertEqual((p[4], p[5]), (high, low))
        for call in ((x.set_debounce, 3), (x.set_sleep, 0.3), (x.set_deep_sleep, 61)):
            with self.assertRaises(x.X3Error):
                call[0](p, call[1])

    def test_light_shares_the_power_report(self):
        # Read from a real X3: static red, brightness 8, deep sleep 13 min.
        p = bytearray.fromhex("050f011003d8ff0000030201ef0000")
        x.validate(p)
        self.assertEqual(x.get_light(p), (1, 8, 3, b"\xff\0\0"))
        x.set_light(p, 5, 4, 5, x.parse_color("#00ff80"))
        self.assertEqual(p[3:9].hex(), "5001d400ff80")
        x.set_deep_sleep(p, 30)
        self.assertEqual(x.get_light(p), (5, 4, 5, b"\0\xff\x80"))
        for bad in ({"brightness": 9}, {"speed": 0}):
            with self.assertRaises(x.X3Error):
                x.set_light(p, **bad)
        with self.assertRaises(x.X3Error):
            x.parse_color("red")

    def test_battery(self):
        self.assertEqual(x.parse_battery(bytes.fromhex("031040010a")), (100, True))
        self.assertEqual(x.parse_battery(bytes.fromhex("0310400003")), (30, False))
        self.assertEqual(x.parse_battery(bytes.fromhex("0310400000")), (None, False))
        for other in ("0310500004", "0310"):
            self.assertIsNone(x.parse_battery(bytes.fromhex(other)))

    def test_actions(self):
        self.assertEqual(x.parse_action("key:ctrl+x").hex(), "11011b")
        self.assertEqual(x.parse_action("key:shift+super+s").hex(), "110a16")
        for name in list(x.ACTIONS) + ["key:ctrl+alt+f5"]:
            self.assertEqual(x.describe_action(x.parse_action(name)), name)
        for bad in ("nope", "key:", "key:foo+a"):
            with self.assertRaises(x.X3Error):
                x.parse_action(bad)

    def test_left_click_cannot_be_lost(self):
        b = factory()[x.BUTTONS]
        x.set_button(b, "left", "right")
        with self.assertRaises(x.X3Error):
            x.validate(x.seal(b))

    def test_backup_round_trip_and_corruption(self):
        self.assertEqual(x.load(x.dump(factory())), factory())
        broken = factory()
        broken[x.SENSOR][8] ^= 1
        for text in ("{}", "[]", "x", x.dump(broken)):
            with self.assertRaises(x.X3Error):
                x.load(text)


class Commands(unittest.TestCase):
    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        original = Path(self.dir.name) / "original.json"
        for patch in (mock.patch.object(x.time, "sleep"), mock.patch("builtins.print"),
                      mock.patch.object(x, "ORIGINAL", original)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_cli(self, mouse, *argv):
        with mock.patch.object(x, "find_device", return_value=("", mouse.wireless)), \
                mock.patch.object(x, "Mouse", return_value=mouse):
            x.run(x.build_parser().parse_args(argv))

    def test_only_the_changed_report_is_sent(self):
        for wireless in (False, True):
            mouse = FakeMouse(wireless)
            self.run_cli(mouse, "polling", "500")
            self.assertEqual(mouse.sent, [x.LEAD, bytes.fromhex("06090102fd00000000")])

    def test_led_reloads_the_stage_color_only_when_it_shows_it(self):
        # Verified on hardware: the LED reloads stage colors when the light mode changes.
        for mode, expected in (("static", [4]), ("static-dpi", [4, 5, 5]), ("breathing-dpi", [4, 5, 5])):
            mouse = FakeMouse()
            self.run_cli(mouse, "light", mode)
            before = mouse.memory[x.POWER]
            mouse.sent.clear()
            self.run_cli(mouse, "stage", "1")
            sent = [p for p in mouse.sent if p != x.LEAD]
            self.assertEqual([p[0] for p in sent], expected)
            self.assertEqual(mouse.memory[x.POWER], before)
            if len(sent) > 1:
                self.assertEqual((sent[1][3], sent[1][6:9]), (0x10, b"\xff\0\0"))
            mouse.sent.clear()
            self.run_cli(mouse, "dpi", "800", "1600", "2400", "3200", "6400", "20000")
            self.assertEqual([p[0] for p in mouse.sent], [0x0C, 4])

    def test_status_and_no_op_do_not_write(self):
        mouse = FakeMouse()
        self.run_cli(mouse, "status")
        self.run_cli(mouse, "polling", "1000")
        self.assertEqual(mouse.sent, [])

    def test_restore_returns_to_original(self):
        mouse = FakeMouse()
        self.run_cli(mouse, "button", "back", "key:ctrl+c")
        self.run_cli(mouse, "set", "--lod", "1", "--motion-sync", "on", "--debounce", "4")
        self.assertEqual((mouse.memory[x.SENSOR][3], mouse.memory[x.SENSOR][7]), (0, 1))
        self.run_cli(mouse, "restore", str(x.ORIGINAL))
        self.assertEqual({r: mouse.memory[r] for r in x.SETTINGS}, factory())

    def test_unapplied_write_is_reported(self):
        with self.assertRaises(x.X3Error):
            self.run_cli(FakeMouse(ignore_writes=True), "polling", "500")


if __name__ == "__main__":
    unittest.main()
