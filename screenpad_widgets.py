#!/usr/bin/env python3
"""Widgets for the ScreenPad. Starts in touchpad mode.

Top right corner: hold to turn the widgets on, tap to go back to the touchpad.
The "toggle" action can also be bound to a keyboard shortcut."""
import datetime
import os
import sys

import gi
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

from board import Board
from media import Media
from metrics import Metrics
import screen
from spotify import BAR, ZOOM, Spotify
from touchpad import Touchpad

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ID = "dev.screenpad.Widgets"
HOLD_MS = 500  # how long to hold to turn the widgets on
SLIP = 0.04    # movement allowed during a press (fraction of the pad size)
WAKE_S, WAKE_EVERY_S = 20, 5  # how long and how often to try to power the panel on
DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
MONTHS = ("January February March April May June July August September "
          "October November December").split()


def label(text="", css=None, **props):
    w = Gtk.Label(label=text, **props)
    if css:
        w.add_css_class(css)
    return w


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.window = None
        self.widgets_on = False
        self.pad = Touchpad()
        self.source = 0
        self.pressed = None
        self.start = (0, 0)
        self.hold = 0
        self.wanted = False  # requested mode, applied once the finger is lifted
        self.art_url = None
        self.forwarding = False
        self.missing = False
        self.wake_ticks = 0
        self.spotify = Spotify(self.spotify_action, self.show_board, self.signing_in)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        for name, fn in (("toggle", self.toggle), ("sign-in", self.spotify.sign_in),
                         ("quit", self.quit)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_a, fn=fn: fn())
            self.add_action(action)

    def do_activate(self):
        if self.window:
            return
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.build()
        self.expect_screen()
        self.place()
        screen.on_return(self.expect_screen)
        Gdk.Display.get_default().get_monitors().connect(
            "items-changed", lambda *_: self.place())
        self.media = Media(self.show_media)
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)

    # --- interface -------------------------------------------------------
    def button(self, child, action, *css):
        b = Gtk.Button(child=child, focusable=False)
        for c in css:
            b.add_css_class(c)
        b.connect("clicked", lambda _b: action())
        return b

    def build(self):
        self.window = Gtk.ApplicationWindow(application=self, title="ScreenPad Widgets",
                                            decorated=False)
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        self.root.add_css_class("root")
        self.root.add_css_class("off")

        self.clock, self.date = label(css="clock", xalign=0), label(css="date", xalign=0)
        self.date.set_valign(Gtk.Align.CENTER)
        times = Gtk.Box(spacing=36, hexpand=True)
        times.append(self.clock)
        times.append(self.date)
        self.mode_label = label("Hold for widgets")
        top = Gtk.Box()
        top.append(times)
        self.mode_button = self.button(self.mode_label, self.toggle, "mode")
        self.mode_button.set_valign(Gtk.Align.CENTER)
        top.append(self.mode_button)
        self.root.append(top)

        self.board, self.metrics = Board(), Metrics()
        self.root.append(self.board)

        player = Gtk.Box(spacing=28, hexpand=True)
        player.add_css_class("player")
        self.art = Gtk.Image(pixel_size=116, icon_name="audio-x-generic-symbolic")
        self.title = label("Nothing playing", "title", xalign=0,
                           ellipsize=Pango.EllipsizeMode.END)
        self.artist = label("", "artist", xalign=0, ellipsize=Pango.EllipsizeMode.END)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True,
                        valign=Gtk.Align.CENTER)
        texts.append(self.title)
        texts.append(self.artist)
        player.append(self.art)
        player.append(texts)
        self.controls = {}
        for method, icon in (("Previous", "media-skip-backward-symbolic"),
                             ("PlayPause", "media-playback-start-symbolic"),
                             ("Next", "media-skip-forward-symbolic")):
            b = self.button(Gtk.Image(icon_name=icon, pixel_size=60),
                            lambda m=method: self.media.send(m), "control")
            b.set_valign(Gtk.Align.CENTER)
            b.set_sensitive(False)
            self.controls[method] = b
            player.append(b)
        self.spotify_label = label("♫  Spotify")
        bottom = Gtk.Box(spacing=24)
        bottom.append(self.button(self.spotify_label, self.show_spotify, "spotify"))
        bottom.append(player)
        self.root.append(bottom)
        self.window.set_child(self.root)

    def place(self):
        """Shows the window only on the ScreenPad, never on the main screen."""
        if screen.find():
            self.missing = False
            if not self.window.get_visible():
                self.rotate()  # before showing: rotating moves open windows
                self.wake()  # the driver powers it on darker than asked: set it again
            self.window.fullscreen_on_monitor(screen.find())
            self.window.present()
            return
        if self.missing:
            return
        self.missing = True
        print("ScreenPad not found, widgets hidden", file=sys.stderr)
        if self.spotify.process:
            self.spotify.hide()
        self.release()
        self.set_mode(False)
        self.window.set_visible(False)

    def expect_screen(self):
        """The ScreenPad should be on: for a while, tick() powers it on if missing.
        Not permanent, so that it can still be turned off on purpose."""
        self.wake_ticks = WAKE_S

    def look_for_screen(self):
        """A monitor that comes back has no name yet when GTK announces it, so
        "items-changed" is not enough: keep looking."""
        if screen.find():
            self.place()
        elif self.wake_ticks and self.wake_ticks % WAKE_EVERY_S == 0:
            self.wake()

    def wake(self):
        try:
            screen.wake()
        except GLib.Error as e:
            print(f"Cannot power the ScreenPad on: {e.message}", file=sys.stderr)

    def rotate(self):
        try:
            screen.ensure_landscape()
        except GLib.Error as e:
            print(f"Cannot rotate yet: {e.message}", file=sys.stderr)

    def keep_in_place(self):
        """GNOME may move the window when the monitors change: bring it back."""
        monitor, surface = screen.find(), self.window.get_surface()
        if not monitor or not surface:
            return
        size = monitor.get_geometry()
        if (self.window.get_display().get_monitor_at_surface(surface) != monitor
                or self.window.get_width() != size.width
                or self.window.get_height() != size.height):
            self.misplaced += 1
            if self.misplaced >= 2:  # give normal transitions a second to finish
                self.misplaced = 0
                self.window.unfullscreen()
                self.window.fullscreen_on_monitor(monitor)
        else:
            self.misplaced = 0

    misplaced = 0

    @staticmethod
    def portrait():
        monitor = screen.find()
        size = monitor and monitor.get_geometry()
        return bool(size) and size.height > size.width

    def tick(self):
        now = datetime.datetime.now()
        self.clock.set_label(now.strftime("%H:%M"))
        self.date.set_label(f"{DAYS[now.weekday()]} {now.day} {MONTHS[now.month - 1]}")
        self.board.update(self.metrics.sample())
        self.media.poll()
        if not self.window.get_visible():
            self.look_for_screen()
        elif self.portrait():
            self.rotate()  # GNOME was not ready, or changed it
        else:
            self.keep_in_place()
        self.wake_ticks = max(0, self.wake_ticks - 1)
        if not self.source and self.window.get_visible():
            self.listen()  # pad missing at startup or lost (sleep): try again
        return True

    def show_media(self, info):
        info = info or {"title": "Nothing playing", "artist": "", "art": "",
                        "playing": False, "next": False, "previous": False, "none": True}
        self.title.set_label(info["title"])
        self.artist.set_label(info["artist"])
        self.controls["PlayPause"].set_sensitive("none" not in info)
        self.controls["Next"].set_sensitive(info["next"])
        self.controls["Previous"].set_sensitive(info["previous"])
        self.controls["PlayPause"].get_child().set_from_icon_name(
            "media-playback-pause-symbolic" if info["playing"]
            else "media-playback-start-symbolic")
        if info["art"] != self.art_url:
            self.art_url = info["art"]
            self.load_art(info["art"])

    def load_art(self, url):
        self.art.set_from_icon_name("audio-x-generic-symbolic")
        if not url.startswith(("file://", "https://")):
            return

        def loaded(f, result):
            try:
                _ok, data, _etag = f.load_contents_finish(result)
                texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            except GLib.Error:
                return
            if url == self.art_url:
                self.art.set_from_paintable(texture)
        Gio.File.new_for_uri(url).load_contents_async(None, loaded)

    def show_spotify(self):
        if not self.window.get_visible():
            return
        self.spotify.set_mode_text(self.mode_label.get_label())
        self.spotify.show()

    def show_board(self):
        self.spotify.hide()
        self.window.present()

    def spotify_action(self, action):
        {"board": self.show_board, "toggle": self.toggle,
         "sign-in": self.spotify.sign_in}[action]()

    def signing_in(self, started):
        """Signing in happens on the main screen, with the cursor and the keyboard."""
        self.spotify_label.set_label("♫  Signing in…" if started else "♫  Spotify")
        if started:
            self.set_mode(False)
        else:
            self.show_spotify()

    # --- touch -----------------------------------------------------------
    def listen(self):
        """Listens to the pad without grabbing it: the cursor keeps working."""
        try:
            self.pad.open()
        except OSError as e:
            if not self.pad_error:
                print(f"Touchpad unavailable: {e}", file=sys.stderr)
            self.pad_error = True
            return
        self.pad_error = False
        self.source = GLib.io_add_watch(
            self.pad.fd, GLib.PRIORITY_DEFAULT,
            GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
            self.on_touch)

    pad_error = False

    def toggle(self):
        self.set_mode(not self.wanted)

    def set_mode(self, on):
        """Switches mode, but never mid-touch: GNOME would miss the finger lifting."""
        if on and not self.window.get_visible():
            self.expect_screen()  # never grab the touchpad with nothing on screen
            return
        self.wanted = on
        if not (self.pad.parser and self.pad.parser.touching):
            self.apply_mode()

    def apply_mode(self):
        on = self.wanted
        if on != self.widgets_on:
            try:
                if self.pad.fd is None:
                    raise OSError("touchpad not open")
                self.pad.grab(on)
            except OSError as e:
                print(f"Cannot switch mode: {e}", file=sys.stderr)
                self.lose_pad()
                return
        self.show_mode(on)

    def show_mode(self, on):
        self.widgets_on = self.wanted = on
        self.forwarding = False
        self.mode_label.set_label("Back to touchpad" if on
                                  else "Hold for widgets")
        (self.root.remove_css_class if on else self.root.add_css_class)("off")
        self.spotify.set_mode_text(self.mode_label.get_label())

    def lose_pad(self):
        """Closes the pad, which always returns it to GNOME; tick() reopens it."""
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        self.release()
        self.pad.close()
        self.show_mode(False)

    def button_at(self, x, y):
        if x > 0.70 and y < 0.17:  # the whole corner, much easier to hit
            return self.mode_button
        w = self.window.pick(x * self.window.get_width(), y * self.window.get_height(),
                             Gtk.PickFlags.DEFAULT)
        while w and not isinstance(w, Gtk.Button):
            w = w.get_parent()
        return w

    def release(self):
        if self.hold:
            GLib.source_remove(self.hold)
            self.hold = 0
        if self.pressed:
            self.pressed.remove_css_class("pressed")
            self.pressed = None

    def on_touch(self, _fd, _condition):
        try:
            events = self.pad.read()
        except OSError as e:
            print(f"Touchpad lost: {e}", file=sys.stderr)
            self.lose_pad()
            return False
        if self.window.get_visible():
            for event in events:
                self.handle(*event)
        if self.wanted != self.widgets_on and not self.pad.parser.touching:
            self.apply_mode()
        return bool(self.source)

    def handle_spotify(self, kind, x, y):
        """Forwards gestures to Spotify. Returns False for the mode switch corner."""
        if kind == "down":
            in_bar = y < BAR * ZOOM / self.window.get_height()
            if in_bar and x > 0.70:
                self.forwarding = False
                return False
            if in_bar and x < 0.30 and self.widgets_on:
                self.show_board()
                return True
            self.forwarding = self.widgets_on  # the bar's middle holds "Sign in"
        if self.forwarding:
            self.spotify.touch(kind, x, y)
            if kind in ("up", "cancel"):
                self.forwarding = False
            return True
        return self.pressed is None

    def held(self):
        self.hold = 0
        self.release()
        self.wanted = True  # applied when the finger lifts
        self.mode_label.set_label("Widgets on")
        self.spotify.set_mode_text("Widgets on")
        self.root.remove_css_class("off")
        return False

    def handle(self, kind, x, y):
        if self.spotify.visible and self.handle_spotify(kind, x, y):
            return
        if kind == "down":
            self.release()
            target = self.button_at(x, y)
            if target and (self.widgets_on or target is self.mode_button):
                self.pressed, self.start = target, (x, y)
                target.add_css_class("pressed")
                if not self.widgets_on:
                    self.hold = GLib.timeout_add(HOLD_MS, self.held)
        elif kind == "cancel":
            self.release()
        elif kind == "move" and self.pressed:
            if max(abs(x - self.start[0]), abs(y - self.start[1])) > SLIP:
                self.release()  # the finger slid away: cancel
        elif kind == "up" and self.pressed:
            button = self.pressed
            self.release()
            if self.widgets_on:
                button.emit("clicked")


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
