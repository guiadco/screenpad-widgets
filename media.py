"""Lecteur multimédia en cours, via MPRIS (Chrome, Spotify, Firefox...)."""
from gi.repository import Gio, GLib

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"


class Media:
    def __init__(self, on_change):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.on_change = on_change
        self.name = None
        self.busy = False

    def _call(self, dest, path, iface, method, args, done):
        def finish(bus, result):
            try:
                value = bus.call_finish(result).unpack()
            except GLib.Error:
                value = None
            done(value)
        self.bus.call(dest, path, iface, method, args, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 800, None, finish)

    def poll(self):
        if self.busy:
            return
        self.busy = True
        self._call("org.freedesktop.DBus", "/org/freedesktop/DBus",
                   "org.freedesktop.DBus", "ListNames", None, self._names)

    def _names(self, value):
        names = sorted(n for n in (value[0] if value else []) if n.startswith(PREFIX))
        found, left = [], len(names)
        if not names:
            self._finish([])
            return

        def got(name, props):
            nonlocal left
            left -= 1
            if props:
                found.append((name, props[0]))
            if left == 0:
                self._finish(found)

        for n in names:
            self._call(n, PATH, "org.freedesktop.DBus.Properties", "GetAll",
                       GLib.Variant("(s)", (PLAYER,)), lambda v, n=n: got(n, v))

    def _finish(self, found):
        self.busy = False
        # Priorité à ce qui joue, puis au dernier lecteur affiché.
        found.sort(key=lambda f: (f[1].get("PlaybackStatus") != "Playing", f[0] != self.name))
        if not found:
            self.name = None
            self.on_change(None)
            return
        self.name, props = found[0]
        meta = props.get("Metadata", {})
        self.on_change({
            "title": meta.get("xesam:title") or "Lecture en cours",
            "artist": ", ".join(meta.get("xesam:artist") or []),
            "art": meta.get("mpris:artUrl", ""),
            "playing": props.get("PlaybackStatus") == "Playing",
            "next": bool(props.get("CanGoNext")),
            "previous": bool(props.get("CanGoPrevious")),
        })

    def send(self, method):
        if self.name:
            self._call(self.name, PATH, PLAYER, method, None, lambda _v: self.poll())
