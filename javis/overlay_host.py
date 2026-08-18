#!/usr/bin/python3
"""Transparent Hyprland overlay: the designed JARVIS orb, no window card."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import urllib.error
import urllib.request

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
try:
    gi.require_version("WebKit2", "4.1")
except ValueError:
    gi.require_version("WebKit2", "4.0")

from gi.repository import Gdk, GLib, Gtk, GtkLayerShell, WebKit2

WIDTH = 520
HEIGHT = 520
NS = "javis-orb"


def _hypr_j(args: list[str]):
    try:
        raw = subprocess.check_output(["hyprctl", *args], text=True, timeout=3)
        return json.loads(raw)
    except Exception:
        return None


def _focused_monitor() -> dict | None:
    monitors = _hypr_j(["monitors", "-j"]) or []
    for mon in monitors:
        if mon.get("focused"):
            return mon
    return monitors[0] if monitors else None


def _apply_layer_rules() -> None:
    for rule in (
        f"no_anim on, match:namespace {NS}",
        f"blur off, match:namespace {NS}",
        f"ignore_alpha 0.05, match:namespace {NS}",
    ):
        try:
            subprocess.run(["hyprctl", "keyword", "layerrule", rule], check=False, timeout=2)
        except Exception:
            pass


class OrbHost(Gtk.Window):
    def __init__(self, url: str, start_shown: bool) -> None:
        super().__init__()
        self._health = url.rsplit("/", 1)[0] + "/api/health"
        self._visible = False
        self._fail = 0

        self.set_title("JARVIS Orb")
        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_default_size(WIDTH, HEIGHT)
        self.set_size_request(WIDTH, HEIGHT)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        css = Gtk.CssProvider()
        css.load_from_data(b"window, * { background-color: transparent; background-image: none; }")
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, NS)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_exclusive_zone(self, 0)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)

        view = WebKit2.WebView()
        view.set_background_color(Gdk.RGBA(red=0.0, green=0.0, blue=0.0, alpha=0.0))
        settings = view.get_settings()
        settings.set_enable_developer_extras(False)
        try:
            settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.ALWAYS)
        except Exception:
            pass
        view.load_uri(url + ("&" if "?" in url else "?") + "v=exactorb")
        self.add(view)

        self.connect("draw", self._clear)
        self.connect("realize", self._pass_through)
        self.connect("delete-event", Gtk.main_quit)

        _apply_layer_rules()
        self._place()
        if start_shown:
            self.reveal()
        else:
            self.conceal()
        GLib.timeout_add(700, self._tick)

    def _clear(self, _widget, cr) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _pass_through(self, *_args) -> None:
        gdk_win = self.get_window()
        if gdk_win is not None:
            gdk_win.set_pass_through(True)
            gdk_win.input_shape_combine_region(cairo.Region(), 0, 0)

    def _place(self) -> None:
        mon = _focused_monitor()
        if not mon:
            return
        mw, mh = int(mon.get("width") or 1920), int(mon.get("height") or 1080)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, max(0, (mw - WIDTH) // 2))
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, max(0, (mh - HEIGHT) // 2))

    def reveal(self) -> None:
        self._place()
        self._pass_through()
        if not self._visible:
            self.show_all()
            self._visible = True

    def conceal(self) -> None:
        if self._visible or self.get_realized():
            self.hide()
        self._visible = False

    def _tick(self) -> bool:
        want = self._wanted()
        if want is True:
            self.reveal()
        elif want is False:
            self.conceal()
        return True

    def _wanted(self) -> bool | None:
        try:
            with urllib.request.urlopen(self._health, timeout=1.2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._fail = 0
            return str(data.get("state") or "") in {"listening", "thinking", "speaking"}
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            self._fail += 1
            if self._fail >= 8:
                return False
            return None


def main() -> int:
    url = "http://127.0.0.1:7749/overlay"
    start_shown = False
    for arg in sys.argv[1:]:
        if arg in {"--show", "-s"}:
            start_shown = True
        elif arg.startswith("http"):
            url = arg
    signal.signal(signal.SIGTERM, lambda *_: Gtk.main_quit())
    signal.signal(signal.SIGINT, lambda *_: Gtk.main_quit())
    OrbHost(url, start_shown)
    Gtk.main()
    return 0


if __name__ == "__main__":
    os.environ.setdefault("GDK_BACKEND", "wayland")
    raise SystemExit(main())
