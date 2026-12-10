"""Periodic telemetry recorder. Never starts GPU jobs."""
import argparse
import json
import os
import time
from pathlib import Path
from node_status import snapshot
import diagnostics

def evaluate(data):
    temps = data.get("temperature_c", {})
    reasons = ["GPU_NOT_VALIDATED", "THERMAL_REVIEW_PENDING"]
    if not temps:
        reasons.append("TEMPERATURE_UNAVAILABLE")
    elif max(temps.values()) >= 65:
        reasons.append("THERMAL_CAUTION")
    data.update(state="PROTECTED", production_enabled=False,
                protection_reasons=reasons)
    return data

def write_status(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(temp, path)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--output", type=Path,
                        default=Path.home() / "genesis-liverpool/logs/node-status.json")
    parser.add_argument("--diagnostic-interface", default=None)
    args = parser.parse_args()
    previous = None
    while True:
        try:
            data = evaluate(snapshot())
        except Exception as exc:
            data = {"state": "PROTECTED", "production_enabled": False,
                    "protection_reasons": ["TELEMETRY_ERROR"],
                    "error_type": type(exc).__name__}
        if args.diagnostic_interface:
            try:
                interface = args.diagnostic_interface
                if interface not in [p.name for p in Path('/sys/class/net').iterdir()]:
                    raise ValueError('Unknown interface')
                current = diagnostics.snapshot(interface)
                if previous is None:
                    data['diagnostics'] = {'status': 'WARMING_UP'}
                else:
                    data['diagnostics'] = diagnostics.compare(previous, current)
                    data['diagnostics']['interface'] = interface
                previous = current
            except Exception as exc:
                previous = None
                data['diagnostics'] = {'status': 'UNAVAILABLE', 'error_type': type(exc).__name__}
        write_status(args.output, data)
        if args.once:
            print(json.dumps(data, indent=2))
            return
        time.sleep(5)

if __name__ == "__main__":
    main()
