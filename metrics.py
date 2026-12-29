"""Métriques système lues dans /proc et /sys. Une valeur absente vaut None."""
import glob
import os
import time


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def number(path, scale=1):
    try:
        return int(read(path)) / scale
    except (TypeError, ValueError):
        return None


class Metrics:
    def __init__(self):
        self.cpu_prev, self.rates_prev = {}, None

    def sample(self):
        # Les numéros hwmon changent d'un démarrage à l'autre : on cherche par nom.
        hw = {read(p + "/name"): p for p in glob.glob("/sys/class/hwmon/hwmon*")}
        disk = os.statvfs("/")
        total, free = disk.f_blocks * disk.f_frsize, disk.f_bavail * disk.f_frsize
        return {
            **self.cpu(), **self.memory(), **self.rates(), **self.battery(),
            "cpu_temp": number(f"{hw.get('coretemp')}/temp1_input", 1000),
            "gpu_temp": number(f"{hw.get('nouveau')}/temp1_input", 1000),
            "ssd_temp": number(f"{hw.get('nvme')}/temp1_input", 1000),
            "fan": number(f"{hw.get('asus')}/fan1_input"),
            "disk_free": free, "disk_total": total,
            "disk": 100 * (total - free) / total,
        }

    def cpu(self):
        usage = {}
        for line in read("/proc/stat").splitlines():
            if not line.startswith("cpu"):
                break
            name, *values = line.split()
            values = [int(v) for v in values[:8]]
            idle, total = values[3] + values[4], sum(values)
            old_idle, old_total = self.cpu_prev.get(name, (idle, total))
            self.cpu_prev[name] = (idle, total)
            spent = total - old_total
            usage[name] = max(0, min(100, 100 * (1 - (idle - old_idle) / spent))) if spent else 0
        freqs = [f for f in (number(p, 1e6) for p in glob.glob(
            "/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")) if f]
        return {"cpu": usage.pop("cpu"), "cores": list(usage.values()),
                "freq": max(freqs) if freqs else None}

    def memory(self):
        kb = {}
        for line in read("/proc/meminfo").splitlines():
            key, value = line.split(":")
            kb[key] = int(value.split()[0]) * 1024
        used = kb["MemTotal"] - kb["MemAvailable"]
        return {"ram": 100 * used / kb["MemTotal"], "ram_used": used,
                "ram_total": kb["MemTotal"], "swap_used": kb["SwapTotal"] - kb["SwapFree"]}

    def rates(self):
        down = up = 0
        for path in glob.glob("/sys/class/net/*/device"):  # cartes physiques seulement
            stats = os.path.dirname(path) + "/statistics/"
            down += number(stats + "rx_bytes") or 0
            up += number(stats + "tx_bytes") or 0
        rd = wr = 0
        for path in glob.glob("/sys/block/nvme*/stat") + glob.glob("/sys/block/sd*/stat"):
            fields = read(path).split()
            rd, wr = rd + int(fields[2]) * 512, wr + int(fields[6]) * 512
        now, values = time.monotonic(), (down, up, rd, wr)
        rates = (0, 0, 0, 0)
        if self.rates_prev and now > self.rates_prev[0]:
            before, old = self.rates_prev
            rates = [max(0, (a - b) / (now - before)) for a, b in zip(values, old)]
        self.rates_prev = (now, values)
        return dict(zip(("down", "up", "disk_read", "disk_write"), rates))

    def battery(self):
        base = "/sys/class/power_supply/BAT0/"
        return {"battery": number(base + "capacity"), "battery_state": read(base + "status"),
                "watts": number(base + "power_now", 1e6)}
