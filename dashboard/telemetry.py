"""Read-only machine telemetry from /proc and /sys. Missing values are None."""
from __future__ import annotations

import os
import platform
import shutil
import time
from pathlib import Path


def _read(path) -> str:
    try:
        return Path(path).read_text(errors="replace").strip("\x00\n ")
    except OSError:
        return ""


def _num(path, scale: float = 1.0):
    try:
        return int(_read(path)) / scale
    except ValueError:
        return None


class Telemetry:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._cpu = self._cpu_times()
        self._net = self._net_bytes()
        self._when = time.monotonic()

    @staticmethod
    def _cpu_times() -> list[tuple[int, int]]:
        out = []
        for line in _read("/proc/stat").splitlines():
            if line.startswith("cpu"):
                values = [int(v) for v in line.split()[1:9]]
                out.append((sum(values), values[3] + values[4]))  # total, idle
        return out

    @staticmethod
    def _net_bytes() -> tuple[int, int]:
        rx = tx = 0
        for line in _read("/proc/net/dev").splitlines()[2:]:
            name, _, data = line.partition(":")
            if not Path("/sys/class/net", name.strip(), "device").exists():
                continue  # physical adapters only
            fields = data.split()
            rx, tx = rx + int(fields[0]), tx + int(fields[8])
        return rx, tx

    def static(self) -> dict:
        os_name = "Linux"
        for line in _read("/etc/os-release").splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip('"')
        cpu = platform.machine()
        for line in _read("/proc/cpuinfo").splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
        board = _read("/proc/device-tree/model") or " ".join(
            filter(None, (_read("/sys/class/dmi/id/sys_vendor"),
                          _read("/sys/class/dmi/id/product_version"))))
        gpus = []
        for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
            driver = card / "device" / "driver"
            if "-" not in card.name and driver.exists():
                gpus.append(driver.resolve().name)
        jetson = Path("/etc/nv_tegra_release").exists()
        return {
            "Host": platform.node(), "Board": board or "unknown",
            "OS": os_name, "Kernel": platform.release(),
            "Arch": platform.machine(), "CPU": cpu,
            "Threads": os.cpu_count(), "GPU driver": ", ".join(gpus) or "none",
            "Cameras": ", ".join(sorted(p.name for p in Path("/dev").glob("video*"))) or "none",
            "Profile": "JETSON TARGET" if jetson else "DEVELOPMENT HOST",
        }

    def live(self) -> dict:
        now, cpu, net = time.monotonic(), self._cpu_times(), self._net_bytes()
        span = max(now - self._when, 0.001)
        loads = []
        for (total, idle), (old_total, old_idle) in zip(cpu, self._cpu):
            delta = total - old_total
            busy = 100 * (1 - (idle - old_idle) / delta) if delta > 0 else 0
            loads.append(round(min(max(busy, 0), 100), 1))
        rates = [max(n - o, 0) / span / 1024 for n, o in zip(net, self._net)]
        self._cpu, self._net, self._when = cpu, net, now

        mem = {}
        for line in _read("/proc/meminfo").splitlines():
            key, _, value = line.partition(":")
            mem[key] = int(value.split()[0]) / 1048576  # GiB
        total = mem.get("MemTotal", 0)
        used = total - mem.get("MemAvailable", 0)
        swap = mem.get("SwapTotal", 0) - mem.get("SwapFree", 0)
        disk = shutil.disk_usage(self.root)

        freqs = [f for f in (_num(p, 1e6) for p in Path("/sys/devices/system/cpu").glob(
            "cpu[0-9]*/cpufreq/scaling_cur_freq")) if f]

        temps = []
        for chip in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
            value = _num(chip / "temp1_input", 1000)
            if value is not None:
                temps.append([_read(chip / "name") or chip.name, round(value, 1)])
        if not temps:  # Jetson exposes thermal zones
            for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
                value = _num(zone / "temp", 1000)
                if value is not None:
                    temps.append([_read(zone / "type"), round(value, 1)])

        gpu = None
        for path in Path("/sys/class/drm").glob("card[0-9]*/device/gpu_busy_percent"):
            gpu = _num(path)
        if gpu is None:
            gpu = _num("/sys/devices/platform/gpu.0/load", 10)  # Jetson

        battery = None
        for bat in Path("/sys/class/power_supply").glob("BAT*"):
            battery = {"percent": _num(bat / "capacity"), "status": _read(bat / "status")}

        procs = []
        for stat in Path("/proc").glob("[0-9]*/statm"):
            try:
                pages = int(_read(stat).split()[1])
            except (IndexError, ValueError):
                continue
            mb = pages * os.sysconf("SC_PAGE_SIZE") / 1048576
            procs.append((mb, _read(stat.parent / "comm")))
        procs.sort(reverse=True)

        uptime = int(float(_read("/proc/uptime").split()[0] or 0))
        return {
            "cpu": loads[0] if loads else 0, "cores": loads[1:],
            "freq": round(sum(freqs) / len(freqs), 2) if freqs else None,
            "gpu": gpu,
            "ram": {"used": round(used, 1), "total": round(total, 1),
                    "percent": round(100 * used / total) if total else 0},
            "swap": round(swap, 1),
            "disk": {"used": round(disk.used / 2**30), "total": round(disk.total / 2**30),
                     "percent": round(100 * disk.used / disk.total)},
            "net": {"down": round(rates[0], 1), "up": round(rates[1], 1)},
            "temps": temps, "battery": battery,
            "load": [round(v, 2) for v in os.getloadavg()],
            "uptime": f"{uptime // 3600}h {uptime % 3600 // 60}m",
            "processes": len(procs),
            "top": [[name, round(mb)] for mb, name in procs[:6]],
        }
