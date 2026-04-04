"""
Output validation for LLM responses.

Each validator:
  - Counts every issue it finds (missing field, wrong type, extra field, etc.).
  - If the issue count is within FIX_TOLERANCE, auto-fixes and returns the data.
  - If the issue count exceeds FIX_TOLERANCE, raises ValidationError so the
    caller retries the LLM call instead of accepting a heavily patched response.
  - Raises ValidationError immediately for structurally unfixable output
    (e.g. entire output is not a dict, body is missing entirely).
"""

import sys
from pathlib import Path

from config import global_settings as config
from engine.schemas import BODY_PARTS, MEMORY_FIELDS, SENSORY_FIELDS, THINK_REQUIRED, ACT_REQUIRED

FIX_TOLERANCE = config.FIX_TOLERANCE


class ValidationError(Exception):
    """Raised when output is too broken or exceeds FIX_TOLERANCE — caller should retry."""
    pass


def _warn(label, msg, details=None):
    import logging
    if details is not None:
        details.append(msg)
    logging.warning(f"[VALIDATION:{label}] {msg}")


def _check_tolerance(label, fixes):
    if fixes > FIX_TOLERANCE:
        raise ValidationError(
            f"{label}: {fixes} issues found — exceeds FIX_TOLERANCE ({FIX_TOLERANCE}), retrying LLM"
        )


# ---------------------------------------------------------------------------
# THINK
# ---------------------------------------------------------------------------

def validate_think(data, tick_id):
    label = "THINK"
    fixes = 0
    details = []

    if not isinstance(data, dict):
        raise ValidationError(f"{label}: output is not a dict")

    for k in list(set(data) - THINK_REQUIRED):
        _warn(label, f"stripping unexpected field '{k}'", details)
        del data[k]
        fixes += 1
    _check_tolerance(label, fixes)

    if "tick_id" not in data:
        _warn(label, f"missing tick_id — injecting '{tick_id}'", details)
        data["tick_id"] = tick_id
        fixes += 1
    elif not isinstance(data["tick_id"], str):
        _warn(label, f"tick_id wrong type ({type(data['tick_id']).__name__}) — coercing to str", details)
        data["tick_id"] = str(data["tick_id"])
        fixes += 1
    _check_tolerance(label, fixes)

    if "memories_updated" not in data:
        _warn(label, "missing memories_updated — defaulting to []", details)
        data["memories_updated"] = []
        fixes += 1
    elif not isinstance(data["memories_updated"], list):
        raise ValidationError(f"{label}: memories_updated is not a list")
    _check_tolerance(label, fixes)

    cleaned = []
    for i, mem in enumerate(data["memories_updated"]):
        if not isinstance(mem, dict):
            _warn(label, f"memory[{i}] is not a dict — skipping", details)
            fixes += 1
            _check_tolerance(label, fixes)
            continue
        for k in list(set(mem) - MEMORY_FIELDS):
            _warn(label, f"memory[{i}] stripping unexpected field '{k}'", details)
            del mem[k]
            fixes += 1
            _check_tolerance(label, fixes)
        for field in MEMORY_FIELDS:
            if field not in mem:
                _warn(label, f"memory[{i}] missing field '{field}' — defaulting to ''", details)
                mem[field] = ""
                fixes += 1
                _check_tolerance(label, fixes)
        cleaned.append(mem)
    data["memories_updated"] = cleaned

    if "opinions_formed" not in data:
        _warn(label, "missing opinions_formed — defaulting to []", details)
        data["opinions_formed"] = []
        fixes += 1
    elif not isinstance(data["opinions_formed"], list):
        _warn(label, "opinions_formed is not a list — wrapping in list", details)
        data["opinions_formed"] = [str(data["opinions_formed"])]
        fixes += 1
    _check_tolerance(label, fixes)

    if "internal_monologue" not in data:
        _warn(label, "missing internal_monologue — defaulting to ''", details)
        data["internal_monologue"] = ""
        fixes += 1
    elif not isinstance(data["internal_monologue"], str):
        _warn(label, "internal_monologue wrong type — coercing to str", details)
        data["internal_monologue"] = str(data["internal_monologue"])
        fixes += 1
    _check_tolerance(label, fixes)

    return data, fixes, details


# ---------------------------------------------------------------------------
# ACT
# ---------------------------------------------------------------------------

def validate_act(data, tick_id, timestamp):
    label = "ACT"
    fixes = 0
    details = []

    if not isinstance(data, dict):
        raise ValidationError(f"{label}: output is not a dict")

    for k in list(set(data) - ACT_REQUIRED):
        _warn(label, f"stripping unexpected field '{k}'", details)
        del data[k]
        fixes += 1
    _check_tolerance(label, fixes)

    if "tick_id" not in data:
        _warn(label, f"missing tick_id — injecting '{tick_id}'", details)
        data["tick_id"] = tick_id
        fixes += 1
    elif not isinstance(data["tick_id"], str):
        data["tick_id"] = str(data["tick_id"])
        fixes += 1
    _check_tolerance(label, fixes)

    if "timestamp" not in data:
        _warn(label, f"missing timestamp — injecting '{timestamp}'", details)
        data["timestamp"] = timestamp
        fixes += 1
    elif not isinstance(data["timestamp"], str):
        data["timestamp"] = str(data["timestamp"])
        fixes += 1
    _check_tolerance(label, fixes)

    if "body" not in data:
        raise ValidationError(f"{label}: missing 'body'")
    if not isinstance(data["body"], dict):
        raise ValidationError(f"{label}: 'body' is not a dict")

    body = data["body"]

    for k in list(set(body) - BODY_PARTS):
        _warn(label, f"body: stripping unknown limb '{k}'", details)
        del body[k]
        fixes += 1
        _check_tolerance(label, fixes)

    for part in BODY_PARTS:
        if part not in body:
            _warn(label, f"body: missing '{part}' — defaulting to 'idle'", details)
            body[part] = "idle"
            fixes += 1
        elif not isinstance(body[part], str):
            _warn(label, f"body['{part}'] wrong type — coercing to str", details)
            body[part] = str(body[part])
            fixes += 1
        _check_tolerance(label, fixes)

    data["body"] = body
    return data, fixes, details


# ---------------------------------------------------------------------------
# SENSORY PACKET (world controller output)
# ---------------------------------------------------------------------------

def validate_sensory(data, npc_names):
    label = "SENSORY"
    fixes = 0
    details = []

    if not isinstance(data, dict):
        raise ValidationError(f"{label}: output is not a dict")

    for name in npc_names:
        if name not in data:
            raise ValidationError(f"{label}: no packet returned for '{name}'")

        packet = data[name]
        if not isinstance(packet, dict):
            raise ValidationError(f"{label}: packet for '{name}' is not a dict")

        for k in list(set(packet) - SENSORY_FIELDS):
            _warn(label, f"[{name}] stripping unexpected field '{k}'", details)
            del packet[k]
            fixes += 1
            _check_tolerance(label, fixes)

        for field in SENSORY_FIELDS:
            if field not in packet:
                _warn(label, f"[{name}] missing field '{field}' — defaulting to ''", details)
                packet[field] = ""
                fixes += 1
            elif not isinstance(packet[field], str):
                _warn(label, f"[{name}] field '{field}' wrong type — coercing to str", details)
                packet[field] = str(packet[field])
                fixes += 1
            _check_tolerance(label, fixes)

        data[name] = packet

    return data, fixes, details
