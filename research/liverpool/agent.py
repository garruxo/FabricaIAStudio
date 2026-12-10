"""Read-only unified node report and local proposal validation."""
import argparse
import json
import sys
import node_status
import resource_manager
import media_engine
import task_manager

def report():
    return {"schema": 1, "node": "liverpool", "state": "PROTECTED",
            "production_enabled": False,
            "telemetry": node_status.snapshot(),
            "resources": resource_manager.snapshot(),
            "media": media_engine.catalog()}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--validate-task", action="store_true")
    args = parser.parse_args()
    try:
        if args.validate_task:
            raw = sys.stdin.read(8193)
            if len(raw) > 8192:
                raise ValueError("oversized")
            result = task_manager.validate(json.loads(raw))
        else:
            result = report()
    except Exception as exc:
        print(json.dumps({"state": "PROTECTED", "production_enabled": False,
                          "accepted": False, "error": type(exc).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0

if __name__ == "__main__":
    sys.exit(main())
