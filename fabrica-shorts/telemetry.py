"""Measured host counters. A missing sensor is represented by null."""
from pathlib import Path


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
    battery = read(psutil.sensors_battery if hasattr(psutil, "sensors_battery") else lambda: None)
    temperatures = read(lambda: psutil.sensors_temperatures()) or {}
    cpu_sensors = [reading.current for key in ("coretemp", "k10temp", "cpu_thermal")
                   for reading in temperatures.get(key, [])]
    net = read(psutil.net_io_counters)
    return {
        "cpu_percent": read(psutil.cpu_percent),
        "gpu_percent": None,
        "ram_available_mb": memory.available // (1024 ** 2) if memory else None,
        "ram_used_mb": (memory.total - memory.available) // (1024 ** 2) if memory else None,
        "disk_free_gb": round(disk.free / (1024 ** 3), 2) if disk else None,
        "cpu_temperature_c": max(cpu_sensors, default=None),
        "battery_percent": battery.percent if battery else None,
        "network_rx_bytes": net.bytes_recv if net else None,
        "network_tx_bytes": net.bytes_sent if net else None,
    }


KEYS = set(("cpu_percent gpu_percent vram_mb ram_available_mb ram_used_mb disk_free_gb cpu_temperature_c "
            "battery_percent network_rx_bytes network_tx_bytes battery_temperature_c app_cpu_percent").split())


def measured_fields(data):
    return {key: value for key, value in data.items() if key in KEYS and type(value) in (int, float)
            and -100 <= value < 2**63}
