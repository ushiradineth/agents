"""Approval of the exact displayed bytes; any failure is a refusal."""

import hashlib
import hmac
import json
import re
import secrets
import time

import config
from run import execute

_refusals = 0
_blocked_until = 0.0


def approve(action):
    global _refusals, _blocked_until
    now = time.monotonic()
    if now < _blocked_until:
        return False
    approved = False
    try:
        if type(action) is not dict or set(action) - {"title", "fields", "columns", "rows"}:
            raise ValueError()
        title, fields = action["title"], action["fields"]
        if type(title) is not str or not title.strip() or type(fields) is not list or len(fields) > 40:
            raise ValueError()
        if any(type(f) is not dict or set(f) != {"label", "value"}
               or any(type(v) is not str for v in f.values()) for f in fields):
            raise ValueError()
        if ("columns" in action) != ("rows" in action):
            raise ValueError()
        if "rows" in action:
            columns, rows = action["columns"], action["rows"]
            if (type(columns) is not list or not columns or any(type(c) is not str for c in columns)
                    or type(rows) is not list or len(rows) > 20
                    or any(type(r) is not list or len(r) != len(columns)
                           or any(type(v) is not str for v in r) for r in rows)):
                raise ValueError()
        payload = {"version": 1, "nonce": secrets.token_hex(16), **action}
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(raw) > 262144:
            raise ValueError()
        reply = execute([config.APPROVER], stdin=raw, timeout=300, limit=128, discard_stderr=True)
        expected = b"approved " + hashlib.sha256(raw).hexdigest().encode() + b"\n"
        approved = bool(re.fullmatch(rb"approved [0-9a-f]{64}\n", reply)) and hmac.compare_digest(reply, expected)
    except Exception:
        approved = False
    if approved:
        _refusals = 0
    else:
        _refusals += 1
        if _refusals >= 3:
            _refusals, _blocked_until = 0, time.monotonic() + 600
    return approved
