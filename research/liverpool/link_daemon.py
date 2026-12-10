"""Liverpool: authenticated telemetry and protected protocol negotiation, no enrollment or task execution."""
import argparse
import json
import re
import time
from pathlib import Path
from link import identity, payload, send
from proposal import respond

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=10443)
    p.add_argument("--ca", required=True)
    p.add_argument("--pin", required=True)
    p.add_argument("--identity", type=Path, default=Path.home()/".config/genesis-liverpool/identity")
    p.add_argument("--once", action="store_true")
    a = p.parse_args()
    if not re.fullmatch(r"[a-f0-9]{64}", a.pin):
        p.error("Invalid certificate pin")
    key = identity(a.identity, False)
    delay = 5
    ack = None
    try:
        while True:
            try:
                body = payload()
                if ack is not None:
                    body["proposal_ack"] = ack
                result = send(a, key, body)
                if result.get("status") != "connected":
                    raise ValueError("Node not connected")
                protocol = result.get("liverpool_protocol")
                if protocol is not None and (type(protocol) is not int or protocol != 1):
                    raise ValueError("Unsupported Liverpool protocol")
                if result.get("task") is not None:
                    raise ValueError("Unexpected task while protected")
                if protocol == 1 and result.get("production_enabled") is not False:
                    raise ValueError("Unexpected production state")
                if protocol == 1:
                    if ack is not None:
                        confirmed = result.get("proposal_acknowledged")
                        if confirmed is True or confirmed is False:
                            print(json.dumps({"proposal_ack": ack, "acknowledged": confirmed}), flush=True)
                            ack = None
                    proposal = result.get("proposal")
                    if proposal is not None and ack is None:
                        verdict = respond(proposal)
                        if verdict.get("result", {}).get("reason") == "NODE_PROTECTED":
                            ack = verdict["proposal_id"]
                        print(json.dumps({"diagnostic_proposal": verdict}), flush=True)
                print(json.dumps({"link":"connected",
                                  "protocol":protocol,
                                  "mode":"protected" if protocol == 1 else "legacy",
                                  "production_enabled":False}), flush=True)
                delay = 5
            except Exception as exc:
                print(json.dumps({"link":"unavailable","error_type":type(exc).__name__,"production_enabled":False}), flush=True)
                if a.once:
                    return 1
                delay = min(delay * 2, 60)
            if a.once:
                return 0
            time.sleep(delay)
    except KeyboardInterrupt:
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
