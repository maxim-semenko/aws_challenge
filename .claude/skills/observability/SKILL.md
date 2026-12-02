---
name: observability
description: How every Lambda function of this project (admin, chatbot, sync, post-confirmation) logs, emits metrics and is traced — the shared wrapper lambdas/shared/obs.py (one JSON line per invocation with the spec 14 envelope timestamp/level/service/cold_start/aws_request_id/correlation_id/xray_trace_id and the EMF block in the same line), the 5 custom metrics with the single dimension service, the X-Ray SDK (botocore patch at import, one remote subsegment aws-challenge-db per DB phase from db.py), the pytest doubles and checks, and how to add a metric. Use when changing a log line, obs.py, the DB tracing hook, the X-Ray/EMF set-up, or when reviewing evidence for spec 14.
license: MIT
metadata:
  domain: observability
  triggers: obs.py, log line, envelope, correlation_id, cold_start, aws_request_id, xray_trace_id, EMF, CloudWatchMetrics, durationMs, sql_rows, X-Ray, aws-xray-sdk, wrapt, subsegment, aws-challenge-db, _X_AMZN_TRACE_ID, Logs Insights
  role: specialist
  scope: implementation
  related-skills: python-lambda, admin-api, chatbot-api, user-sync, bedrock-embeddings, postgres-migrations
  source: project (created by T06-01)
  used-by: [backend, tester, devops]
---

# Observability: log envelope + EMF, X-Ray (`lambdas/shared/obs.py`)

Decisions: ADR-012 revised (Q-24 A: own wrapper, no Powertools), ADR-023 (Q-25 A: active tracing + `aws-xray-sdk`;
Browser/CloudFront/API Gateway nodes not possible with an HTTP API), owner economy directive 2026-11-27. Design
[observability](../../../docs/design/observability.md); contract — envelope keys and rules, EMF directives, trace
names, saved queries, access-log format, alarm: [spec 14](../../../docs/specs/14-observability.md) (single home; link,
never copy). Function fields of each line stay in specs 06, 07, 08, 10, 11, 12. Console side (log format JSON,
retention, active tracing, access log, queries, alarm): T06-02 runbook. Packaging and tests in general:
[python-lambda](../python-lambda/SKILL.md).

## Code map

| Where | What |
|---|---|
| `shared/obs.py` | `emit(service, context, fields, correlation_id=None)` — prints the one line; `api_request_id(event)`; `trace_id()`; `begin_db(url)` / `end_db(subsegment, error)`; constants `NAMESPACE`, `METRICS`, `DB_SUBSEGMENT`; module flag `_cold_start`; `_recorder` (X-Ray recorder or `None`) |
| `shared/db.py` | `connect()` opens the DB subsegment, `close_quietly()` ends it (class of the exception in flight, if any); one DB phase per invocation |
| each handler / `sync` module | builds `fields` (`level`, `message`, own spec fields) and calls `obs.emit` from its `finally` path; `SERVICE` constant |
| `shared/tests/envelope.py` | test helper: line checker installed by every function conftest (autouse `log_lines`), `sentinel_text(line)` |
| `shared/tests/test_obs.py` | envelope, EMF, `cold_start`, trace id, never-raise, recorder double, DB subsegment via real `db.connect` |

## Rules

- **One line per invocation**, from the existing `finally` path; never a second line, never `PutMetricData`, no
  timer. `emit` never raises (a failure loses the line, never the response or result).
- **Envelope** (spec 14 §Outputs): `emit` adds `timestamp` (RFC 3339 ms `Z`), `service`, `cold_start`,
  `aws_request_id`, `correlation_id` (`None`/`""` → `aws_request_id`), `xray_trace_id`. The caller passes `level`
  (`INFO`/`WARN`/`ERROR` — never `WARNING`) and `message`, and must **not** pass `function`, `awsRequestId`,
  `apiRequestId`, `eventId` (replaced keys).
- **correlation_id per function:** `admin`/`chatbot` `obs.api_request_id(event)`; `sync` upsert the EventBridge
  event `id` (string); other `sync` paths none; `post-confirmation` the `PutEvents` `Entries[0].EventId` only when
  `outcome` is `published`. EventBridge delivers the event with that id, so trigger and sync lines share it.
- **EMF:** `_aws` with namespace `aws-challenge`, one directive, dimension set `[["service"]]` only; a metric from
  `obs.METRICS` is listed when its key is in the line: `durationMs` (every line) and `sql_rows` (only chatbot, only
  `mode` `sql` + status 200, value = `rowCount`). That is 5 custom metrics (4 × `durationMs`, 1 × `sql_rows`).
- **Hygiene** (CLAUDE.md §7, unchanged): ids, counts, timings, classes only — never tokens, e-mail, names, attribute
  values, query or SQL text, rows, vectors, foreign exception text — in the line, a subsegment or an annotation.
- **X-Ray:** `aws_xray_sdk` imported in `obs.py` at module load, `context_missing="IGNORE_ERROR"`,
  `patch(["botocore"])` (local, no network) → Bedrock `InvokeModel`/`Converse` and EventBridge `PutEvents`
  subsegments. Import or configuration failure → `_recorder = None`, functions work without tracing. Loggers
  `aws_xray_sdk`, `botocore` at `WARNING`. No annotations and no metadata are written (spec allows at most `service`,
  `mode`, `status`; Lambda's own segment cannot be annotated, and none are needed for the checks).
- **DB subsegment:** name `aws-challenge-db`, namespace `remote`, `sql` = `{"database_type": "PostgreSQL", "url":
  "<DB_PROXY_ENDPOINT>:5432/<DB_NAME>"}` only (never user, token, `sanitized_query`). An error marks it fault with a
  `cause` whose exception carries the **class name only** (an empty stand-in exception of the same name — the SDK
  would otherwise record `str(exception)`). A Bedrock call during an open DB phase (`embed-missing`) nests under it.
- Without a segment (local tests, tracing off) `begin_subsegment` returns `None` and everything is a no-op.

## Dependencies and packaging

- `aws-xray-sdk==2.16.0` + `wrapt==2.5.2` in the `requirements.txt` of **all four** functions and in
  `lambdas/requirements-dev.txt`; `botocore` comes from the runtime. The X-Ray SDKs are in maintenance mode, end of
  support 2027-02-25 (R-23; successor: OpenTelemetry/ADOT).
- `package.py` passes `--platform any` so pip picks the pure `py3-none-any` wrapt wheel (on Windows it would take
  `cp312-win_amd64`); wrapt falls back to its pure-Python implementation. The `.pyd`/`.so` check stays.
- `post-confirmation` cold start grows by the SDK import (local indication in T06-01 Notes; measured on AWS by
  T06-03 against the 5 s Cognito limit, R-02).

## Tests

```powershell
.venv\Scripts\python -m pytest lambdas/shared lambdas/<function>
```

- Every function conftest has the autouse fixture `log_lines` (`envelope.install`): it replaces the `print` used by
  `obs.py` with a checker that validates **every** line any test writes (envelope keys and types, no replaced key,
  EMF directive exactly as spec 14 for that service) and fails the test at teardown; the line is still printed, so
  `capsys` assertions work unchanged.
- "Value not logged" checks use `envelope.sentinel_text(line)` (drops `timestamp`, `_aws`, `cold_start`, whose
  digits could match short sentinels by chance).
- Tracing: `monkeypatch.setattr(obs, "_recorder", RecorderDouble())` records subsegments (`test_obs.py`); a broken
  recorder (`object()`) must leave every function's response and line unchanged. No test needs an X-Ray daemon.

## Adding a metric, dimension or field

1. Spec 14 §Outputs first (architect + owner): each (metric, dimension set) pair is one billed custom metric
   (≈ $0.30 per metric-month while published; design §Cost, free tier of the shared account may be used up).
2. Add it to `obs.METRICS` (metric) or the caller's `fields` (key), the checker table in `shared/tests/envelope.py`,
   and a test; the T06-02 saved queries and AC-14.13 count change with it.
