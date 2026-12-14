"""Measured host counters. A missing sensor is represented by null."""
from pathlib import Path


POWER = Path("/sys/class/power_supply")
DRM = Path("/sys/class/drm")


def _read_int(path: Path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def system_battery():
    """Batería del propio equipo. Ignora las de periféricos (p. ej. el mando de la PS4), que Linux
    expone también como batería pero con scope=Device."""
    for supply in sorted(POWER.glob("*")) if POWER.is_dir() else []:
        try:
            if (supply / "type").read_text().strip() != "Battery":
                continue
            if (supply / "scope").is_file() and (supply / "scope").read_text().strip() == "Device":
                continue
        except OSError:
            continue
        capacity = _read_int(supply / "capacity")
        if capacity is not None:
            return float(capacity)
    return None


def gpu_counters():
    """Uso de GPU y VRAM de tarjetas AMD (amdgpu, incluida la de la PS4 con Linux). null si no hay sensor."""
    for card in sorted(DRM.glob("card[0-9]")) if DRM.is_dir() else []:
        dev = card / "device"
        busy = _read_int(dev / "gpu_busy_percent")
        total = _read_int(dev / "mem_info_vram_total")
        used = _read_int(dev / "mem_info_vram_used")
        if busy is not None or total:
            return {"gpu_percent": float(busy) if busy is not None else None,
                    "vram_total_mb": total // 1048576 if total else None,
                    "vram_used_mb": used // 1048576 if used is not None else None}
    return {}


def sample(path):
    try:
        import psutil
    except ImportError:
        return {}

    def read(reader):
        try:
            return reader()
        except (AttributeError, OSError, RuntimeError, NotImplementedError):
            return None

    memory = read(psutil.virtual_memory)
    disk = read(lambda: psutil.disk_usage(str(Path(path))))
    temperatures = read(lambda: psutil.sensors_temperatures()) or {}
    cpu_sensors = [reading.current for key in ("coretemp", "k10temp", "cpu_thermal", "acpitz")
                   for reading in temperatures.get(key, [])]
    net = read(psutil.net_io_counters)
    gpu = gpu_counters()
    return {
        "cpu_percent": read(lambda: psutil.cpu_percent(interval=0.3)),
        "gpu_percent": gpu.get("gpu_percent"),
        "vram_total_mb": gpu.get("vram_total_mb"),
        "vram_used_mb": gpu.get("vram_used_mb"),
        "ram_total_mb": memory.total // (1024 ** 2) if memory else None,
        "ram_available_mb": memory.available // (1024 ** 2) if memory else None,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2) if disk else None,
        "cpu_temperature_c": max(cpu_sensors, default=None),
        "battery_percent": system_battery(),
        "network_rx_bytes": net.bytes_recv if net else None,
        "network_tx_bytes": net.bytes_sent if net else None,
    }


KEYS = set(("cpu_percent gpu_percent ram_available_mb disk_free_gb cpu_temperature_c "
            "battery_percent network_rx_bytes network_tx_bytes battery_temperature_c app_cpu_percent ram_total_mb vram_total_mb vram_used_mb gpu_validated thermal_review_pending production_enabled").split())


def measured_fields(data):
    return {key: value for key, value in data.items() if key in KEYS and type(value) in (int, float)
            and -100 <= value < 2**63}

# Genesis Liverpool Diagnostic Engine
KEYS.update({
    "cpu_max_core_percent",
    "softirq_max_percent",
    "irq_per_second",
    "irq_packet_ratio",
    "diagnostic_alert_count",
    "diagnostic_age_seconds",
    "alert_high_core_softirq",
    "alert_high_irq_packet_ratio",
})
KEYS.update(f"cpu{i}_{metric}_percent" for i in range(8) for metric in ("busy", "softirq"))
KEYS.update({"ram_used_mb", "vram_mb"})
