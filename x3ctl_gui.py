#!/usr/bin/python3
"""Graphical interface for x3ctl, in the Synapco visual style."""
import json
import math
import os
import subprocess
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, GLib, Gtk, PangoCairo  # noqa: E402

import x3ctl as x  # noqa: E402
from x3ctl_i18n import LANGUAGES, error_text, text  # noqa: E402

HERE = Path(__file__).resolve().parent
GITHUB = "https://github.com/Leonard-Hernandez"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "x3ctl/config.json"
GRANT = """set -e
install -Dm644 "$1" /etc/udev/rules.d/70-x3ctl.rules
udevadm control --reload-rules
udevadm trigger --subsystem-match=hidraw --action=add
udevadm settle --timeout=5"""
RATES = sorted(x.RATES)
MODES = range(len(x.LIGHT_MODES))
PAGES = ("battery", "dpi", "light", "performance", "buttons")
STALE_AFTER = 10  # The receiver reports every two seconds.


def load_style():
    fonts = PangoCairo.FontMap.get_default()
    for font in (HERE / "fonts").glob("*.ttf"):
        fonts.add_font_file(str(font))
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    css = Gtk.CssProvider()
    css.load_from_path(str(HERE / "style.css"))
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)


def load_language():
    try:
        language = json.loads(CONFIG.read_text())["language"]
        if language in LANGUAGES:
            return language
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return "es"


def save_language(language):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"language": language}) + "\n")


def spin_row(low, high, step, digits=0):
    row = Adw.SpinRow.new_with_range(low, high, step)
    row.set_digits(digits)
    row.set_snap_to_ticks(True)
    return row


def color_button():
    return Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), valign=Gtk.Align.CENTER)


def to_rgba(rgb):
    rgba = Gdk.RGBA()
    rgba.parse("rgb({},{},{})".format(*rgb))
    return rgba


def to_bytes(rgba):
    return bytes(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue))


def set_names(choice, names):
    """Replace the items of a DropDown or ComboRow, keeping the selected position."""
    selected = choice.get_selected()
    choice.set_model(Gtk.StringList.new(names))
    if selected < len(names):
        choice.set_selected(selected)


def battery_condition(level):
    """Return (text key, pill style) for a percentage."""
    if level is None:
        return "unknown", None
    if level <= 10:
        return "critical", "critical"
    if level <= 20:
        return "low", "warn"
    return ("medium", None) if level <= 40 else ("good", "ok")


class SignalField(Gtk.DrawingArea):
    """Synapco's dot lattice: leans toward the pointer, a click sends one ring."""

    GAP, REACH, SPEED, BAND, LIFE = 24, 220, 360, 22, 1.4

    def __init__(self):
        super().__init__(can_target=False)
        self.pointer = None
        self.rings = []
        self.ticking = False
        self.set_draw_func(self.draw)

    def animated(self):
        return self.get_settings().get_property("gtk-enable-animations")

    def move(self, point):
        self.pointer = point
        self.queue_draw()

    def ring(self, px, py):
        if not self.animated():
            return
        self.rings.append((px, py, time.monotonic()))
        if not self.ticking:
            self.ticking = True
            self.add_tick_callback(self.tick)

    def tick(self, *_):
        now = time.monotonic()
        self.rings = [r for r in self.rings if now - r[2] < self.LIFE]
        self.queue_draw()
        self.ticking = bool(self.rings)
        return self.ticking

    def draw(self, _area, cr, width, height):
        now = time.monotonic()
        for gy in range(self.GAP // 2, height, self.GAP):
            for gx in range(self.GAP // 2, width, self.GAP):
                alpha, radius, ox, oy = 0.06, 0.85, 0, 0
                if self.pointer:
                    dx, dy = gx - self.pointer[0], gy - self.pointer[1]
                    distance = math.hypot(dx, dy)
                    if distance < self.REACH:
                        k = (1 - distance / self.REACH) ** 2
                        alpha, radius = alpha + 0.26 * k, radius + 0.7 * k
                        ox, oy = -dx * k * 0.06, -dy * k * 0.06
                for rx, ry, start in self.rings:
                    age = now - start
                    band = abs(math.hypot(gx - rx, gy - ry) - age * self.SPEED)
                    if band < self.BAND:
                        q = (1 - band / self.BAND) * max(0, 1 - age / self.LIFE)
                        alpha, radius = alpha + 0.25 * q, radius + 0.6 * q
                cr.set_source_rgba(0.608, 0.627, 1, min(alpha, 0.5))
                cr.arc(gx + ox, gy + oy, radius, 0, math.tau)
                cr.fill()


class ButtonRow(Adw.ActionRow):
    """One mouse button: an action list plus an entry for shortcuts."""

    def __init__(self):
        super().__init__()
        self.actions = list(x.ACTIONS)
        self.unknown = None
        self.entry = Gtk.Entry(placeholder_text="ctrl+shift+s", valign=Gtk.Align.CENTER, visible=False)
        self.choice = Gtk.DropDown(valign=Gtk.Align.CENTER)
        self.choice.connect("notify::selected", self.on_selected)
        self.add_suffix(self.entry)
        self.add_suffix(self.choice)

    def on_selected(self, *_):
        self.entry.set_visible(self.choice.get_selected() == len(self.actions))

    def translate(self, t):
        names = [t(f"a_{action}") for action in self.actions] + [t("shortcut")]
        if self.unknown:
            names.append(t("keep", self.unknown.hex(" ")))
        set_names(self.choice, names)

    def load(self, raw, t):
        """Unknown actions (such as macros) get their own item, so they are kept."""
        name = x.describe_action(raw)
        shortcut = name.startswith("key:") and "0x" not in name
        self.unknown = None if shortcut or name in self.actions else raw
        self.translate(t)
        self.entry.set_text(name[4:] if shortcut else "")
        self.choice.set_selected(
            len(self.actions) + 1 if self.unknown else
            len(self.actions) if shortcut else self.actions.index(name))
        self.on_selected()

    def value(self):
        selected = self.choice.get_selected()
        if selected < len(self.actions):
            return x.parse_action(self.actions[selected])
        if selected == len(self.actions):
            return x.parse_action("key:" + self.entry.get_text().replace(" ", ""))
        return self.unknown


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Attack Shark X3", default_width=940, default_height=760)
        self.language = load_language()
        self.translations = []
        self.reports = None
        self.wireless = None
        self.device = None
        self.busy = False
        self.monitor = None
        self.battery = None  # (percent, awake)
        self.reported_at = None
        self.retry_at = 0
        self.failure = None
        self.banner_action = self.reload
        self.build()
        self.retranslate()
        self.reload()
        self.timer = GLib.timeout_add(1000, self.tick)
        self.connect("close-request", self.on_close)

    def on_close(self, *_):
        GLib.source_remove(self.timer)
        self.stop_monitor()
        return False

    # --- Language ---

    def t(self, key, *args):
        return text(self.language, key, *args)

    def tr(self, setter, key, *args):
        """Remember a text so it can be set again when the language changes."""
        self.translations.append((setter, key, args))

    def retranslate(self):
        for setter, key, args in self.translations:
            setter(self.t(key, *args))
        extra = [] if self.light_mode.get_selected() < len(MODES) or not self.reports else [
            self.t("keep", x.get_light(self.reports[x.POWER])[0])]
        set_names(self.light_mode, [self.t(f"mode{i}") for i in MODES] + extra)
        for row in self.buttons.values():
            row.translate(self.t)
        self.show_failure()
        self.show_findings()
        self.show_battery()

    def set_language(self, language):
        if language != self.language:
            self.language = language
            save_language(language)
            self.retranslate()

    # --- Layout ---

    def build(self):
        self.apply_button = Gtk.Button(css_classes=["primary"], valign=Gtk.Align.CENTER)
        self.tr(self.apply_button.set_label, "apply")
        self.apply_button.connect("clicked", lambda *_: self.apply())
        self.reload_button = Gtk.Button(icon_name="view-refresh-symbolic", valign=Gtk.Align.CENTER)
        self.tr(self.reload_button.set_tooltip_text, "reload")
        self.reload_button.connect("clicked", lambda *_: self.reload())
        self.spinner = Adw.Spinner(visible=False)
        self.connection = Gtk.Label(css_classes=["finding"])
        self.battery_pill = Gtk.Label(css_classes=["pill"], valign=Gtk.Align.CENTER)
        header = Adw.HeaderBar(show_title=False)
        header.pack_start(self.connection)
        header.pack_start(self.battery_pill)
        header.pack_start(self.spinner)
        header.pack_end(self.apply_button)
        header.pack_end(self.reload_button)

        self.banner = Adw.Banner()
        self.banner.connect("button-clicked", lambda *_: self.banner_action())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, hexpand=True, vexpand=True)
        self.findings = {}
        self.pages = []
        for name in PAGES:
            self.stack.add_named(self.build_page(name, getattr(self, f"{name}_groups")()), name)

        self.field = SignalField()
        overlay = Gtk.Overlay(child=self.field, hexpand=True, vexpand=True)
        overlay.add_overlay(self.stack)
        motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        motion.connect("motion", lambda _c, px, py: self.field.move((px, py)))
        motion.connect("leave", lambda _c: self.field.move(None))
        overlay.add_controller(motion)
        click = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", lambda _g, _n, px, py: self.field.ring(px, py))
        overlay.add_controller(click)

        body = Gtk.Box()
        body.append(self.build_sidebar())
        body.append(overlay)
        self.toasts = Adw.ToastOverlay(child=body)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        self.set_content(view)

    def build_sidebar(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["sidebar"], width_request=220, hexpand=False)
        side.append(Gtk.Label(label="Attack Shark X3", xalign=0, css_classes=["wordmark"]))
        nav = Gtk.ListBox(css_classes=["nav"])
        for name in PAGES:
            label = Gtk.Label(xalign=0)
            self.tr(label.set_label, name)
            nav.append(Gtk.ListBoxRow(child=label))
        nav.connect("row-selected", lambda _l, row: row and self.stack.set_visible_child_name(PAGES[row.get_index()]))
        nav.select_row(nav.get_row_at_index(0))
        self.nav = nav
        side.append(nav)
        side.append(Gtk.Box(vexpand=True))

        self.original_button = Gtk.Button(css_classes=["ghost"], child=Gtk.Label(xalign=0))
        self.tr(self.original_button.get_child().set_label, "original")
        self.tr(self.original_button.set_tooltip_text, "original_tip")
        self.original_button.connect("clicked", lambda *_: self.load_original())
        side.append(self.original_button)

        languages = Gtk.Box(spacing=4, margin_top=8, margin_bottom=8)
        first = None
        for code, name in LANGUAGES.items():
            button = Gtk.ToggleButton(label=name, css_classes=["ghost"], active=code == self.language, hexpand=True)
            button.connect("toggled", lambda b, c: b.get_active() and self.set_language(c), code)
            if first:
                button.set_group(first)
            first = first or button
            languages.append(button)
        side.append(languages)

        author = Gtk.Label(xalign=0, css_classes=["faint"], margin_start=12)
        self.tr(author.set_label, "made_by")
        side.append(author)
        side.append(Gtk.LinkButton(uri=GITHUB, label="github.com/Leonard-Hernandez",
                                   css_classes=["link"], halign=Gtk.Align.START))
        return side

    def build_page(self, name, groups):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22,
                      margin_top=28, margin_bottom=28, margin_start=28, margin_end=28)
        heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        title = Gtk.Label(xalign=0, css_classes=["title-1"])
        self.tr(title.set_label, name)
        finding = Gtk.Label(xalign=0, wrap=True, css_classes=["finding"])
        self.findings[name] = finding
        heading.append(title)
        heading.append(finding)
        box.append(heading)
        settings = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        for group in groups:
            (settings if isinstance(group, Adw.PreferencesGroup) else box).append(group)
        box.append(settings)
        self.pages.append(settings)
        return Gtk.ScrolledWindow(child=Adw.Clamp(child=box, maximum_size=760),
                                  hscrollbar_policy=Gtk.PolicyType.NEVER)

    def group(self, title, rows, note=None):
        group = Adw.PreferencesGroup()
        self.tr(group.set_title, title)
        if note:
            self.tr(group.set_description, note)
        for row, key in rows:
            if key:
                self.tr(row.set_title, key)
            group.add(row)
        return group

    def battery_groups(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, css_classes=["panel"])
        top = Gtk.Box(spacing=12)
        self.level_label = Gtk.Label(xalign=0, css_classes=["figure-lead"])
        self.condition_pill = Gtk.Label(css_classes=["pill"], valign=Gtk.Align.CENTER)
        top.append(self.level_label)
        top.append(self.condition_pill)
        panel.append(top)
        self.level_bar = Gtk.LevelBar(mode=Gtk.LevelBarMode.DISCRETE, min_value=0, max_value=10)
        for offset in ("low", "high", "full"):
            self.level_bar.remove_offset_value(offset)
        panel.append(self.level_bar)
        self.details = {}
        for key in ("condition", "state", "connection", "last_report"):
            line = Gtk.Box()
            name = Gtk.Label(xalign=0, hexpand=True, css_classes=["finding"])
            self.tr(name.set_label, key)
            value = Gtk.Label(xalign=1, css_classes=["figure"] if key == "last_report" else [])
            self.details[key] = value
            line.append(name)
            line.append(value)
            panel.append(line)
        note = Gtk.Label(xalign=0, wrap=True, css_classes=["note"])
        self.tr(note.set_label, "battery_note")
        panel.append(note)
        self.sleep = spin_row(0.5, 30, 0.5, 1)
        self.deep_sleep = spin_row(1, 60, 1)
        return panel, self.group("saving", [(self.sleep, "sleep"), (self.deep_sleep, "deep_sleep")])

    def dpi_groups(self):
        self.stages = []
        group = self.group("stages", [], "stages_note")
        for i in range(6):
            row = spin_row(50, 26000, 50)
            self.tr(row.set_title, "stage", i + 1)
            active = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            self.tr(active.set_tooltip_text, "active_tip")
            if self.stages:
                active.set_group(self.stages[0][1])
            color = color_button()
            self.tr(color.set_tooltip_text, "color_tip")
            enabled = Gtk.Switch(valign=Gtk.Align.CENTER)
            self.tr(enabled.set_tooltip_text, "cycle_tip")
            row.add_prefix(active)
            row.add_suffix(color)
            row.add_suffix(enabled)
            group.add(row)
            self.stages.append((row, active, color, enabled))
        return (group,)

    def light_groups(self):
        self.light_mode = Adw.ComboRow()
        self.light_mode.connect("notify::selected", self.on_light_mode)
        self.light_color = color_button()
        self.light_color_row = Adw.ActionRow()
        self.light_color_row.add_suffix(self.light_color)
        self.brightness = spin_row(1, 8, 1)
        self.light_speed = spin_row(1, 5, 1)
        return (self.group("light", [(self.light_mode, "mode"), (self.light_color_row, "color"),
                                     (self.brightness, "brightness"), (self.light_speed, "speed")], "light_note"),)

    def on_light_mode(self, *_):
        mode = self.light_mode.get_selected()
        self.light_color_row.set_sensitive(mode in (1, 2))
        self.brightness.set_sensitive(mode != 0)
        self.light_speed.set_sensitive(mode in (2, 3, 4, 6))

    def performance_groups(self):
        self.polling = Adw.ComboRow(model=Gtk.StringList.new([f"{hz} Hz" for hz in RATES]))
        self.lod = Adw.ComboRow(model=Gtk.StringList.new(["1 mm", "2 mm"]))
        self.toggles = {7: Adw.SwitchRow(), 4: Adw.SwitchRow(), 6: Adw.SwitchRow()}
        self.debounce = spin_row(2, 50, 2)
        return (self.group("response", [(self.polling, "polling"), (self.debounce, "debounce")]),
                self.group("sensor", [(self.lod, "lod"), (self.toggles[7], "motion_sync"),
                                      (self.toggles[4], "ripple"), (self.toggles[6], "angle_snap")]))

    def buttons_groups(self):
        self.buttons = {name: ButtonRow() for name in x.BUTTON_SLOTS}
        return (self.group("assignments", [(row, f"b_{name}") for name, row in self.buttons.items()],
                           "shortcut_note"),)

    # --- Form <-> reports ---

    def fill(self, reports):
        sensor, power, polling, buttons = (reports[rid] for rid in x.SETTINGS)
        for i, (row, active, color, enabled) in enumerate(self.stages):
            row.set_value(x.get_dpi(sensor)[i])
            active.set_active(sensor[24] == i + 1)
            enabled.set_active(bool(sensor[5] >> i & 1))
            color.set_rgba(to_rgba(sensor[25 + 3 * i:28 + 3 * i]))
        mode, brightness, speed, rgb = x.get_light(power)
        extra = [self.t("keep", mode)] if mode not in MODES else []
        self.light_mode.set_model(Gtk.StringList.new([self.t(f"mode{i}") for i in MODES] + extra))
        self.light_mode.set_selected(min(mode, len(MODES)))
        self.brightness.set_value(brightness)
        self.light_speed.set_value(speed)
        self.light_color.set_rgba(to_rgba(rgb))
        self.on_light_mode()
        self.lod.set_selected(1 if sensor[3] else 0)
        for at, row in self.toggles.items():
            row.set_active(bool(sensor[at]))
        self.polling.set_selected(next(i for i, hz in enumerate(RATES) if x.RATES[hz] == polling[3]))
        self.debounce.set_value(power[10] * 2)
        self.sleep.set_value(power[9] / 2)
        self.deep_sleep.set_value(power[4] & 0xF0 | power[5] >> 4)
        for name, row in self.buttons.items():
            at = 3 + 3 * x.BUTTON_SLOTS[name]
            row.load(bytes(buttons[at:at + 3]), self.t)

    def collect(self):
        """Patch the form values over a copy of the reports read from the mouse."""
        reports = {rid: bytearray(report) for rid, report in self.reports.items()}
        sensor, power, polling, buttons = (reports[rid] for rid in x.SETTINGS)
        sensor[5] = sum(1 << i for i, stage in enumerate(self.stages) if stage[3].get_active())
        for i, (row, active, color, _) in enumerate(self.stages):
            x.set_dpi_value(sensor, i, round(row.get_value()))
            if active.get_active():
                x.set_stage(sensor, i + 1)
            sensor[25 + 3 * i:28 + 3 * i] = to_bytes(color.get_rgba())
        mode = self.light_mode.get_selected()
        x.set_light(power, mode if mode in MODES else None, round(self.brightness.get_value()),
                    round(self.light_speed.get_value()), to_bytes(self.light_color.get_rgba()))
        sensor[3] = self.lod.get_selected()
        for at, row in self.toggles.items():
            sensor[at] = row.get_active()
        x.set_polling(polling, RATES[self.polling.get_selected()])
        x.set_debounce(power, round(self.debounce.get_value()))
        x.set_sleep(power, self.sleep.get_value())
        x.set_deep_sleep(power, round(self.deep_sleep.get_value()))
        for name, row in self.buttons.items():
            at = 3 + 3 * x.BUTTON_SLOTS[name]
            buttons[at:at + 3] = row.value()
        for rid in x.CHECKSUM_AT:
            x.seal(reports[rid])
        for report in reports.values():
            x.validate(report)
        return reports

    def edited(self):
        """True when the form has changes that are not on the mouse."""
        if not self.reports:
            return False
        try:
            return self.collect() != self.reports
        except x.X3Error:
            return True

    # --- Status ---

    def show_findings(self):
        if not self.reports:
            for name in PAGES[1:]:
                self.findings[name].set_label("")
            return
        sensor, power, polling, buttons = (self.reports[rid] for rid in x.SETTINGS)
        stage = sensor[24]
        self.findings["dpi"].set_label(
            self.t("find_dpi", stage, x.get_dpi(sensor)[stage - 1], sensor[5].bit_count()))
        mode, brightness, _, _ = x.get_light(power)
        name = self.t(f"mode{mode}") if mode in MODES else str(mode)
        self.findings["light"].set_label(self.t("find_light", name[0].lower() + name[1:]
                                                if not name.startswith("DPI") else name, brightness))
        hz = next(hz for hz, code in x.RATES.items() if code == polling[3])
        self.findings["performance"].set_label(self.t("find_performance", hz, 1000 // hz))
        custom = sum(bytes(buttons[3 + 3 * slot:6 + 3 * slot]) != x.parse_action(name)
                     for name, slot in x.BUTTON_SLOTS.items())
        self.findings["buttons"].set_label(self.t("find_custom", custom) if custom else self.t("find_factory"))

    def show_battery(self):
        """Refresh every battery text; called once per second."""
        level, awake = self.battery or (None, None)
        age = None if self.reported_at is None else int(time.monotonic() - self.reported_at)
        condition, style = battery_condition(level)
        if self.device is None:
            connection = "disconnected"
        else:
            connection = "wireless" if self.wireless else "usb"
        if self.device is None:
            state, finding = "disconnected", self.t("find_disconnected")
        elif not self.wireless:
            state, finding, condition, style = "charging", self.t("find_cable"), "charging", "ok"
        elif level is None:
            state, finding = "waiting", self.t("find_waiting")
        else:
            state = "awake" if awake and age <= STALE_AFTER else "asleep"
            finding = self.t("find_level", level, self.t(f"tip_{condition}"))
        percent = "—" if level is None else f"{level} %" if self.language == "es" else f"{level}%"
        self.level_label.set_label(percent)
        self.level_bar.set_value((level or 0) / 10)
        self.findings["battery"].set_label(finding)
        self.details["condition"].set_label(self.t(condition))
        self.details["state"].set_label(self.t(state))
        self.details["connection"].set_label(self.t(connection))
        self.details["last_report"].set_label(
            "—" if age is None else self.t("now") if age < 1 else self.t("ago", age))
        self.connection.set_label(self.t(connection))
        self.condition_pill.set_label(self.t(condition))
        self.battery_pill.set_label(percent)
        self.battery_pill.set_visible(level is not None)
        for pill in (self.condition_pill, self.battery_pill):
            pill.set_css_classes(["pill", style] if style else ["pill"])

    def start_monitor(self):
        self.stop_monitor()
        if self.device and self.wireless:
            try:
                self.monitor = x.Mouse(*self.device)
            except (x.X3Error, OSError):
                pass

    def stop_monitor(self):
        if self.monitor:
            self.monitor.close()
            self.monitor = None

    def forget_device(self):
        self.stop_monitor()
        self.device = self.battery = self.reported_at = None

    def read_battery(self):
        """Consume every report waiting in the queue."""
        while self.monitor:
            try:
                status = x.parse_battery(os.read(self.monitor.fd, 64))
            except BlockingIOError:
                return
            except OSError:
                self.forget_device()
                return
            if status:
                level, awake = status
                self.battery = (level or (self.battery or (None,))[0], awake)
                self.reported_at = time.monotonic()

    def tick(self):
        """Follow the battery and notice when the cable or the receiver changes."""
        self.read_battery()
        if not self.busy:
            try:
                found = x.find_device()
            except x.X3Error:
                found = None
            now = time.monotonic()
            woke = self.reports is None and self.battery and self.battery[1] and now >= self.retry_at
            if found is None and self.device:
                self.forget_device()
            elif found and (found != self.device or woke):
                self.reload(keep_edits=True)
        self.show_battery()
        return True

    # --- Actions ---

    def toast(self, message):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(message)))

    def refresh(self):
        ready = self.reports is not None and not self.busy
        self.spinner.set_visible(self.busy)
        self.reload_button.set_sensitive(not self.busy)
        self.apply_button.set_sensitive(ready)
        for page in self.pages:
            page.set_sensitive(ready)
        self.original_button.set_sensitive(ready and x.ORIGINAL.exists())
        self.show_findings()
        self.show_battery()

    def start(self, work, done):
        """Run blocking work in a thread, then done(result) in the main loop."""
        if self.busy:
            return
        self.busy = True
        self.refresh()

        def finish(result, error):
            self.busy = False
            self.failure = error
            self.show_failure()
            if not error:
                done(result)
            self.refresh()

        def target():
            try:
                result, error = work(), None
            except (x.X3Error, OSError, subprocess.SubprocessError) as caught:
                result, error = None, caught
            GLib.idle_add(finish, result, error)

        # Not a daemon thread: closing the window must not interrupt a write.
        threading.Thread(target=target).start()

    def show_failure(self):
        error = self.failure
        self.banner.set_revealed(error is not None)
        if error is None:
            return
        access = isinstance(error, x.AccessError)
        message = self.t("no_access") if access else error_text(self.language, str(error))
        self.banner.set_title(GLib.markup_escape_text(message))
        self.banner.set_button_label(self.t("grant" if access else "retry"))
        self.banner_action = self.grant if access else self.reload
        self.retry_at = time.monotonic() + 10

    def connect_to(self, device):
        """Remember the device in use and listen to its battery reports."""
        if device != self.device:
            self.forget_device()
            self.device = device
            self.wireless = device[1]
        if not self.monitor:
            self.start_monitor()

    def reload(self, keep_edits=False):
        keep_edits = keep_edits and self.edited()
        try:
            device = x.find_device()
        except x.X3Error as error:
            self.failure = error
            self.show_failure()
            self.refresh()
            return
        self.connect_to(device)

        def work():
            mouse = x.Mouse(*device)
            try:
                return mouse.read_all()
            finally:
                mouse.close()

        def done(reports):
            self.reports = reports
            if not keep_edits:
                self.fill(reports)
        self.start(work, done)

    def apply(self):
        try:
            wanted = self.collect()
        except x.X3Error as error:
            self.toast(error_text(self.language, str(error)))
            return

        def work():
            mouse = x.Mouse(*x.find_device())
            try:
                return x.save(mouse, mouse.read_all(), wanted)
            finally:
                mouse.close()

        def done(changed):
            self.reports = wanted
            self.toast(self.t("saved" if changed else "unchanged"))
        self.start(work, done)

    def load_original(self):
        try:
            self.fill(x.load(x.ORIGINAL.read_text()))
        except (x.X3Error, OSError) as error:
            self.toast(error_text(self.language, str(error)))
        else:
            self.toast(self.t("original_loaded"))

    def grant(self):
        def work():
            result = subprocess.run(["pkexec", "/bin/sh", "-c", GRANT, "sh", str(HERE / "70-x3ctl.rules")],
                                    capture_output=True, text=True)
            if result.returncode:
                raise x.AccessError("access was not granted")
        self.start(work, lambda _: GLib.idle_add(self.reload))


def main():
    app = Adw.Application(application_id="io.github.x3ctl")
    app.connect("startup", lambda _: load_style())
    app.connect("activate", lambda a: (a.get_active_window() or Window(a)).present())
    app.run()


if __name__ == "__main__":
    main()
