"""Shared test helper (never packaged): checks every log line written through obs.emit against spec 14 §Outputs.

`install(monkeypatch, service)` replaces the `print` used by obs.py with a checker that validates each line (envelope
keys and types, replaced keys absent, EMF block) and then prints it as before, so the existing capsys assertions of
every function test keep working; the checker's findings are asserted by `assert_clean()` at fixture teardown (obs.emit
swallows exceptions, so a failed check inside it must not be raised there).
"""

from __future__ import annotations

import builtins
import json
import re

import obs

ENVELOPE = ("timestamp", "level", "message", "service", "cold_start", "aws_request_id", "correlation_id",
            "xray_trace_id")
REPLACED = ("function", "awsRequestId", "apiRequestId", "eventId")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
LEVELS = ("INFO", "WARN", "ERROR")
# (metric, unit) -> services allowed to emit it; with the dimension set [service] these are the 5 custom metrics.
METRICS = {("durationMs", "Milliseconds"): {"admin", "chatbot", "sync", "post-confirmation"},
           ("sql_rows", "Count"): {"chatbot"}}


def problems(text: str, service: str) -> list[str]:
    """Everything in one printed line that contradicts spec 14 §Outputs (empty list = valid)."""
    found: list[str] = []
    if "\n" in text:
        found.append("line break inside the line")
    line = json.loads(text)
    missing = [key for key in ENVELOPE if key not in line]
    if missing:
        found.append(f"missing {missing}")
    found += [f"replaced key {key}" for key in REPLACED if key in line]
    if not (isinstance(line.get("timestamp"), str) and TIMESTAMP.fullmatch(line["timestamp"])):
        found.append("timestamp")
    if line.get("level") not in LEVELS:
        found.append(f"level {line.get('level')}")
    if line.get("service") != service:
        found.append(f"service {line.get('service')}")
    if not isinstance(line.get("cold_start"), bool):
        found.append("cold_start")
    for key in ("aws_request_id", "correlation_id", "xray_trace_id"):
        if not (line.get(key) is None or isinstance(line.get(key), str)):
            found.append(key)
    expected = [{"Name": name, "Unit": unit} for (name, unit), services in METRICS.items()
                if name in line and service in services]
    emf = line.get("_aws")
    if not (isinstance(emf, dict) and set(emf) == {"Timestamp", "CloudWatchMetrics"}
            and isinstance(emf["Timestamp"], int)
            and emf["CloudWatchMetrics"] == [{"Namespace": "aws-challenge", "Dimensions": [["service"]],
                                              "Metrics": expected}]
            and "durationMs" in line):
        found.append("EMF block")
    if "sql_rows" in line and service != "chatbot":
        found.append("sql_rows outside chatbot")
    return found


def sentinel_text(line: dict) -> str:
    """The line as text for "value not logged" checks, without the clock-driven envelope values (`timestamp`, the EMF
    `Timestamp`, `cold_start`), whose digits or `false` would match short sentinels such as "62" by chance."""
    return json.dumps({key: value for key, value in line.items() if key not in ("timestamp", "_aws", "cold_start")})


class Checker:
    def __init__(self, service: str) -> None:
        self.service = service
        self.errors: list[str] = []
        self.lines = 0

    def __call__(self, text: str, *args, **kwargs) -> None:
        self.lines += 1
        try:
            self.errors += problems(text, self.service)
        except Exception as exc:  # not JSON at all
            self.errors.append(f"unparsable line: {type(exc).__name__}")
        builtins.print(text, *args, **kwargs)

    def assert_clean(self) -> None:
        assert self.errors == [], self.errors


def install(monkeypatch, service: str) -> Checker:
    checker = Checker(service)
    monkeypatch.setattr(obs, "print", checker, raising=False)
    return checker
