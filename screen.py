"""Reconnaît le ScreenPad par son identifiant matériel et l'oriente en paysage.

Le nom du connecteur (HDMI-1, HDMI-2...) peut changer d'un démarrage à l'autre.
"""
import math

from gi.repository import Gdk, Gio, GLib

VENDOR, PRODUCT = "TSB", "no-audio-HD"
LANDSCAPE = 3
MUTTER = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
          "org.gnome.Mutter.DisplayConfig")


def find():
    for m in Gdk.Display.get_default().get_monitors():
        if m.get_manufacturer() == VENDOR and m.get_model() == PRODUCT:
            return m
    return None


def _state(bus):
    return bus.call_sync(*MUTTER, "GetCurrentState", None, None, 0, 3000, None).unpack()


def xwayland_scale():
    """Facteur appliqué par GNOME aux fenêtres X11 (2 dès qu'un écran est à 125 %)."""
    logical = _state(Gio.bus_get_sync(Gio.BusType.SESSION))[2]
    return max(math.ceil(m[2]) for m in logical)


def ensure_landscape():
    """Pivote le ScreenPad si besoin, sans toucher aux autres écrans."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    serial, monitors, logical, _props = _state(bus)
    modes = {m[0][0]: mode[0] for m in monitors for mode in m[1] if mode[6].get("is-current")}
    config, change = [], False
    for x, y, scale, transform, primary, mons, _p in logical:
        if any(m[1] == VENDOR and m[2] == PRODUCT for m in mons) and transform != LANDSCAPE:
            transform, change = LANDSCAPE, True
        config.append((x, y, scale, transform, primary, [(m[0], modes[m[0]], {}) for m in mons]))
    if change:
        # 1 = appliquer pour cette session, sans la fenêtre de confirmation de GNOME.
        bus.call_sync(*MUTTER, "ApplyMonitorsConfig",
                      GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, config, {})),
                      None, 0, 5000, None)
    return change
