import unittest

from metrics import Metrics
from touchpad import EVENT, TouchParser


def event(kind, code, value):
    return EVENT.pack(0, 0, kind, code, value)


SYN = event(0, 0, 0)


class TouchTest(unittest.TestCase):
    def setUp(self):
        self.parser = TouchParser((0, 3840), (0, 2160))

    def test_tap_and_move(self):
        p = self.parser
        down = event(3, 0, 1920) + event(3, 1, 1080) + event(1, 0x14A, 1) + SYN
        self.assertEqual(p.feed(down), [("down", .5, .5)])
        self.assertEqual(p.feed(event(3, 0, 3840) + SYN), [("move", 1, .5)])
        self.assertEqual(p.feed(event(1, 0x14A, 0) + SYN), [("up", 1, .5)])

    def test_second_finger_cancels(self):
        self.assertEqual(self.parser.feed(event(1, 0x14D, 1))[0][0], "cancel")


class MetricsTest(unittest.TestCase):
    def test_sample(self):
        metrics = Metrics()
        metrics.sample()
        sample = metrics.sample()
        for key in ("cpu", "ram", "disk"):
            self.assertTrue(0 <= sample[key] <= 100, key)


if __name__ == "__main__":
    unittest.main()
