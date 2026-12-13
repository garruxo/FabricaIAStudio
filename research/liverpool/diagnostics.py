"""Read-only diagnostic sampling; never authorizes or executes production."""
import argparse
import json
import re
import time
from pathlib import Path


def snapshot(interface):
    cpus = {}
    for line in Path("/proc/stat").read_text().splitlines():
        fields = line.split()
        if fields and re.fullmatch(r"cpu[0-9]+", fields[0]):
            values = list(map(int, fields[1:9]))
            if len(values) == 8:
                cpus[fields[0]] = values
    packets = {}
    for direction in ("rx", "tx"):
        try:
            packets[direction] = int(Path(
                "/sys/class/net", interface, "statistics",
                direction + "_packets").read_text())
        except (OSError, ValueError):
            packets[direction] = None
    irq = None
    try:
        counts = []
        for line in Path("/proc/interrupts").read_text().splitlines():
            if ":" not in line:
                continue
            label, rest = line.split(":", 1)
            fields = rest.split()
            if label.strip().isdigit() and interface in fields:
                numbers = []
                for field in fields:
                    if not field.isdigit():
                        break
                    numbers.append(int(field))
                if numbers:
                    counts.append(sum(numbers))
        if counts:
            irq = sum(counts)
    except OSError:
        pass
    return {"time": time.monotonic(), "cpus": cpus,
            "packets": packets, "irq": irq}


def rate(old, new, elapsed):
    if old is None or new is None or new < old or elapsed <= 0:
        return None
    return round((new - old) / elapsed, 2)


def compare(old, new):
    elapsed = new["time"] - old["time"]
    cores = {}
    alerts = []
    for name, current in new["cpus"].items():
        previous = old["cpus"].get(name)
        if previous is None:
            continue
        delta = [b - a for a, b in zip(previous, current)]
        total = sum(delta)
        if total <= 0 or min(delta) < 0:
            continue
        busy = 100 * (total - delta[3] - delta[4]) / total
        softirq = 100 * delta[6] / total
        cores[name] = {"busy_percent": round(busy, 2),
                       "softirq_percent": round(softirq, 2)}
        if softirq >= 80:
            alerts.append({"code": "HIGH_CORE_SOFTIRQ", "core": name})
    rx = rate(old["packets"]["rx"], new["packets"]["rx"], elapsed)
    tx = rate(old["packets"]["tx"], new["packets"]["tx"], elapsed)
    irq = rate(old["irq"], new["irq"], elapsed)
    ratio = round(irq / (rx + tx), 2) if (
        irq is not None and rx is not None and tx is not None
        and rx + tx > 0) else None
    if irq is not None and irq >= 1000 and ratio is not None and ratio >= 20:
        alerts.append({"code": "HIGH_IRQ_PACKET_RATIO"})
    return {"schema": 1, "interval_seconds": round(elapsed, 3),
            "cpu_per_core": cores, "irq_per_second": irq,
            "rx_packets_per_second": rx, "tx_packets_per_second": tx,
            "irq_packet_ratio": ratio, "diagnostic_alerts": alerts,
            "production_enabled": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface", required=True)
    parser.add_argument("--interval", type=float, default=5)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", args.interface) or args.interface in (".", ".."):
        parser.error("Invalid interface")
    if not 1 <= args.interval <= 60:
        parser.error("Interval must be between 1 and 60 seconds")
    first = snapshot(args.interface)
    time.sleep(args.interval)
    result = compare(first, snapshot(args.interface))
    result["interface"] = args.interface
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
