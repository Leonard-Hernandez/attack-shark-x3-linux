"""Drives the real window against a simulated mouse. Needs a display."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import x3ctl as x
import x3ctl_gui as gui
from gi.repository import Adw, GLib, Gtk
from test_x3ctl import FakeMouse, factory


@unittest.skipUnless(Gtk.init_check(), "no display")
class Gui(unittest.TestCase):
    def setUp(self):
        self.dir = TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.mouse = FakeMouse()
        self.mouse.close = lambda: None
        for patch in (mock.patch.object(x.time, "sleep"),
                      mock.patch.object(x, "ORIGINAL", Path(self.dir.name) / "original.json"),
                      mock.patch.object(gui, "CONFIG", Path(self.dir.name) / "config.json"),
                      mock.patch.object(gui, "load_language", return_value="en"),
                      mock.patch.object(x, "find_device", return_value=("", False)),
                      mock.patch.object(x, "Mouse", side_effect=lambda *_: self.mouse)):
            patch.start()
            self.addCleanup(patch.stop)
        Adw.init()
        self.window = gui.Window(None)
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.window.on_close)
        self.settle()

    def settle(self):
        while self.window.busy or GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(True)

    def apply(self):
        self.window.apply()
        self.settle()

    def test_unchanged_form_is_lossless_and_writes_nothing(self):
        self.assertEqual(self.window.collect(), factory())
        self.apply()
        self.assertEqual(self.mouse.sent, [])

    def test_edit_then_load_original(self):
        w = self.window
        w.stages[0][0].set_value(400)
        w.stages[5][3].set_active(False)
        w.stages[0][1].set_active(True)
        w.polling.set_selected(gui.RATES.index(500))
        w.toggles[7].set_active(True)
        w.buttons["back"].choice.set_selected(len(x.ACTIONS))
        w.buttons["back"].entry.set_text("ctrl+c")
        self.apply()
        m = self.mouse.memory
        self.assertEqual((x.get_dpi(m[4])[0], m[4][5], m[4][24], m[4][7]), (400, 0x1F, 1, 1))
        self.assertEqual((m[6][3], bytes(m[8][24:27]).hex()), (2, "110106"))
        self.assertNotIn(5, [p[0] for p in self.mouse.sent])
        w.load_original()
        self.apply()
        self.assertEqual({r: m[r] for r in x.SETTINGS}, factory())

    def test_light_and_unknown_mode(self):
        w, power = self.window, self.mouse.memory
        w.light_mode.set_selected(5)
        w.light_color.set_rgba(gui.to_rgba(b"\1\2\3"))
        self.apply()
        self.assertEqual((power[5][3], bytes(power[5][6:9])), (0x50, b"\1\2\3"))
        power[5][3] = 0x90
        x.seal(power[5])
        w.reload()
        self.settle()
        self.assertEqual(w.collect()[5], power[5])

    def test_battery_follows_the_receiver(self):
        read, write = os.pipe()
        self.addCleanup(os.close, write)
        os.set_blocking(read, False)
        self.mouse.fd, self.mouse.wireless = read, True
        w = self.window
        with mock.patch.object(x, "find_device", return_value=("usb2", True)):
            w.stages[0][0].set_value(450)
            w.tick()  # The device changed: read again, keep the pending edit.
            self.settle()
            self.assertEqual((w.device, w.stages[0][0].get_value()), (("usb2", True), 450))
            for report, label, condition, state in (
                    ("0310400108", "80%", "Good", "Awake"), ("0310400102", "20%", "Low", "Awake"),
                    ("0310400000", "20%", "Low", "Asleep"), ("0310400101", "10%", "Critical", "Awake")):
                os.write(write, bytes.fromhex(report))
                w.tick()
                self.assertEqual([w.level_label.get_label(), w.details["condition"].get_label(),
                                  w.details["state"].get_label()], [label, condition, state])
            w.reported_at -= 60
            w.tick()
            self.assertEqual(w.details["state"].get_label(), "Asleep")
        with mock.patch.object(x, "find_device", side_effect=x.X3Error("no Attack Shark X3 found")):
            w.tick()
        self.assertEqual((w.device, w.connection.get_label()), (None, "Disconnected"))
        os.close(read)

    def test_language_switch_keeps_edits(self):
        w = self.window
        w.light_mode.set_selected(3)
        w.buttons["back"].choice.set_selected(len(x.ACTIONS))
        w.buttons["back"].entry.set_text("ctrl+c")
        wanted = w.collect()
        w.set_language("es")
        self.assertEqual(w.apply_button.get_label(), "Aplicar")
        self.assertEqual(w.light_mode.get_selected_item().get_string(), "Neón")
        self.assertEqual(w.collect(), wanted)
        self.assertIn('"es"', gui.CONFIG.read_text())

    def test_every_action_and_error_is_translated(self):
        for name in x.ACTIONS:
            gui.text("es", f"a_{name}")
        self.assertIn("nivel activo (3)", gui.error_text("es", "DPI stage 3 is not enabled"))
        self.assertIn("«foo»", gui.error_text("es", "unknown shortcut 'foo' (example: key:ctrl+shift+s)"))

    def test_invalid_form_is_not_sent(self):
        self.window.stages[1][3].set_active(False)  # the active stage
        self.apply()
        self.window.fill(factory())
        self.window.buttons["left"].choice.set_selected(0)
        self.apply()
        self.assertEqual(self.mouse.sent, [])

    def test_macro_assignment_is_kept(self):
        buttons = self.mouse.memory[x.BUTTONS]
        buttons[24:27] = b"\x12\0\x08"
        x.seal(buttons)
        self.window.reload()
        self.settle()
        self.assertEqual(self.window.collect()[x.BUTTONS], buttons)

    def test_missing_permission_offers_access(self):
        with mock.patch.object(x, "Mouse", side_effect=x.AccessError("denied")):
            self.window.reload()
            self.settle()
        self.assertTrue(self.window.banner.get_revealed())
        self.assertEqual(self.window.banner.get_button_label(), "Grant access")


if __name__ == "__main__":
    unittest.main()
