"""Validate proposed audiovisual jobs without executing them."""
import json
import sys
import re

KINDS = {"media_probe", "video_encode", "audio_mix", "render_scene"}
def validate(job):
    if not isinstance(job, dict):
        return {"accepted": False, "reason": "INVALID_JOB"}
    if set(job) != {"id", "kind"}:
        return {"accepted": False, "reason": "INVALID_FIELDS"}
    ident = job["id"]
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", ident):
        return {"accepted": False, "reason": "INVALID_ID"}
    kind = job["kind"]
    if not isinstance(kind, str) or kind not in KINDS:
        return {"accepted": False, "reason": "UNSUPPORTED_KIND"}
    return {"id": ident, "kind": kind, "accepted": False,
            "reason": "NODE_PROTECTED", "executed": False}

if __name__ == "__main__":
    try:
        raw = sys.stdin.read(8193)
        if len(raw) > 8192:
            raise ValueError("oversized")
        result = validate(json.loads(raw))
    except (ValueError, TypeError, RecursionError):
        result = {"accepted": False, "reason": "INVALID_JOB"}
    print(json.dumps(result))
