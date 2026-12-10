"""Read fresh Guardian diagnostics without changing node state."""
import json
import math
from datetime import datetime, timezone
from pathlib import Path

def read_diagnostics(path=None, now=None):
    path = Path(path) if path is not None else Path.home() / "genesis-liverpool/logs/node-status.json"
    try:
        with path.open() as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            return {}
        state = json.loads(raw)
        age = ((now or datetime.now(timezone.utc)) - datetime.fromisoformat(state["timestamp"])).total_seconds()
        if not 0 <= age <= 20 or state["state"] != "PROTECTED" or state["production_enabled"] is not False:
            return {}
        d = state["diagnostics"]
        if d.get("schema") != 1:
            return {}
        result = {"diagnostic_age_seconds": round(age, 2)}
        def valid(value, maximum):
            return type(value) in (int, float) and 0 <= value <= maximum and math.isfinite(value)
        for key in ("irq_per_second", "irq_packet_ratio"):
            value = d.get(key)
            if valid(value, 1e12):
                result[key] = value
        for metric, source, maximum_key in (("busy", "busy_percent", "cpu_max_core_percent"), ("softirq", "softirq_percent", "softirq_max_percent")):
            values = []
            for i in range(8):
                value = d["cpu_per_core"].get(f"cpu{i}", {}).get(source)
                if valid(value, 100):
                    result[f"cpu{i}_{metric}_percent"] = value
                    values.append(value)
            if values:
                result[maximum_key] = max(values)
            if metric == "busy" and len(values) == 8:
                result["cpu_percent"] = round(sum(values) / 8, 2)
        alerts = d.get("diagnostic_alerts")
        if isinstance(alerts, list) and all(isinstance(a, dict) for a in alerts):
            codes = {a.get("code") for a in alerts if isinstance(a.get("code"), str)}
            result["diagnostic_alert_count"] = len(alerts)
            result["alert_high_core_softirq"] = int("HIGH_CORE_SOFTIRQ" in codes)
            result["alert_high_irq_packet_ratio"] = int("HIGH_IRQ_PACKET_RATIO" in codes)
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {}

if __name__ == "__main__":
    print(json.dumps(read_diagnostics(), indent=2))
