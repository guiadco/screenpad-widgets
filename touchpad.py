"""Lecture directe du pavé tactile du ScreenPad.

Sans capture, l'app écoute seulement : le touchpad marche normalement.
Quand le pavé est « capturé » (EVIOCGRAB), GNOME ne reçoit plus ses événements :
le curseur ne bouge plus et les doigts pilotent les widgets. Si l'app s'arrête,
le noyau libère la capture tout seul.
"""
import fcntl
import glob
import os
import struct

EVIOCGRAB = 0x40044590
EVIOCGABS_X, EVIOCGABS_Y = 0x80184540, 0x80184541
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
ABS_X, ABS_Y, BTN_TOUCH, BTN_DOUBLETAP = 0, 1, 0x14A, 0x14D
EVENT = struct.Struct("llHHi")
PREFIX = "GDX1515"


class TouchParser:
    """Transforme les événements bruts en ('down'|'move'|'cancel'|'up', x, y), x et y entre 0 et 1.

    'cancel' signale un deuxième doigt : ce n'est plus un appui simple."""

    def __init__(self, range_x, range_y):
        self.rx, self.ry = range_x, range_y
        self.x = self.y = 0.0
        self.touching = self.was_touching = False

    def feed(self, data):
        out = []
        for _s, _us, kind, code, value in EVENT.iter_unpack(data):
            if kind == EV_ABS and code == ABS_X:
                self.x = (value - self.rx[0]) / (self.rx[1] - self.rx[0])
            elif kind == EV_ABS and code == ABS_Y:
                self.y = (value - self.ry[0]) / (self.ry[1] - self.ry[0])
            elif kind == EV_KEY and code == BTN_TOUCH:
                self.touching = bool(value)
            elif kind == EV_KEY and code == BTN_DOUBLETAP and value:
                out.append(("cancel", self.x, self.y))
            elif kind == EV_SYN and code == 0:
                if self.touching:
                    out.append(("move" if self.was_touching else "down", self.x, self.y))
                elif self.was_touching:
                    out.append(("up", self.x, self.y))
                self.was_touching = self.touching
        return out


class Touchpad:
    def __init__(self):
        self.fds = []
        self.fd = None
        self.parser = None

    def open(self):
        self.close()
        try:
            for path in glob.glob("/sys/class/input/event*/device/name"):
                with open(path) as f:
                    name = f.read().strip()
                if not name.startswith(PREFIX):
                    continue
                node = "/dev/input/" + path.split("/")[4]
                fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                self.fds.append(fd)
                if name.endswith("Touchpad"):
                    self.fd = fd
                    self.parser = TouchParser(self._range(fd, EVIOCGABS_X),
                                              self._range(fd, EVIOCGABS_Y))
            if self.fd is None:
                raise OSError("pavé tactile du ScreenPad introuvable")
        except OSError:
            self.close()
            raise

    @staticmethod
    def _range(fd, request):
        buf = bytearray(24)
        fcntl.ioctl(fd, request, buf)
        return struct.unpack("6i", buf)[1:3]

    def grab(self, on):
        for fd in self.fds:
            fcntl.ioctl(fd, EVIOCGRAB, int(on))

    def read(self):
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return []
        if not data:
            raise OSError("pavé tactile déconnecté")
        return self.parser.feed(data)

    def close(self):
        for fd in self.fds:
            os.close(fd)
        self.fds, self.fd, self.parser = [], None, None
