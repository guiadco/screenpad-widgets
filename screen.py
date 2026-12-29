"""Finds the ScreenPad by its hardware ID and turns it to landscape.

The connector name (HDMI-1, HDMI-2...) can change between boots.
"""
import math
import os

from gi.repository import Gdk, Gio, GLib

VENDOR, PRODUCT = "TSB", "no-audio-HD"
LANDSCAPE = 3
BACKLIGHT = "/sys/class/backlight/asus_screenpad"
MUTTER = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
          "org.gnome.Mutter.DisplayConfig")


def find():
    for m in Gdk.Display.get_default().get_monitors():
        if m.get_manufacturer() == VENDOR and m.get_model() == PRODUCT:
            return m
    return None


def wake():
    """Powers the panel back on: it turns itself off a few seconds after losing its
    picture (locked or blanked screen). Setting its brightness, even to the same
    value, is what powers it on; logind lets the user do that without root."""
    try:
        with open(os.path.join(BACKLIGHT, "brightness")) as f:
            level = max(1, int(f.read()))
    except OSError:
        return  # no such control on this model
    Gio.bus_get_sync(Gio.BusType.SYSTEM).call_sync(
        "org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
        "org.freedesktop.login1.Session", "SetBrightness",
        GLib.Variant("(ssu)", ("backlight", os.path.basename(BACKLIGHT), level)),
        None, 0, 3000, None)


def on_return(callback):
    """Calls back when the screens turn on again and when the PC leaves sleep."""
    def power(_bus, _sender, _path, _iface, _signal, args):
        if args.unpack()[1].get("PowerSaveMode") == 0:
            callback()

    def sleep(_bus, _sender, _path, _iface, _signal, args):
        if not args.unpack()[0]:
            callback()
    Gio.bus_get_sync(Gio.BusType.SESSION).signal_subscribe(
        MUTTER[0], "org.freedesktop.DBus.Properties", "PropertiesChanged", MUTTER[1],
        MUTTER[2], 0, power)
    Gio.bus_get_sync(Gio.BusType.SYSTEM).signal_subscribe(
        "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
        "/org/freedesktop/login1", None, 0, sleep)


def _state(bus):
    return bus.call_sync(*MUTTER, "GetCurrentState", None, None, 0, 3000, None).unpack()


def xwayland_scale():
    """Scale GNOME applies to X11 windows (2 as soon as a monitor is at 125%)."""
    logical = _state(Gio.bus_get_sync(Gio.BusType.SESSION))[2]
    return max(math.ceil(m[2]) for m in logical)


def ensure_landscape():
    """Rotates the ScreenPad if needed, leaving other monitors alone."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    serial, monitors, logical, _props = _state(bus)
    modes = {m[0][0]: mode[0] for m in monitors for mode in m[1] if mode[6].get("is-current")}
    config, change = [], False
    for x, y, scale, transform, primary, mons, _p in logical:
        if any(m[1] == VENDOR and m[2] == PRODUCT for m in mons) and transform != LANDSCAPE:
            transform, change = LANDSCAPE, True
        config.append((x, y, scale, transform, primary, [(m[0], modes[m[0]], {}) for m in mons]))
    if change:
        # 1 = apply for this session, without GNOME's confirmation dialog.
        bus.call_sync(*MUTTER, "ApplyMonitorsConfig",
                      GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, config, {})),
                      None, 0, 5000, None)
    return change
