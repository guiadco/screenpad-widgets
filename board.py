"""Le tableau de bord : tuiles, courbes d'une minute et jauges."""
from collections import deque

from gi.repository import Gtk, Pango

ACCENT = (0x33 / 255, 0x8C / 255, 0xED / 255)
TRACK = (0x33 / 255, 0x8C / 255, 0xED / 255, 0.18)
STATES = {"Charging": "En charge", "Discharging": "Sur batterie", "Full": "Pleine",
          "Not charging": "Branchée"}


def fr(value, digits=0):
    return f"{value:.{digits}f}".replace(".", ",")


def size(value):
    for unit in ("o", "Ko", "Mo", "Go", "To"):
        if value < 1000 or unit == "To":
            return f"{fr(value, 1 if value < 10 and unit != 'o' else 0)} {unit}"
        value /= 1000


def label(css, **props):
    w = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, **props)
    w.add_css_class(css)
    return w


class Plot(Gtk.DrawingArea):
    """kind : 'line' (dernière minute, 0-100), 'bars' (un par cœur) ou 'meter'."""

    def __init__(self, kind, height, **props):
        super().__init__(content_height=height, hexpand=True, **props)
        self.kind, self.data = kind, deque(maxlen=60)
        self.set_draw_func(self.draw)

    def push(self, value):
        self.data.append(value)
        self.queue_draw()

    def show(self, values):
        self.data = values
        self.queue_draw()

    def draw(self, _area, cr, w, h):
        def bar(x, y, bw, bh, color):
            cr.set_source_rgba(*color)
            cr.rectangle(x, y, bw, bh)
            cr.fill()

        if self.kind == "meter":
            bar(0, 0, w, h, TRACK)
            if self.data:
                bar(0, 0, w * self.data[-1] / 100, h, ACCENT + (1,))
        elif self.kind == "bars" and self.data:
            gap = 10
            bw = (w - gap * (len(self.data) - 1)) / len(self.data)
            for i, v in enumerate(self.data):
                x, bh = i * (bw + gap), max(3, h * v / 100)
                bar(x, 0, bw, h, TRACK)
                bar(x, h - bh, bw, bh, ACCENT + (1,))
        elif self.kind == "line":
            bar(0, h - 2, w, 2, (1, 1, 1, 0.15))
            if len(self.data) < 2:
                return
            step = w / (self.data.maxlen - 1)
            left = w - step * (len(self.data) - 1)
            points = [(left + i * step, 3 + (h - 6) * (1 - v / 100))
                      for i, v in enumerate(self.data)]
            for p in points:
                cr.line_to(*p)
            cr.set_source_rgba(*ACCENT)
            cr.set_line_width(4)
            cr.set_line_join(1)
            cr.stroke_preserve()
            cr.line_to(w, h)
            cr.line_to(left, h)
            cr.set_source_rgba(*TRACK)
            cr.fill()


class Tile(Gtk.Box):
    def __init__(self, name, *plots, big=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        self.add_css_class("tile")
        head = Gtk.Box(spacing=20)
        self.name = label("name", label=name, hexpand=True)
        self.alert = label("alert")
        head.append(self.name)
        head.append(self.alert)
        self.value = label("hero" if big else "value", label="–")
        self.detail = label("detail")
        for w in (head, self.value, self.detail, *plots):
            self.append(w)

    def set(self, value, detail="", alert=""):
        self.value.set_label(value)
        self.detail.set_label(detail)
        self.alert.set_label(f"⚠ {alert}" if alert else "")


class Board(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=24, vexpand=True)
        self.cpu_line, self.ram_line = Plot("line", 90, vexpand=True), Plot("line", 90, vexpand=True)
        self.cores, self.disk_bar = Plot("bars", 60), Plot("meter", 14)
        self.battery_bar = Plot("meter", 14)
        self.cpu = Tile("Processeur", self.cpu_line, self.cores, big=True)
        self.ram = Tile("Mémoire", self.ram_line, big=True)
        self.temp, self.gpu = Tile("Temp. CPU"), Tile("Temp. GPU")
        self.disk, self.net = Tile("Disque", self.disk_bar), Tile("Réseau")
        self.battery = Tile("Batterie", self.battery_bar)
        for tiles, grow in (((self.cpu, self.ram), True),
                            ((self.temp, self.gpu, self.disk, self.net, self.battery), False)):
            row = Gtk.Box(spacing=24, homogeneous=True, vexpand=grow)
            for t in tiles:
                row.append(t)
            self.append(row)

    def update(self, m):
        def degrees(v):
            return "–" if v is None else f"{fr(v)} °C"

        self.cpu.set(f"{fr(m['cpu'])} %", f"{fr(m['freq'], 1)} GHz" if m["freq"] else "",
                     "Très chargé" if m["cpu"] >= 90 else "")
        self.cpu_line.push(m["cpu"])
        self.cores.show(m["cores"])
        swap = f", swap {size(m['swap_used'])}" if m["swap_used"] > 1e6 else ""
        self.ram.set(f"{fr(m['ram'])} %",
                     f"{fr(m['ram_used'] / 1e9, 1)} sur {fr(m['ram_total'] / 1e9, 1)} Go{swap}",
                     "Presque pleine" if m["ram"] >= 90 else "")
        self.ram_line.push(m["ram"])
        self.temp.set(degrees(m["cpu_temp"]),
                      "" if m["fan"] is None else f"Ventilo {fr(m['fan'])} tr/min",
                      "Chaud" if (m["cpu_temp"] or 0) >= 90 else "")
        self.gpu.set(degrees(m["gpu_temp"]), f"SSD {degrees(m['ssd_temp'])}",
                     "Chaud" if (m["gpu_temp"] or 0) >= 85 else "")
        self.disk.set(f"{fr(m['disk'])} %", f"{size(m['disk_free'])} libres",
                      "Plein" if m["disk"] >= 90 else "")
        self.disk_bar.show([m["disk"]])
        self.net.set(f"↓ {size(m['down'])}/s", f"↑ {size(m['up'])}/s")
        if m["battery"] is None:
            self.battery.set("–")
        else:
            state = STATES.get(m["battery_state"], m["battery_state"] or "")
            watts = f", {fr(m['watts'])} W" if m["watts"] else ""
            low = m["battery"] <= 15 and m["battery_state"] == "Discharging"
            self.battery.set(f"{fr(m['battery'])} %", state + watts, "Faible" if low else "")
            self.battery_bar.show([m["battery"]])
