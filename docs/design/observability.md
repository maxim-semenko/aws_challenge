# Design — Observability: one JSON + EMF log format, X-Ray tracing, Logs Insights, error alarm

Status: **Accepted** (owner, 2026-11-27). Drafted 2026-11-26; on acceptance the owner answered
[Q-24](../RISKS.md#q-24) A, [Q-25](../RISKS.md#q-25) A, [Q-26](../RISKS.md#q-26) A and [Q-27](../RISKS.md#q-27)
(access log yes, throttling no) — "agree with the recommendations, keeping maximum economy of resources and money".
The economy directive is applied below: 5 EMF metrics (no `mode` dimension), retention 7 days, one alarm, Live Tail
≤ 5 min, X-Ray default sampling. Options marked *(decided: Q-xx)* are the owner's answers.
Requirements: [week-06](../requirements/week-06-logging.md) task, W6-G1 … W6-G3, S1 … S6 ·
Spec: [14-observability](../specs/14-observability.md)
Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) §0.6, §3.3, §9, ADR-003, ADR-012 (revised, Accepted), ADR-015,
ADR-020, ADR-023 (Accepted), goal G8
Related design: [semantic-search](semantic-search.md) §7 (chatbot log line), [user-sync](user-sync.md) (trigger and
sync log lines), [admin-api](admin-api.md) (admin log line)

## Problem Statement

Week 6 asks for one log format (JSON + EMF) and X-Ray tracing for all functions, plus alerts. Goals: every Lambda writes
structured logs with `level`, `service` and `correlation_id` (W6-G1); a Logs Insights query returns a result in under
2 s (W6-G2); the X-Ray map shows Browser → CloudFront → API Gateway → Lambda → RDS (W6-G3). Steps: Powertools logger or
an own JSON wrapper with `cold_start` and `aws_request_id` (S1); "JSON structured logs" in the Lambda settings (S2); EMF
custom metrics (ms, `sql_rows`) (S3); Live Tail and Insights queries (S4); X-Ray tracing in every Lambda and in API
Gateway (S5); a CloudWatch alarm on errors ≥ 1 RPS over 5 min (S6). Facts that shape the design:

1. **Starting point.** All four functions (`admin`, `chatbot`, `sync`, `post-confirmation`) already print exactly one
   JSON line per invocation (`print(json.dumps(...))`) with `level`, `message`, `function`, `awsRequestId`,
   `durationMs`, `outcome` and function fields (specs 06, 07, 08, 10, 11, 12). Missing for S1/W6-G1: `service`,
   `cold_start`, `correlation_id`, a `timestamp`; the names `aws_request_id`/`correlation_id` differ.
2. **Lambda JSON log format (S2), AWS docs checked 2026-11-26:** with log format *JSON* the Python runtime formats only
   records of the standard `logging` module as JSON (`timestamp`, `level`, `message`, `logger`, `requestId`); output of
   `print` is captured as is, and "Lambda doesn't double-encode any logs that are already JSON encoded". Application
   log-level filtering works for own JSON lines when they contain a `level` key **and** a valid RFC 3339 `timestamp`
   (otherwise Lambda assigns `INFO`). The platform lines `START`/`END`/`REPORT` become JSON records
   (`platform.start`, `platform.report`). So our own JSON line passes through unchanged — **no double wrapping (R-10)** —
   if it carries `timestamp` and `level`.
3. **HTTP API has no X-Ray tracing** — "AWS X-Ray tracing: REST API yes, HTTP API no" (API Gateway "Choose between REST
   APIs and HTTP APIs", checked 2026-11-26). CloudFront emits no X-Ray segments, and the browser appears only with
   client-side instrumentation (CloudWatch RUM). W6-G3's nodes *Browser*, *CloudFront* and *API Gateway* therefore
   cannot appear with the accepted HTTP API (ADR-003). → [Q-25](../RISKS.md#q-25).
4. **Lambda active tracing alone** records two nodes per function (`AWS::Lambda`, `AWS::Lambda::Function`). Downstream
   nodes (RDS, Bedrock, EventBridge) need instrumentation in code. The X-Ray SDK for Python patches `botocore` and
   `pg8000` — but only `pg8000.connect` (DB-API); our code uses `pg8000.native.Connection`, so the database needs a
   manual *remote* subsegment. **The X-Ray SDKs are in maintenance mode since 2026-02-25, end of support
   2027-02-25** (X-Ray docs); AWS recommends OpenTelemetry. Lambda docs: enabling active tracing in the console adds
   `xray:PutTraceSegments`/`PutTelemetryRecords` to the role; sampling is 1 request/s + 5 %, not configurable.
5. **Packaging.** `aws-xray-sdk` 2.16.0 is a pure wheel (≈ 105 kB) that requires `wrapt` and `botocore` (runtime).
   `wrapt` 2.5.2 has a `py3-none-any` wheel, but on Windows pip picks `cp312-win_amd64` → `package.py` stops ("not pure
   Python"); with `--platform any` pip picks the pure wheel (checked locally 2026-11-26).
   `aws-lambda-powertools` 3.41.0 is a pure wheel (≈ 1.0 MB, core deps `jmespath`, `typing-extensions`); its Tracer
   needs the same `aws-xray-sdk`.
6. **Errors.** `admin` and `chatbot` catch every exception and return 4xx/5xx **responses**, so the Lambda `Errors`
   metric stays 0 for them; only `sync` raises (DB errors, unsupported events); `post-confirmation` never raises. The
   AWS/Lambda `Errors` metric without a `FunctionName` dimension sums **every function of the shared corporate
   account** — unusable.
7. **Shared corporate account.** Free tiers (10 custom metrics, 10 alarms, 1 800 Live Tail minutes) are per account and
   may already be used by other teams → plan with list prices. Never touch foreign resources.
8. **Deferred to Week 6 by the owner (2026-11-17, ADR-018):** the HTTP API access log (JSON) and stage throttling
   (ARCHITECTURE §3.3). The curriculum names neither. → [Q-27](../RISKS.md#q-27).
9. **Endpoint.** The `bedrock-runtime` endpoint currently exists (ENVIRONMENT.md, kept by the owner); the T06-03
   session can use it for chatbot/sync traffic and delete it afterwards (ADR-020).

## Proposed Solution

```mermaid
flowchart LR
    B[Browser SPA] -->|HTTPS| CF[CloudFront / Amplify]
    B -->|"Bearer JWT"| API[HTTP API<br/>access log JSON — Q-27]
    API -->|requestId = correlation_id| LA[admin]
    API --> LC[chatbot]
    COG[Cognito] --> LP[post-confirmation]
    LP -->|PutEvents, EventId = correlation_id| EB[EventBridge] --> LS[sync]
    LA & LC & LS -->|remote subsegment| DB[(aws-challenge-db<br/>via RDS Proxy)]
    LC & LS -->|botocore subsegment| BR[Bedrock Runtime]
    LA & LC & LS & LP -.->|1 JSON line + EMF / invocation| CW[CloudWatch Logs<br/>→ Metrics aws-challenge]
    LA & LC & LS & LP -.->|active tracing + SDK| XR[X-Ray]
    CW --> AL[Alarm aws-challenge-errors → SNS e-mail — Q-26]
    classDef none stroke-dasharray: 5 5
    class CF,API none
```

Dashed nodes: in the request path, but **not** in the X-Ray map (fact 3).

### 1. Log format: own JSON wrapper `lambdas/shared/obs.py` *(decided: Q-24 A — ADR-012 revised)*

Keep the existing "one JSON line per invocation, printed to stdout" design and move its common part into one shared
module (copied into every zip by `package.py`, zero dependencies). Every line gets a fixed **envelope**; the function
fields of specs 06/07/08/10/11/12 stay. Field contract (single home): [spec 14](../specs/14-observability.md) §Outputs.

| Envelope field | Value |
|---|---|
| `timestamp` | RFC 3339 UTC with milliseconds (`2026-11-26T10:15:00.123Z`) — needed for Lambda level filtering (fact 2) |
| `level` | `INFO` / `WARN` / `ERROR` (Lambda level names; `WARNING` → `WARN`) |
| `message` | unchanged: fixed text or the function's own error code |
| `service` | `admin`, `chatbot`, `sync`, `post-confirmation` (code constant; replaces `function`) |
| `cold_start` | `true` on the first invocation of the execution environment, else `false` |
| `aws_request_id` | `context.aws_request_id` (replaces `awsRequestId`) |
| `correlation_id` | API functions: `requestContext.requestId` of the HTTP API (= access-log `requestId`; replaces `apiRequestId`); `sync` for `UserConfirmed`: the EventBridge event `id` (replaces `eventId`); `post-confirmation`: the `EventId` returned by `PutEvents` (so trigger and sync lines share one id), else `aws_request_id`; direct invokes (sync Test tab): `aws_request_id` |
| `xray_trace_id` | `Root=` value of `_X_AMZN_TRACE_ID`, `null` when absent — jump from a log line to its trace |

Envelope names are snake_case exactly as the curriculum writes them (S1, W6-G1); function fields stay camelCase
(`durationMs`, `userSub`, …). CLAUDE.md §7 "Logging" names the new correlation fields (owner-approved edit, 2026-11-27).
Logging hygiene is unchanged: never tokens, passwords, connection strings, e-mail, names, attribute values, query text,
SQL text, row values or vectors (length/hash only).

Why not Powertools (Q-24 B/C): same result for S1 with one more 1 MB dependency (or a layer per function = console
work), different built-in names (`function_request_id`, not `aws_request_id`) that need a formatter, and a rewrite of
every log call into `logger.info(..., extra=...)` plus a second EMF/metrics object — while we already emit one complete
line. The wrapper is ≈ 80 lines with unit tests.

### 2. Lambda "JSON structured logs" (S2) — console setting per function

All four functions: *Configuration → Monitoring and operations tools → Logging configuration*: **Log format JSON**,
**application log level INFO**, **system log level INFO** (keeps `platform.report` with `initDurationMs`), log group
unchanged (`/aws/lambda/<function>`), retention **7 days** — the curriculum minimum (ARCHITECTURE §9) and the cheapest
value that meets it; nothing in Week 6 needs older logs (W6-G2 uses the last hour, evidence is screenshots). Effect: our lines pass unchanged and are
filtered by their `level`; `START`/`END`/`REPORT` become JSON records; an unhandled exception (only `sync` raises)
becomes a JSON `ERROR` record with `errorType`/`errorMessage` (our own messages, never foreign text — unchanged rule).
The code never uses the `logging` module for its own line, so no double format can occur; library loggers
(`aws_xray_sdk`, `botocore`) are set to `WARNING`+ so they stay quiet.

### 3. EMF custom metrics (S3) — inside the same line

EMF is a JSON log line with an `_aws` block; CloudWatch extracts the metrics at ingestion (no API call, no network path
needed from the VPC). The wrapper adds the `_aws` block to the one existing line, so there is still **one line per
invocation**. Namespace **`aws-challenge`**; each (metric, dimension set) pair is one custom metric:

| Metric (key in the line) | Unit | Dimension sets | From | Custom metrics |
|---|---|---|---|---|
| `durationMs` (the existing field = "ms" of S3) | Milliseconds | `[service]` | every line of every function | 4 |
| `sql_rows` | Count | `[service]` | `chatbot`, `mode` `sql`, status 200 (= `rowCount`) | 1 |

Total **5 ≤ 10**, one dimension (`service`). Economy (owner, 2026-11-27): the draft's `[service, mode]` set (+2 metrics)
is dropped — per-mode latency comes from the `aws-challenge/latency` query on the line's `mode` field. Metrics exist
only in invocation lines (no timer, no extra line, no `PutMetricData`), so an idle hour publishes nothing and costs
nothing. No error metric (the alarm uses AWS metrics, §6), no cold-start metric (`cold_start` is queryable in Insights).
A new metric or dimension needs a spec change (cost: §Cost).

### 4. Live Tail and Logs Insights (S4, W6-G2)

- **Saved queries** (free), folder `aws-challenge`, each over the four log groups (plus the API access log group with
  Q-27 A): `aws-challenge/errors` (lines with `level` `ERROR`/`WARN`, newest first), `aws-challenge/request` (all lines
  of one `correlation_id`, parameter edited in place), `aws-challenge/latency` (`durationMs` avg / p95 / max and count by
  `service`, `mode`, `cold_start`). Exact query text: spec 14 §Outputs.
- **W6-G2 "< 2 s" definition:** each saved query, run in the console over the last **1 hour** after the test traffic,
  shows "… records scanned in *t* s" with **t < 2.0** (console statistics line, screenshot). Volumes are tiny, so this is
  expected; a query over a long range is not part of the goal.
- **Live Tail:** one short session on the four log groups during the T06-03 traffic, stopped right after the check
  (≤ 5 min; billed per minute beyond the account's free tier).

### 5. X-Ray (S5, W6-G3) *(decided: Q-25 A — ADR-023)*

- **Active tracing** on all four functions (console toggle; the console adds the X-Ray write permissions to each role —
  the runbook verifies them, `AWSXRayDaemonWriteAccess` attached manually if missing). Default sampling (Lambda's
  1 request/s + 5 %, not configurable); no custom sampling rule, X-Ray group or X-Ray Insights.
- **X-Ray SDK for Python** (`aws-xray-sdk`, pinned with `wrapt`) in every zip: `patch(["botocore"])` at import (no
  network call) → subsegments for Bedrock (`InvokeModel`, `Converse`) and EventBridge (`PutEvents`); one **remote
  subsegment `aws-challenge-db`** (namespace `remote`, `sql.database_type` `PostgreSQL`, `sql.url` = proxy host without
  credentials, **never the SQL text**) around each DB phase (connect + statements) → a database node. Context missing
  (local tests, no segment) is ignored, never an error; a tracing failure never changes a response.
- `package.py` installs with `--platform any` in addition to `--python-version 3.12` so pip chooses pure wheels (fact 5);
  the "no `.pyd`/`.so`" check stays.
- **Expected map:** `Client → aws-challenge-admin / aws-challenge-chatbot / aws-challenge-sync /
  aws-challenge-post-confirmation` (Lambda service + function nodes) `→ aws-challenge-db` (PostgreSQL) and `→ Bedrock
  Runtime`, `post-confirmation → EventBridge` (whether the trace continues into `sync` through EventBridge is checked,
  not required).
- **Deviation from W6-G3 (accepted by the owner 2026-11-27, ARCHITECTURE §2):** the nodes Browser, CloudFront and API Gateway cannot be shown
  with an HTTP API (fact 3). The correlation API Gateway → Lambda is provided by the logs instead: access-log
  `requestId` = Lambda `correlation_id` (Q-27 A), Lambda `xray_trace_id` → trace.
- **S5 "in API Gateway":** not possible for HTTP APIs; recorded as part of the same deviation.

### 6. Alarm "errors ≥ 1 RPS over 5 min" (S6) *(decided: Q-26 A)* — the only alarm

- **Errors** = HTTP API `5xx` of `aws-challenge-api` (covers every 5xx of `admin`/`chatbot`, including crashes and
  timeouts) **+** Lambda `Errors` of `aws-challenge-sync` (the only function that raises). Metric math `e = m1 + m2`,
  statistic Sum, period 300 s.
- **≥ 1 RPS over 5 min = ≥ 300 errors in one 300 s period**: threshold `e ≥ 300`, 1 of 1 datapoints, missing data
  *not breaching*. Alarm `aws-challenge-errors`, tags `project`/`env`/`owner`.
- **Action:** SNS standard topic `aws-challenge-alerts` with one e-mail subscription (address chosen by the owner,
  confirmed by mail). Notification test without load: the owner forces the state with
  `aws cloudwatch set-alarm-state` from CloudShell (owner action, CLAUDE.md §3.11), then it returns to `OK`.
- `post-confirmation` is not in the expression: it never raises; its failures are `publish_failed` lines (found by the
  `errors` query).

### 7. Packaging and deployment

`admin`, `chatbot`, `sync`, `post-confirmation` zips all change (shared `obs.py`, new pins) → uploaded in **one T06-03
session**, which also produces the traffic for the checks while the existing `bedrock-runtime` endpoint is up. The
`post-confirmation` trigger gets a `requirements.txt` for the first time; its cold start must stay inside the 5 s
Cognito limit (R-02, re-measured).

## Alternatives Considered

| Topic | Option | Pros | Cons | Verdict |
|---|---|---|---|---|
| Logger (Q-24) | A: own wrapper `shared/obs.py` | zero deps; exact curriculum names; keeps the one-line design and existing tests; EMF in the same line | own code (≈ 80 lines + tests) | **recommended** |
| Logger (Q-24) | B: Powertools Logger + Metrics in each zip | AWS standard; `cold_start`, `correlation_id`, EMF built in | +1 MB per zip, 2 more pins; names differ (`function_request_id`); rewrite of every log call; metrics flushed as a second line | alternative |
| Logger (Q-24) | C: Powertools as AWS-managed Lambda layer | no zip growth | layer ARN per function and per version = console work ×4; local tests still need the package | alternative |
| EMF metrics | `[service]` only: `durationMs` ×4 + `sql_rows` = 5 | fewest metric-hours; S3 met; per-mode latency still in Insights | no per-mode CloudWatch graph | **chosen** (owner economy, 2026-11-27) |
| EMF metrics | + `[service, mode]` for chatbot = 7 (draft) | per-mode graph in Metrics | +2 billed metrics, not required by S3 | rejected |
| S2 interplay | `print` own JSON with `timestamp` + `level` | no double encoding (AWS docs); level filtering works | must always carry `timestamp` | **chosen** |
| S2 interplay | route the line through `logging` with `extra=` | runtime adds `requestId`, `logger` | runtime adds its own keys; harder to test; no gain | rejected |
| Tracing (Q-25) | A: active tracing + `aws-xray-sdk` (botocore patch + manual DB subsegment) | DB and Bedrock nodes (W6-G3 "→ RDS"); documented SDK; one console toggle per function | SDK in maintenance mode (EOS 2027-02-25, R-23); +2 pins; `package.py --platform any` | **recommended** |
| Tracing (Q-25) | B: active tracing only | zero code | map ends at the function — no RDS, no Bedrock; W6-G3 "→ RDS" not met | alternative (cheapest) |
| Tracing (Q-25) | C: own minimal subsegment emitter (UDP to the Lambda X-Ray daemon) | zero deps, no EOS | own wire-protocol code; only verifiable on AWS | alternative |
| Tracing (Q-25) | D: ADOT (OpenTelemetry) Lambda layer | AWS-recommended path; auto botocore | layer + exec-wrapper env per function (console ×4); slower cold start (trigger 5 s, R-02); no `pg8000` instrumentation either | rejected for Week 6 |
| Tracing | + CloudWatch RUM in the SPA for the Browser node | Browser node | ≈ $1 per 100 k events, RUM app monitor + Cognito identity pool (console), SPA change; the client trace still does not join the Lambda trace through an HTTP API (not verified) | rejected |
| Tracing | migrate to a REST API for the API Gateway node | API Gateway node | contradicts ADR-003, ≈ 3.5× price, new authorizer/CORS/routes; CloudFront/Browser still absent | rejected |
| Alarm metric (Q-26) | A: metric math HTTP API `5xx` + `sync` `Errors` | AWS metrics only, no code; covers crashes/timeouts | 2 alarm metrics (≈ $0.20/month) | **recommended** |
| Alarm metric (Q-26) | B: own EMF metric `errors` (all four functions, from `outcome`) | one metric for the whole chain incl. handled 500/502 and `publish_failed` | +1 custom metric; misses crashes before the line is written | alternative |
| Alarm metric | AWS/Lambda `Errors` without dimension | one metric | sums every function of the shared account | rejected |
| Alarm action (Q-26) | SNS topic + e-mail | real "alert"; SNS e-mail free tier | topic + subscription confirmation | **recommended** |
| Alarm action (Q-26) | none (state only) | least console work | nobody is notified | alternative |
| Access log (Q-27) | JSON access log on `$default` | correlation API GW → Lambda provable; deferred to Week 6 by the owner | console step; log group | **recommended** |
| Throttling (Q-27) | stage throttling 50 rps / burst 100 | cost guard (R-21) | not in the Week 6 curriculum | **not in Week 6** (recommended) |
| Live Tail | short session during T06-03 (≤ 5 min) | S4 literally | billed per minute beyond free tier | **chosen** |
| Retention | 7 days | curriculum minimum, cheapest | older logs gone after a week | **chosen** (owner economy, 2026-11-27) |
| Retention | 14 days (draft) | longer look-back | 2× stored volume; nothing needs it | rejected |

## API Design

No API change: no route, request or response field changes (ADR-018). Observable contract = log line envelope, EMF
block, saved queries, trace names, alarm — field level in [spec 14](../specs/14-observability.md). The HTTP API access
log format (Q-27 A) is fixed there too.

## Affected Components

- **Tasks:** T06-01 (backend: wrapper, EMF, X-Ray SDK, all four functions), T06-02 (devops: console set-up — log format,
  retention, active tracing, access log, saved queries, SNS + alarm), T06-03 (devops: upload session, traffic, Live
  Tail, Insights timings, X-Ray map, alarm test), T06-04 (tester: acceptance) — [PLAN.md](../PLAN.md).
- **Repository:** `lambdas/shared/obs.py` (+ tests), `lambdas/shared/db.py` (DB subsegment hook), the four handlers and
  `sync` modules (envelope + EMF), `requirements.txt` of all four functions (+ `aws-xray-sdk`, `wrapt`),
  `lambdas/requirements-dev.txt`, `lambdas/package.py` (`--platform any`) and `lambdas/tests`.
- **AWS (owner, runbooks):** logging config ×4, retention, active tracing ×4 (+ role check), HTTP API access log + log
  group (Q-27), 3 saved queries, SNS topic + subscription, 1 alarm; 4 zip uploads.
- **Skills (ownership rule):** new `observability` (envelope, EMF table, tracing helper, queries, alarm, how to add a
  metric); updates `python-lambda` (log line section, `--platform any`, new pins), `admin-api`, `chatbot-api`,
  `user-sync`, `bedrock-embeddings` (log-line pointers), `http-api-jwt` (access log).
- **Docs:** specs 02, 06, 07, 08, 10, 11, 12 get a pointer note (envelope names per spec 14); ARCHITECTURE §1.1, §2,
  §3.3, §9, §12, ADR-012, ADR-023; ENVIRONMENT.md (new resources, by T06-02/T06-03); CLAUDE.md §4/§7 (owner edit).

## Security Considerations

- **No new data in logs or traces:** envelope fields are ids and timings; DB subsegments carry no SQL text or values;
  the botocore patch records operation names, not request bodies (Bedrock prompt and embedding text never in a trace);
  no X-Ray annotation or metadata with user data (only `service`, `mode`, `status` allowed).
- **Least privilege:** each role gets only `xray:PutTraceSegments`, `xray:PutTelemetryRecords` (resource `*`, the only
  form the API supports). No CloudWatch/SNS permission for any function (EMF goes through the log stream).
- **No public exposure:** no new endpoint, route or SG rule. SNS topic policy default (account only); one e-mail
  subscriber.
- **VPC:** X-Ray segments of a VPC function are sent by the Lambda platform; whether SDK subsegments arrive without
  egress is verified in T06-03 ([R-22](../RISKS.md#2-risk-register); fallback: on-demand X-Ray interface endpoint).
- **Shared account:** only resources named `aws-challenge-*`; alarm/metrics never aggregate foreign functions (fact 6).
- **Supply chain:** `aws-xray-sdk` (AWS, maintenance mode) and `wrapt` pinned, pure wheels, hashes of the zips recorded.

## Cost

eu-west-1 list prices, re-check on the pricing pages; free tiers of the shared account may be used up (fact 7).

| Item | Cost |
|---|---|
| CloudWatch alarm, metric math with 2 metrics (**always on**) | ≈ $0.20/month (standard alarm $0.10 per alarm metric — re-check metric-math billing) |
| Custom metrics (EMF), 5 metrics, billed per hour in which they are published | sessions only: ≈ $0.03–0.20/month; worst case (published every hour) 5 × $0.30 = $1.50/month |
| Log retention 7 days (instead of 14) | halves stored log volume; ≈ $0 at these volumes ($0.03/GB-month) |
| SNS topic + e-mail | $0 (first 1 000 e-mail notifications/month free) |
| CloudWatch Logs ingestion (≈ 1 kB per line incl. EMF) + access log | ≈ $0 ($0.50/GB; KBs per session) |
| Logs Insights | ≈ $0 ($0.005 per GB scanned) |
| Live Tail, ≤ 5 min per check | $0 within 1 800 free minutes/month, else ≤ $0.05 ($0.01/min) |
| X-Ray traces | $0 within 100 k recorded / 1 M retrieved per month, then $5 / $0.50 per million |
| Saved queries | free |
| `bedrock-runtime` endpoint during the T06-03 session (exists now) | ≈ $0.011/h (ADR-020) |
| Rejected: CloudWatch RUM | ≈ $1 per 100 k events + identity pool |
| Rejected: REST API migration | ≈ 3.5× HTTP API request price + rework |
| Fallback (R-22): X-Ray interface endpoint, on demand | ≈ $0.011/h per session |

New always-on cost: **≈ $0.20/month** (the alarm).

## Open Questions

None open. Answered by the owner on 2026-11-27 (RISKS.md §3):

| ID | Question | Answer |
|---|---|---|
| [Q-24](../RISKS.md#q-24) | Logger: own wrapper, Powertools in zips, or Powertools layer? (ADR-012) | A — own wrapper `shared/obs.py`, no Powertools |
| [Q-25](../RISKS.md#q-25) | Tracing scope and the W6-G3 deviation (HTTP API/CloudFront/Browser not traceable) | A — active tracing + X-Ray SDK (botocore + DB subsegment); deviation accepted (ADR-023) |
| [Q-26](../RISKS.md#q-26) | Alarm metric and action | A — `5xx` + `sync Errors` metric math, SNS e-mail; no other alarm |
| [Q-27](../RISKS.md#q-27) | Deferred Week 3 items: access log, stage throttling | access log JSON yes, throttling not in Week 6 |

Decided with the acceptance: envelope names snake_case as the curriculum, function fields camelCase; `WARNING` →
`WARN`; retention 7 days for the four Lambda groups and the access-log group; 5 EMF metrics; W6-G2 measured over 1 h;
Live Tail ≤ 5 min; X-Ray default sampling.
To re-check during the tasks: metric-math alarm billing; that the console adds the X-Ray permissions to every role;
SDK subsegments from the VPC without egress (R-22); `aws-xray-sdk` 2.16.0 with `wrapt` 2.x in tests.
