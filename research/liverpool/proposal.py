"""Validate proposal envelopes without executing or reserving work."""
import re
from task_manager import validate

def respond(proposal):
    if not isinstance(proposal, dict) or set(proposal) != {"proposal_id", "task"}:
        return {"accepted": False, "executed": False, "reason": "INVALID_PROPOSAL"}
    identifier = proposal["proposal_id"]
    if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identifier):
        return {"accepted": False, "executed": False, "reason": "INVALID_PROPOSAL_ID"}
    result = validate(proposal["task"])
    return {"proposal_id": identifier, "result": result,
            "accepted": False, "executed": False}
