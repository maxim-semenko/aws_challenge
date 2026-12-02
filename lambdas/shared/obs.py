"""Shared observability helpers of every function: log line envelope + EMF block, X-Ray (spec 14, design observability).

Each handler builds its one log line as before (`level`, `message` and the fields of its own spec) and passes it to
`emit`, which adds the envelope (`timestamp`, `service`, `cold_start`, `aws_request_id`, `correlation_id`,
`xray_trace_id`) and the EMF block and prints it once. Tracing: `botocore` is patched at import (local, no network
call); `begin_db` / `end_db` (called by db.py) wrap one DB phase in a remote subsegment without SQL text or values.
Without an X-Ray segment (tests, tracing off) every tracing call is a no-op; a failure here never changes a response
or a function result. Rules: the observability skill.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any

NAMESPACE = "aws-challenge"
# EMF metrics of spec 14 §Outputs: a metric is listed when its key is in the line; one dimension set, [service].
METRICS = (("durationMs", "Milliseconds"), ("sql_rows", "Count"))
DB_SUBSEGMENT = "aws-challenge-db"

_cold_start = True

for _logger in ("aws_xray_sdk", "botocore"):
    logging.getLogger(_logger).setLevel(logging.WARNING)

try:
    from aws_xray_sdk.core import patch, xray_recorder

    xray_recorder.configure(context_missing="IGNORE_ERROR")
    patch(["botocore"])
    _recorder: Any = xray_recorder
except Exception:  # tracing is optional: the function works without it
    _recorder = None


# --- log line ---------------------------------------------------------------------------------------------------------


def trace_id() -> str | None:
    """The `Root=` value of _X_AMZN_TRACE_ID, None when absent or without Root."""
    for part in os.environ.get("_X_AMZN_TRACE_ID", "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == "Root" and value:
            return value
    return None


def api_request_id(event: Any) -> str | None:
    """`requestContext.requestId` of an HTTP API payload 2.0 event when it is a non-empty string."""
    request_context = event.get("requestContext") if isinstance(event, dict) else None
    value = request_context.get("requestId") if isinstance(request_context, dict) else None
    return value if isinstance(value, str) and value else None


def emit(service: str, context: Any, fields: dict[str, Any], correlation_id: str | None = None) -> None:
    """Print `fields` with the envelope and the EMF block as one JSON line; `correlation_id` falls back to
    `aws_request_id`. Never raises."""
    global _cold_start
    try:
        now = time.time()
        request_id = getattr(context, "aws_request_id", None)
        line: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="milliseconds")[:23] + "Z",
            "level": fields.get("level"),
            "message": fields.get("message"),
            "service": service,
            "cold_start": _cold_start,
            "aws_request_id": request_id,
            "correlation_id": correlation_id or request_id,
            "xray_trace_id": trace_id(),
        }
        line.update(fields)
        metrics = [{"Name": name, "Unit": unit} for name, unit in METRICS if name in line]
        line["_aws"] = {
            "Timestamp": int(now * 1000),
            "CloudWatchMetrics": [{"Namespace": NAMESPACE, "Dimensions": [["service"]], "Metrics": metrics}],
        }
        _cold_start = False
        print(json.dumps(line, separators=(",", ":")))
    except Exception:
        pass


# --- X-Ray ------------------------------------------------------------------------------------------------------------


def begin_db(url: str) -> Any:
    """Open the remote subsegment of one DB phase (`sql` = database type and host:port/database only); None without
    a segment or on any tracing failure."""
    try:
        subsegment = _recorder.begin_subsegment(DB_SUBSEGMENT, namespace="remote") if _recorder else None
        if subsegment is not None:
            subsegment.set_sql({"database_type": "PostgreSQL", "url": url})
        return subsegment
    except Exception:
        return None


def end_db(subsegment: Any, error: BaseException | None) -> None:
    """Close the DB subsegment; an error marks it fault with its class name only (never the message)."""
    if subsegment is None:
        return
    try:
        if error is not None:
            subsegment.add_exception(type(type(error).__name__, (Exception,), {})(), [], remote=True)
        _recorder.end_subsegment()
    except Exception:
        pass
