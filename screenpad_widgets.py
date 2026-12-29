#!/usr/bin/env python3
"""Widgets pour le ScreenPad. Démarre en mode touchpad.

Coin haut droit : appui maintenu pour activer les widgets, tap pour revenir
au touchpad. Super+F6 bascule aussi."""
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
HOLD_MS = 500  # durée de l'appui maintenu qui active les widgets
SLIP = 0.04    # glissement toléré pendant un appui (part de la largeur du pavé)
DAYS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
MONTHS = ("janvier février mars avril mai juin juillet août septembre "
          "octobre novembre décembre").split()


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
        self.wanted = False  # mode demandé, appliqué dès que le doigt est levé
        self.art_url = None
        self.rotated = self.forwarding = False
        self.spotify = Spotify(self.spotify_action, self.show_board)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        for name, fn in (("toggle", self.toggle), ("quit", self.quit)):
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
        self.rotate()  # avant d'afficher : pivoter déplace les fenêtres ouvertes
        self.place()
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
        self.window = Gtk.ApplicationWindow(application=self, title="Widgets ScreenPad",
                                            decorated=False)
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        self.root.add_css_class("root")
        self.root.add_css_class("off")

        self.clock, self.date = label(css="clock", xalign=0), label(css="date", xalign=0)
        self.date.set_valign(Gtk.Align.CENTER)
        times = Gtk.Box(spacing=36, hexpand=True)
        times.append(self.clock)
        times.append(self.date)
        self.mode_label = label("Maintenir pour les widgets")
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
        self.title = label("Rien en lecture", "title", xalign=0,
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
        bottom = Gtk.Box(spacing=24)
        bottom.append(self.button(label("♫  Spotify"), self.show_spotify, "spotify"))
        bottom.append(player)
        self.root.append(bottom)
        self.window.set_child(self.root)

    def place(self):
        """N'affiche la fenêtre que sur le ScreenPad, jamais sur l'écran principal."""
        monitor = screen.find()
        if monitor:
            self.rotated = False  # vérifié par tick(), une fois GNOME prêt
            self.window.fullscreen_on_monitor(monitor)
            self.window.present()
            return
        print("ScreenPad introuvable, widgets masqués", file=sys.stderr)
        if self.spotify.process:
            self.spotify.hide()
        self.set_mode(False)
        self.window.set_visible(False)

    def rotate(self):
        try:
            screen.ensure_landscape()
            self.rotated = True
        except GLib.Error as e:
            print(f"Rotation impossible pour l'instant : {e.message}", file=sys.stderr)

    def keep_in_place(self):
        """GNOME peut déplacer la fenêtre quand les écrans changent : on la ramène."""
        monitor, surface = screen.find(), self.window.get_surface()
        if not monitor or not surface:
            return
        size = monitor.get_geometry()
        if (self.window.get_display().get_monitor_at_surface(surface) != monitor
                or self.window.get_width() != size.width
                or self.window.get_height() != size.height):
            self.misplaced += 1
            if self.misplaced >= 2:  # laisse une seconde aux transitions normales
                self.misplaced = 0
                self.window.unfullscreen()
                self.window.fullscreen_on_monitor(monitor)
        else:
            self.misplaced = 0

    misplaced = 0

    def tick(self):
        now = datetime.datetime.now()
        self.clock.set_label(now.strftime("%H:%M"))
        self.date.set_label(f"{DAYS[now.weekday()]} {now.day} {MONTHS[now.month - 1]}")
        self.board.update(self.metrics.sample())
        self.media.poll()
        if self.window.get_visible():
            if not self.rotated:
                self.rotate()
            else:
                self.keep_in_place()
        if not self.source and self.window.get_visible():
            self.listen()  # pavé absent au démarrage ou perdu (veille) : on réessaie
        return True

    def show_media(self, info):
        info = info or {"title": "Rien en lecture", "artist": "", "art": "",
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
        self.spotify.set_mode_text(self.mode_label.get_label())
        self.spotify.show()

    def show_board(self):
        self.spotify.hide()
        self.window.present()

    def spotify_action(self, action):
        self.show_board() if action == "board" else self.toggle()

    # --- tactile ---------------------------------------------------------
    def listen(self):
        """Écoute le pavé sans le capturer : le curseur continue de fonctionner."""
        try:
            self.pad.open()
        except OSError as e:
            if not self.pad_error:
                print(f"Pavé indisponible : {e}", file=sys.stderr)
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
        """Change de mode, mais jamais doigt posé : GNOME raterait le lever du doigt."""
        self.wanted = on
        if not (self.pad.parser and self.pad.parser.touching):
            self.apply_mode()

    def apply_mode(self):
        on = self.wanted
        if on != self.widgets_on:
            try:
                if self.pad.fd is None:
                    raise OSError("pavé non ouvert")
                self.pad.grab(on)
            except OSError as e:
                print(f"Changement de mode impossible : {e}", file=sys.stderr)
                self.lose_pad()
                return
        self.show_mode(on)

    def show_mode(self, on):
        self.widgets_on = self.wanted = on
        self.forwarding = False
        self.mode_label.set_label("Revenir au touchpad" if on
                                  else "Maintenir pour les widgets")
        (self.root.remove_css_class if on else self.root.add_css_class)("off")
        self.spotify.set_mode_text(self.mode_label.get_label())

    def lose_pad(self):
        """Ferme le pavé, ce qui le rend toujours à GNOME ; tick() le rouvrira."""
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        self.release()
        self.pad.close()
        self.show_mode(False)

    def button_at(self, x, y):
        if x > 0.70 and y < 0.17:  # tout le coin, bien plus facile à viser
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
            print(f"Pavé perdu : {e}", file=sys.stderr)
            self.lose_pad()
            return False
        for event in events:
            self.handle(*event)
        if self.wanted != self.widgets_on and not self.pad.parser.touching:
            self.apply_mode()
        return bool(self.source)

    def handle_spotify(self, kind, x, y):
        """Transmet les gestes à Spotify. Renvoie False pour le coin de la bascule."""
        if kind == "down":
            in_bar = y < BAR * ZOOM / self.window.get_height()
            if in_bar and x > 0.70:
                self.forwarding = False
                return False
            self.forwarding = self.widgets_on and not in_bar
            if in_bar and x < 0.30 and self.widgets_on:
                self.show_board()
                return True
        if self.forwarding:
            self.spotify.touch(kind, x, y)
            if kind in ("up", "cancel"):
                self.forwarding = False
            return True
        return self.pressed is None

    def held(self):
        self.hold = 0
        self.release()
        self.wanted = True  # appliqué au lever du doigt
        self.mode_label.set_label("Widgets activés")
        self.spotify.set_mode_text("Widgets activés")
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
                self.release()  # le doigt a glissé : on annule
        elif kind == "up" and self.pressed:
            button = self.pressed
            self.release()
            if self.widgets_on:
                button.emit("clicked")


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
