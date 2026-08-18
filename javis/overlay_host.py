#!/usr/bin/python3
"""Desktop JARVIS orb: your canvas math, drawn natively so it stays thin and transparent."""

from __future__ import annotations

import json
import math
import os
import random
import signal
import time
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

SIZE = 520
PANEL_W = 420
PANEL_H = 280
CX = SIZE / 2
CY = SIZE / 2
NS = "javis-orb"
PANEL_NS = "javis-panel"
RING_N = 110
CYAN = (0x2F / 255.0, 0xB8 / 255.0, 0xE6 / 255.0)
VIOLET = (0x5A / 255.0, 0x3F / 255.0, 0xD6 / 255.0)


def mix(a, b, f: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f)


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
        f"no_anim on, match:namespace {PANEL_NS}",
        f"blur off, match:namespace {PANEL_NS}",
        f"ignore_alpha 0.05, match:namespace {PANEL_NS}",
    ):
        try:
            subprocess.run(["hyprctl", "keyword", "layerrule", rule], check=False, timeout=2)
        except Exception:
            pass


def _spawn_free() -> dict:
    return {
        "angle": random.random() * math.pi * 2,
        "dist": 90 + random.random() * 170,
        "speed": (random.random() * 0.0006 + 0.0002) * (-1 if random.random() < 0.5 else 1),
        "radial": (random.random() - 0.5) * 0.02,
        "size": random.random() * 1.6 + 0.6,
        "phase": random.random() * math.pi * 2,
        "phase_speed": 0.01 + random.random() * 0.02,
    }


class OrbView(Gtk.DrawingArea):
    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(SIZE, SIZE)
        self.set_app_paintable(True)
        self.t = 0.0
        self.level = 0.05
        self.target = 0.05
        self.hue = 0.0
        self.target_hue = 0.0
        self.state = "idle"
        self.speak_pulse = 0.0
        self.voice = 0.0
        self.voice_speech = False
        self.cast = 0.0
        self.cast_level = 0.0
        self.ring_phase = [random.random() * math.pi * 2 for _ in range(RING_N)]
        self.free = [_spawn_free() for _ in range(46)]
        self.connect("draw", self._draw)
        GLib.timeout_add(16, self._frame)

    def set_cast(self, on: bool) -> None:
        self.cast = 1.0 if on else 0.0

    def set_state(self, state: str) -> None:
        if state in {"standby", "booting"}:
            state = "idle"
        if state == "computing":
            state = "thinking"
        self.state = state
        self.target_hue = 1.0 if state == "thinking" else 0.0
        if state != "speaking":
            self.speak_pulse = 0.0

    def pulse_tts(self, rms: float) -> None:
        self.speak_pulse = max(self.speak_pulse, min(1.0, rms * 4))

    def set_level(self, value: float) -> None:
        self.target = max(0.0, min(1.0, value))

    def hear(self, rms: float, speech: bool, source: str) -> None:
        energy = max(0.0, min(1.0, float(rms) * 8.0))
        if source == "tts":
            self.pulse_tts(float(rms))
            return
        self.voice = energy
        self.voice_speech = bool(speech)

    def _update_level(self) -> None:
        if self.state == "idle":
            self.target = 0.05 + math.sin(self.t * 0.0015) * 0.025
        elif self.state == "listening":
            if self.voice_speech:
                self.target = max(0.12, min(1.0, 0.12 + self.voice * 0.88))
            else:
                self.target = 0.08 + 0.04 * math.sin(self.t * 0.004)
        elif self.state == "thinking":
            self.target = (
                0.22
                + 0.14 * math.sin(self.t * 0.008)
                + 0.06 * math.sin(self.t * 0.021)
            )
        elif self.state == "speaking":
            self.speak_pulse *= 0.88
            self.target = 0.18 + self.speak_pulse * 0.72 + 0.05 * math.sin(self.t * 0.02)
        self.level += (self.target - self.level) * 0.18
        self.hue += (self.target_hue - self.hue) * 0.05
        self.cast_level += (self.cast - self.cast_level) * 0.08

    def _frame(self) -> bool:
        self._update_level()
        self.queue_draw()
        return True

    def _draw(self, _widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_antialias(cairo.ANTIALIAS_DEFAULT)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        alloc = self.get_allocation()
        scale = min(alloc.width, alloc.height) / SIZE
        cr.scale(scale, scale)

        ring = mix(CYAN, VIOLET, self.hue)
        lv = self.level
        motion = 1.0 + lv * 1.8

        for p in self.free:
            p["angle"] += p["speed"] * motion * 16
            p["dist"] += math.sin(self.t * 0.002 + p["phase"]) * p["radial"]
            p["phase"] += p["phase_speed"]
            x = CX + math.cos(p["angle"]) * p["dist"]
            y = CY + math.sin(p["angle"]) * p["dist"] * 0.9
            tw = 0.25 + 0.55 * (0.5 + 0.5 * math.sin(p["phase"]))
            cr.set_source_rgba(110 / 255, 190 / 255, 230 / 255, tw * 0.4)
            cr.arc(x, y, p["size"], 0, math.pi * 2)
            cr.fill()

        for s in range(4):
            freq = 0.028 + s * 0.006
            speed = 0.0009 + s * 0.00025
            phase = s * 1.7
            col = mix(CYAN, VIOLET, (self.hue + s / 4) % 1)
            alpha = 0.16 + lv * 0.18
            cr.new_path()
            first = True
            x = -SIZE * 0.42
            while x <= SIZE * 0.42:
                edge = min(1.0, abs(x) / (SIZE * 0.42))
                pinch = edge ** 1.6
                amp = (6 + lv * 34) * pinch
                y = CY + math.sin(x * freq + self.t * speed * motion + phase) * amp
                px = CX + x
                if first:
                    cr.move_to(px, y)
                    first = False
                else:
                    cr.line_to(px, y)
                x += 4
            cr.set_source_rgba(col[0], col[1], col[2], alpha)
            cr.set_line_width(1)
            cr.stroke()

        line_a = 0.28 + lv * 0.42
        grad = cairo.LinearGradient(0, CY, SIZE, CY)
        grad.add_color_stop_rgba(0, 47 / 255, 184 / 255, 230 / 255, 0)
        grad.add_color_stop_rgba(0.5, 220 / 255, 246 / 255, 255 / 255, line_a)
        grad.add_color_stop_rgba(1, 47 / 255, 184 / 255, 230 / 255, 0)
        cr.set_source(grad)
        cr.set_line_width(1.3)
        cr.move_to(0, CY)
        cr.line_to(SIZE, CY)
        cr.stroke()

        base_r = 118
        cr.new_path()
        for i in range(RING_N + 1):
            idx = i % RING_N
            a = (idx / RING_N) * math.pi * 2
            wobble = (
                math.sin(a * 4 - self.t * 0.0026 * motion) * 7
                + math.sin(a * 2 + self.t * 0.0014 * motion) * (5 + lv * 10)
                + math.sin(self.ring_phase[idx] + self.t * 0.004 * motion) * lv * 12
            )
            r = base_r + wobble
            x = CX + math.cos(a) * r
            y = CY + math.sin(a) * r * 0.82
            if i == 0:
                cr.move_to(x, y)
            else:
                cr.line_to(x, y)
        cr.close_path()
        alpha = 0.24 + lv * 0.32
        cr.set_source_rgba(ring[0], ring[1], ring[2], alpha)
        cr.set_line_width(1)
        cr.stroke()

        for i in range(0, RING_N, 2):
            a = (i / RING_N) * math.pi * 2
            wobble = (
                math.sin(a * 4 - self.t * 0.0026 * motion) * 7
                + math.sin(a * 2 + self.t * 0.0014 * motion) * (5 + lv * 10)
                + math.sin(self.ring_phase[i] + self.t * 0.004 * motion) * lv * 12
            )
            r = base_r + wobble
            x = CX + math.cos(a) * r
            y = CY + math.sin(a) * r * 0.82
            cr.set_source_rgba(ring[0], ring[1], ring[2], 0.36 + lv * 0.34)
            cr.arc(x, y, 0.8 + lv * 1.3, 0, math.pi * 2)
            cr.fill()

        breathe = math.sin(self.t * 0.0016) * 3
        core_r = 44 + breathe + lv * 20
        rg = cairo.RadialGradient(CX, CY, 0, CX, CY, core_r * 2.2)
        mid = mix(CYAN, VIOLET, self.hue)
        rg.add_color_stop_rgba(0, 220 / 255, 246 / 255, 255 / 255, 0.8)
        rg.add_color_stop_rgba(0.22, mid[0], mid[1], mid[2], 1.0)
        rg.add_color_stop_rgba(0.55, 4 / 255, 38 / 255, 61 / 255, 0.45 + lv * 0.2)
        rg.add_color_stop_rgba(1, 4 / 255, 38 / 255, 61 / 255, 0)
        cr.set_source(rg)
        cr.arc(CX, CY, core_r * 2.2, 0, math.pi * 2)
        cr.fill()

        flicker = 0.6 + random.random() * 0.22
        cr.set_source_rgba(1, 1, 1, flicker)
        cr.arc(CX, CY, 6 + lv * 5, 0, math.pi * 2)
        cr.fill()

        if self.cast_level > 0.02:
            beam = cairo.LinearGradient(CX + 40, CY, SIZE, CY)
            a = 0.22 * self.cast_level
            beam.add_color_stop_rgba(0, 47 / 255, 184 / 255, 230 / 255, a)
            beam.add_color_stop_rgba(1, 47 / 255, 184 / 255, 230 / 255, 0)
            cr.set_source(beam)
            cr.set_line_width(10 + lv * 8)
            cr.move_to(CX + 36, CY)
            cr.line_to(SIZE, CY)
            cr.stroke()

        self.t += 16
        return False


def _estimate_panel(card: dict) -> tuple[int, int]:
    kind = str((card or {}).get("type") or "")
    data = (card or {}).get("data") or {}
    if kind == "chart":
        n = len(data.get("labels") or data.get("values") or [])
        w = 520 if n < 6 else min(760, 400 + n * 38)
        h = 400 if str(data.get("chart") or "") in {"pie", "donut", "radar"} else 380
        return w, h
    if kind == "code":
        n = str(data.get("code") or "").count("\n") + 3
        return 540, min(740, 150 + n * 22)
    if kind == "board":
        extra = 0
        n = 0
        for st in data.get("strokes") or []:
            k = str(st.get("k") if isinstance(st, dict) else "p")
            if k == "chart":
                extra += 230
            elif k == "gauge":
                extra += 140
            elif k == "flow":
                extra += 70
            elif k == "table":
                extra += 36 + 26 * len((st or {}).get("rows") or [])
            else:
                n += 1
        return min(640, 480 + (40 if extra else 0)), min(820, 140 + n * 34 + extra)
    if kind == "weather":
        return 400, 320
    if kind == "math":
        return 480, min(680, 180 + 32 * len(data.get("steps") or []))
    if kind == "list":
        return 400, min(680, 140 + 28 * len(data.get("items") or []))
    if kind == "table":
        return 520, min(700, 160 + 28 * len(data.get("rows") or []))
    return 420, 280


class InfoPanel(Gtk.Window):
    def __init__(self, url: str) -> None:
        super().__init__()
        self._ready = False
        self._visible = False
        self._shown = None
        self._pw = PANEL_W
        self._ph = PANEL_H
        self._side = "right"
        self.set_title("Javis Panel")
        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_resizable(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_default_size(PANEL_W, PANEL_H)
        self.set_size_request(PANEL_W, PANEL_H)
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        css = Gtk.CssProvider()
        css.load_from_data(b"window, * { background-color: transparent; }")
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, PANEL_NS)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
        GtkLayerShell.set_exclusive_zone(self, 0)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        view = WebKit2.WebView()
        view.set_background_color(Gdk.RGBA(0, 0, 0, 0))
        settings = view.get_settings()
        settings.set_enable_developer_extras(False)
        view.connect("load-changed", self._loaded)
        view.connect("notify::title", self._on_title)
        view.load_uri(url)
        self.view = view
        self.add(view)
        self.connect("draw", self._clear)

    def _clear(self, _w, cr) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _loaded(self, _view, event) -> None:
        if event == WebKit2.LoadEvent.FINISHED:
            self._ready = True

    def _on_title(self, view, _pspec=None) -> None:
        title = view.get_title() or ""
        if not title.startswith("javis-size:"):
            return
        try:
            part = title.split(":", 1)[1]
            w_s, h_s = part.split(",", 1)
            w, h = int(float(w_s)), int(float(h_s))
        except (ValueError, IndexError):
            return
        GLib.idle_add(self.resize_to, w, h)

    def resize_to(self, w: int, h: int) -> bool:
        mon = _focused_monitor() or {}
        mw, mh = int(mon.get("width") or 1920), int(mon.get("height") or 1080)
        w = max(280, min(int(w), mw - 36))
        h = max(220, min(int(h), mh - 36))
        if self._pw == w and self._ph == h:
            return False
        self._pw, self._ph = w, h
        self.set_default_size(w, h)
        self.set_size_request(w, h)
        self.resize(w, h)
        if self._visible:
            self._place()
        return False

    def _place(self) -> None:
        mon = _focused_monitor()
        if not mon:
            return
        mw, mh = int(mon.get("width") or 1920), int(mon.get("height") or 1080)
        orb_left = max(0, (mw - SIZE) // 2)
        orb_top = max(0, (mh - SIZE) // 2)
        room_right = mw - (orb_left + SIZE) - 12
        room_left = orb_left - 12
        if room_right >= min(self._pw - 80, 300) or room_right >= room_left:
            left = orb_left + SIZE - 128
            if left + self._pw > mw - 12:
                left = max(12, mw - self._pw - 12)
            self._side = "right"
        else:
            left = orb_left - self._pw + 128
            if left < 12:
                left = 12
            self._side = "left"
        top = orb_top + SIZE // 2 - self._ph // 2
        top = max(12, min(top, mh - self._ph - 12))
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, left)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, top)

    def show_card(self, card: dict) -> None:
        key = json.dumps(card, sort_keys=True)
        self.resize_to(*_estimate_panel(card))
        self._place()
        if not self._visible:
            self.show_all()
            self._visible = True
        if self._ready and key != self._shown:
            payload = json.dumps(card)
            side = json.dumps(self._side)
            self.view.run_javascript(
                f"Jarvis.setOrigin({side}); Jarvis.showCard({payload}); (window.__javisNeed||'')",
                None,
                self._got_need,
                None,
            )
            self._shown = key

    def _got_need(self, view, result, _data=None) -> None:
        try:
            js = view.run_javascript_finish(result)
            value = js.get_js_value() if js is not None else None
            text = value.to_string() if value is not None else ""
        except Exception:
            return
        if not text or "," not in text:
            return
        try:
            w_s, h_s = text.split(",", 1)
            GLib.idle_add(self.resize_to, int(float(w_s)), int(float(h_s)))
        except ValueError:
            return

    def hide_card(self) -> None:
        if self._ready and self._shown is not None:
            self.view.run_javascript("Jarvis.hideCard()", None, None, None)
        self._shown = None
        if self._visible or self.get_realized():
            self.hide()
        self._visible = False


class OrbHost(Gtk.Window):
    def __init__(self, health: str, start_shown: bool) -> None:
        super().__init__()
        self._health = health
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
        self.set_default_size(SIZE, SIZE)
        self.set_size_request(SIZE, SIZE)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        css = Gtk.CssProvider()
        css.load_from_data(b"window, * { background-color: transparent; }")
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, NS)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_exclusive_zone(self, 0)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)

        self.orb = OrbView()
        self.add(self.orb)
        panel_url = self._health.rsplit("/", 1)[0].replace("/api", "") + "/panel?v=viz4"
        self.panel = InfoPanel(panel_url)

        self.connect("draw", self._clear)
        self.connect("realize", self._pass_through)
        self.connect("delete-event", Gtk.main_quit)

        _apply_layer_rules()
        self._place()
        if start_shown:
            self.reveal()
        else:
            self.conceal()
        GLib.timeout_add(50, self._tick)

    def _clear(self, _w, cr) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False

    def _pass_through(self, *_a) -> None:
        gdk_win = self.get_window()
        if gdk_win is not None:
            gdk_win.set_pass_through(True)
            gdk_win.input_shape_combine_region(cairo.Region(), 0, 0)

    def _place(self) -> None:
        mon = _focused_monitor()
        if not mon:
            return
        mw, mh = int(mon.get("width") or 1920), int(mon.get("height") or 1080)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, max(0, (mw - SIZE) // 2))
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, max(0, (mh - SIZE) // 2))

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
        pulse = self._health.rsplit("/", 1)[0] + "/pulse"
        try:
            with urllib.request.urlopen(pulse, timeout=0.6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._fail = 0
            state = str(data.get("state") or "")
            self.orb.set_state(state)
            self.orb.hear(
                float(data.get("rms") or 0),
                bool(data.get("speech")),
                str(data.get("source") or "mic"),
            )
            card = data.get("card")
            until = float(data.get("card_until") or 0)
            keep = bool(card) and (
                state in {"thinking", "speaking"} or (until > 0 and time.time() < until)
            )
            if keep and isinstance(card, dict):
                self.panel.show_card(card)
                self.orb.set_cast(True)
                return True
            self.panel.hide_card()
            self.orb.set_cast(False)
            return state in {"listening", "thinking", "speaking"}
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            self._fail += 1
            if self._fail >= 12:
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
    health = url.rsplit("/", 1)[0] + "/api/health"
    signal.signal(signal.SIGTERM, lambda *_: Gtk.main_quit())
    signal.signal(signal.SIGINT, lambda *_: Gtk.main_quit())
    OrbHost(health, start_shown)
    Gtk.main()
    return 0


if __name__ == "__main__":
    os.environ.setdefault("GDK_BACKEND", "wayland")
    raise SystemExit(main())
