# Spec 14 — Observability: log envelope + EMF, X-Ray tracing, Logs Insights, error alarm

Requirements: [week-06](../requirements/week-06-logging.md) task, W6-G1 … W6-G3, S1 … S6 · Design:
[observability](../design/observability.md) §1–§7 (Accepted) · ADR-012 (revised, Accepted), ADR-023 (Accepted), ADR-003,
ADR-015
Tasks: T06-01, T06-02, T06-03, T06-04

Status: per the owner's answers of 2026-11-27 — [Q-24](../RISKS.md#q-24) A, [Q-25](../RISKS.md#q-25) A,
[Q-26](../RISKS.md#q-26) A, [Q-27](../RISKS.md#q-27) (access log yes, throttling no) — with the owner's directive
"maximum economy of resources and money": 5 EMF metrics, retention 7 days, one alarm, Live Tail ≤ 5 min, X-Ray default
sampling. Conventions: CLAUDE.md §7 (logging hygiene); function-specific log fields
stay in specs 06, 07, 08, 10, 11, 12 — this spec is the single home of the **envelope**, the **EMF block**, the trace
names, the saved queries, the access-log format and the alarm.

## Purpose

Every Lambda function (`admin`, `chatbot`, `sync`, `post-confirmation`) writes one structured JSON line per invocation
in one common format, with EMF metrics in the same line; Lambda stores it as JSON log; X-Ray traces each invocation
with its database and AWS calls; Logs Insights answers the standard questions in under 2 s; an alarm reports errors at
≥ 1 per second over 5 minutes.

## Inputs

| Input | Source | Used for |
|---|---|---|
| `context.aws_request_id`, `context.function_name` | Lambda context | `aws_request_id` |
| `event.requestContext.requestId` (string) | HTTP API payload 2.0 (`admin`, `chatbot`) | `correlation_id` |
| `event.id` (string) of a `UserConfirmed` event | EventBridge (`sync`) | `correlation_id` |
| `Entries[0].EventId` of the `PutEvents` response | EventBridge (`post-confirmation`) | `correlation_id` |
| env `_X_AMZN_TRACE_ID` (`Root=1-…;Parent=…;Sampled=…`) | Lambda runtime (active tracing) | `xray_trace_id` |
| execution-environment state | module level of `obs.py` | `cold_start` |

No new environment variable, no configuration value: `service` and the namespace are code constants.

## Outputs

### Log line envelope (every line of every function)

One JSON object per invocation, printed to stdout as a single line (`separators=(",", ":")`), keys in any order:

| Key | Type | Rule |
|---|---|---|
| `timestamp` | string | RFC 3339 UTC with milliseconds and `Z`, e.g. `2026-11-26T10:15:00.123Z`; time the line is written |
| `level` | string | `INFO` (success, ignored), `WARN` (client error 4xx, rejected event, Bedrock warning of `embed-missing`), `ERROR` (status ≥ 500, function error, `publish_failed`, `UNSUPPORTED_EVENT`) — same mapping as today with `WARNING` renamed `WARN` |
| `message` | string | unchanged per function spec |
| `service` | string | exactly `admin`, `chatbot`, `sync` or `post-confirmation` |
| `cold_start` | boolean | `true` for the first invocation handled by the execution environment (module loaded), `false` afterwards |
| `aws_request_id` | string \| null | `context.aws_request_id` |
| `correlation_id` | string \| null | `admin`/`chatbot`: `requestContext.requestId` if a non-empty string, else `aws_request_id`. `sync`: the event `id` for a `UserConfirmed` event, else (`action` invokes, unsupported events) `aws_request_id`. `post-confirmation`: the `EventId` of the published event when `outcome` is `published`, else `aws_request_id` |
| `xray_trace_id` | string \| null | the `Root=` value of `_X_AMZN_TRACE_ID` (e.g. `1-6745a1b2-…`), `null` when the variable is absent or has no `Root` |

**Replaced keys** (all function specs): `function` → `service`; `awsRequestId` → `aws_request_id`; `apiRequestId`
(specs 08, 12) and `eventId` (spec 07) → `correlation_id`. Every other field of specs 06, 07, 08, 10, 11, 12 keeps its
name, type and rule. **Forbidden in every line, trace and metric** (unchanged, CLAUDE.md §7): tokens, the
`Authorization` header, passwords, connection strings, e-mail, names, attribute values, query text, SQL text, row
values, vectors, `str()` of a foreign exception.

### EMF block (in the same line)

Key `_aws` = `{"Timestamp": <epoch ms of the line>, "CloudWatchMetrics": [<directives>]}`. Namespace `aws-challenge`.
The metric value is the top-level key of the same name; the dimension value is the top-level key `service`.

| Function | Directives (`Dimensions` → `Metrics`) |
|---|---|
| `admin`, `chatbot`, `sync`, `post-confirmation` (every line) | `[["service"]]` → `durationMs` (Milliseconds) |
| `chatbot`, `mode` `sql` and `status` 200 | additionally `sql_rows` (Count) in the same `[["service"]]` directive; key `sql_rows` = `rowCount`; `sql_rows` is listed in the directive only when the key is present |

No other metric, unit, dimension or namespace; in particular no `mode` dimension (per-mode latency comes from Logs
Insights on the line's `mode` field — owner economy directive, 2026-11-27). Resulting custom metrics (**5**, ≤ 10):
`durationMs` × service ∈ {admin, chatbot, sync, post-confirmation}; `sql_rows` × chatbot. Metrics are emitted only
inside invocation lines — no timer, no extra line, no `PutMetricData` call.

### Traces (X-Ray, Q-25 A)

| Element | Rule |
|---|---|
| Function segments | Lambda active tracing on all four functions (created by Lambda); default sampling (not configurable for Lambda), no custom sampling rule, X-Ray group or X-Ray Insights |
| AWS calls | `aws-xray-sdk` patches `botocore` at module import → subsegments for `bedrock-runtime` (`InvokeModel`, `Converse`) and `events` (`PutEvents`) |
| Database | one subsegment per DB phase (from `db.connect` to the last statement of the invocation): name `aws-challenge-db`, namespace `remote`, `sql` = `{"database_type": "PostgreSQL", "url": "<DB_PROXY_ENDPOINT>:5432/<DB_NAME>"}` — never `sanitized_query`, user, token or values; an exception inside marks the subsegment fault/error with the class name only |
| Annotations | at most `service`, `mode` (chatbot), `status` (API functions); no metadata |
| No segment | (local tests, tracing off) every tracing call is a no-op; context-missing never raises or logs above `WARNING` |
| Libraries' loggers | `aws_xray_sdk` and `botocore` loggers at `WARNING` or higher |

### Lambda logging configuration (all four functions)

Log format **JSON**; application log level **INFO**; system log level **INFO**; log group `/aws/lambda/aws-challenge-<function>`
(unchanged), retention **7 days** (curriculum minimum ≥ 7 days, ARCHITECTURE §9; cheapest value that meets it).

### HTTP API access log (Q-27 A)

Stage `$default` of `aws-challenge-api`, destination log group `/aws/apigateway/aws-challenge-api` (retention 7 days),
format (one line, JSON):

```json
{"service":"api","correlation_id":"$context.requestId","requestTime":"$context.requestTime","routeKey":"$context.routeKey","status":"$context.status","responseLatency":"$context.responseLatency","integrationLatency":"$context.integrationLatency","integrationStatus":"$context.integrationStatus","integrationErrorMessage":"$context.integrationErrorMessage","userSub":"$context.authorizer.claims.sub"}
```

No source IP, user agent, token or query string.

### Saved Logs Insights queries (folder `aws-challenge`)

Log groups of each query: the four `/aws/lambda/aws-challenge-*` groups and `/aws/apigateway/aws-challenge-api`.

| Name | Query |
|---|---|
| `aws-challenge/errors` | `fields @timestamp, service, level, message, correlation_id, errorClass, status \| filter level in ["ERROR", "WARN"] or status >= 500 \| sort @timestamp desc \| limit 100` |
| `aws-challenge/request` | `fields @timestamp, service, level, message, status, durationMs, xray_trace_id \| filter correlation_id = "REPLACE_ME" \| sort @timestamp asc` |
| `aws-challenge/latency` | `filter ispresent(durationMs) \| stats count(*) as n, avg(durationMs) as avgMs, pct(durationMs, 95) as p95Ms, max(durationMs) as maxMs by service, mode, cold_start` (`mode` is empty for all but `chatbot`) |

### Alarm (Q-26 A)

| Setting | Value |
|---|---|
| Name | `aws-challenge-errors`; tags `project`, `env`, `owner` |
| `m1` | `AWS/ApiGateway` `5xx`, dimension `ApiId` = the HTTP API id (ENVIRONMENT.md), statistic Sum, period 300 s |
| `m2` | `AWS/Lambda` `Errors`, dimension `FunctionName` = `aws-challenge-sync`, Sum, 300 s |
| Expression | `e = m1 + m2` (FILL not used; missing data handled by the alarm) |
| Condition | `e >= 300` (= 1 error/s over 5 min), datapoints 1 of 1, missing data **not breaching** |
| Action | in `ALARM`: SNS topic `aws-challenge-alerts` (one e-mail subscription, confirmed); no `OK` action |

## Behaviour

1. Each handler builds its line as today and passes it through the shared wrapper (`lambdas/shared/obs.py`), which adds
   the envelope and the EMF block and prints it once, from the existing `finally` path. A wrapper failure never changes
   the response or the function result (the line may then be missing; the error is swallowed).
2. `cold_start` is a module-level flag of `obs.py`: the first line of the environment reads `true` and sets it to
   `false`.
3. `post-confirmation` reads `EventId` from the `PutEvents` response; the `sync` line of the same user carries the same
   value as `correlation_id` (EventBridge delivers the event with that `id`).
4. Tracing: `patch(["botocore"])` runs once at import; the DB subsegment wraps the code between `db.connect()` and
   `db.close_quietly()`; Bedrock and EventBridge subsegments come from the patch. Without an active segment nothing is
   recorded and nothing fails.
5. `package.py` installs requirements with `--platform any --python-version 3.12 --only-binary=:all: --no-deps` and
   still fails on any `.pyd`/`.so`.

## Edge Cases / Failure Modes

| Case | Behaviour |
|---|---|
| No `requestContext.requestId` (hand-made API event) | `correlation_id` = `aws_request_id` |
| EventBridge event without string `id` | `correlation_id` = `aws_request_id` |
| `PutEvents` failed or raised | `correlation_id` = `aws_request_id`, `outcome` `publish_failed`, `level` `ERROR` |
| `_X_AMZN_TRACE_ID` absent or malformed | `xray_trace_id` null |
| Tracing off / no X-Ray permission | function works; traces missing (role check in T06-02) |
| SDK subsegments not delivered from the VPC (no egress) | function works; map lacks DB/Bedrock nodes → R-22 fallback (on-demand X-Ray interface endpoint) |
| Bedrock endpoint absent | unchanged (502 / `embedding` failed); Bedrock subsegment marked fault |
| Line written before `mode` is known (401/403/404/400) | `durationMs` only, no `sql_rows` |
| SQL path rejected by the guard or failing | no `sql_rows` (only status 200 emits it) |
| Lambda log level filter | lines carry `timestamp` + `level`, so `INFO`/`WARN`/`ERROR` lines all pass at INFO |
| Unhandled exception in `sync` | the wrapper line (`ERROR`) plus Lambda's JSON error record with our own `errorMessage` |
| Cognito 5 s limit (`post-confirmation`) | SDK import adds start-up time; measured (AC-14.20), R-02 |

## Acceptance Criteria

AC-14.1 … AC-14.7 are verified locally (pytest, zip builds); the rest from owner evidence (console screenshots, log
events, emails — account id masked, no token values). Agents have no AWS access (CLAUDE.md §3.11).

- [ ] AC-14.1 `pytest`: every log line of every function (each success, client-error, failure and dispatch path already
  tested in specs 06/07/08/10/11/12) contains `timestamp` (RFC 3339, `Z`), `level` ∈ {`INFO`,`WARN`,`ERROR`},
  `message`, `service` (the function's constant), `cold_start` (bool), `aws_request_id`, `correlation_id`,
  `xray_trace_id`, and none of `function`, `awsRequestId`, `apiRequestId`, `eventId`; the line is one JSON object on one
  line (W6-G1, S1)
- [ ] AC-14.2 `pytest`: `correlation_id` follows every rule and fallback of §Outputs (API request id, EventBridge `id`,
  `PutEvents` `EventId`, `aws_request_id` fallbacks); `xray_trace_id` parsed from a sample `_X_AMZN_TRACE_ID`, null
  without it
- [ ] AC-14.3 `pytest`: `cold_start` is `true` for the first line after (re)loading the module and `false` for the next
- [ ] AC-14.4 `pytest`: the `_aws` block matches §Outputs exactly for each function and chatbot case (namespace, units,
  dimension set `[["service"]]` only, `sql_rows` only for `sql` + 200); the set of (metric, dimensions) over all tests
  has exactly the 5 members of §Outputs (S3)
- [ ] AC-14.5 `pytest`: a sentinel test feeds a token, an e-mail, a name, a query text, a SQL text and a row value
  through each function and asserts none appears in the line, in a recorded subsegment (`sql` has only
  `database_type`/`url`) or in an annotation
- [ ] AC-14.6 `pytest`: with no X-Ray segment and with a failing recorder, every function returns the same response as
  without tracing and writes its line; the DB subsegment is opened and closed around the DB phase (recorder double);
  `botocore` is patched at import
- [ ] AC-14.7 `pytest` green for `lambdas/shared`, all four functions and `lambdas/tests` (counts ≥ Week 5 counts);
  `package.py` builds four zips with `--platform any`, no `.pyd`/`.so`, `aws-xray-sdk` and `wrapt` from `py*-none-any`
  wheels; files, bytes and SHA-256 recorded
- [ ] AC-14.8 All four functions: log format JSON, application level INFO, system level INFO; retention 7 days on the
  four log groups (owner screenshots) (S2)
- [ ] AC-14.9 After the uploads: one line per function shown in Logs Insights as parsed JSON (fields `service`,
  `correlation_id`, `cold_start` discovered; not nested in a `message` string — R-10), at least one `cold_start` `true`
  per function, and `platform.report` records in JSON (owner screenshot) (W6-G1, S2)
- [ ] AC-14.10 Live Tail on the four Lambda log groups shows the lines of a request made during the session; session
  stopped afterwards (owner screenshot with duration ≤ 5 min) (S4)
- [ ] AC-14.11 The three saved queries of §Outputs exist with the exact names and log groups (owner screenshot) (S4)
- [ ] AC-14.12 W6-G2: each saved query over the last 1 hour after the T06-03 traffic returns ≥ 1 row and the console
  statistics show "… scanned in *t* s" with t < 2.0 (three owner screenshots)
- [ ] AC-14.13 CloudWatch Metrics, namespace `aws-challenge`: the `durationMs` metrics for the four services and
  `sql_rows` for chatbot have data points from the session; no other metric or dimension set in the namespace (5 in
  total) (owner screenshot) (S3)
- [ ] AC-14.14 Correlation: for one `POST /chat` from the SPA, `aws-challenge/request` with its `correlation_id` returns
  the access-log line (`service` `api`) and the `chatbot` line; the line's `xray_trace_id` opens that trace in the X-Ray
  console; for one confirmed test user, the `post-confirmation` and `sync` lines share one `correlation_id` (owner
  screenshots) (G8)
- [ ] AC-14.15 Active tracing on all four functions; each role grants `xray:PutTraceSegments` and
  `xray:PutTelemetryRecords` (console-added policy or `AWSXRayDaemonWriteAccess`) and nothing broader for X-Ray
  (owner screenshots) (S5)
- [ ] AC-14.16 W6-G3 as decided by Q-25: the X-Ray trace map after the session shows the four functions, the
  `aws-challenge-db` node (PostgreSQL) linked from `admin`, `chatbot`, `sync`, a Bedrock Runtime node from `chatbot`
  (and `sync` if it called Bedrock), EventBridge from `post-confirmation`; Browser, CloudFront and API Gateway are absent
  as recorded in the deviation (owner screenshot)
- [ ] AC-14.17 Alarm `aws-challenge-errors` configured exactly as §Outputs (metrics, expression, 300 s, ≥ 300, 1 of 1,
  missing data not breaching, SNS action, tags), state `OK`; topic `aws-challenge-alerts` with one confirmed e-mail
  subscription (owner screenshots) (S6)
- [ ] AC-14.18 Notification test: `aws cloudwatch set-alarm-state --alarm-name aws-challenge-errors --state-value ALARM
  --state-reason "T06-03 test"` from CloudShell → e-mail received; the alarm returns to `OK` at the next evaluation
  (owner screenshot of the mail and the history) (S6)
- [ ] AC-14.19 HTTP API stage `$default`: access logging to `/aws/apigateway/aws-challenge-api` with exactly the format
  of §Outputs; a request produces one JSON line whose `correlation_id` equals the Lambda line's (owner screenshots)
- [ ] AC-14.20 Regression on AWS after the uploads: `GET /admin` as admin → 200; `POST /chat` vector → 200 with 5 rows
  and `sql` mode → 200; sync `{"action":"status"}` → `current` 2, no pending; a new test user confirmed in the console →
  row in `users` (via `GET /admin` `total` + 1) and the `post-confirmation` `durationMs` incl. init below 5 000 ms
  (R-02); no response field changed (owner evidence)
