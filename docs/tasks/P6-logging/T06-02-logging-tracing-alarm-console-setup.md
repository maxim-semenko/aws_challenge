---
id: T06-02
title: "Console set-up: Lambda JSON log format and retention, X-Ray active tracing + role check, HTTP API access log, saved Insights queries, SNS topic and error alarm (console runbook)"
phase: P6-logging
status: Done
agent: devops
skills: [cloud-architect, http-api-jwt]
depends_on: []
blocked_by: []
design: ../../design/observability.md
spec: ../../specs/14-observability.md
acceptance: [AC-14.8, AC-14.11, AC-14.15, AC-14.17, AC-14.19]
---
# T06-02 — Logging, tracing and alarm configuration (console)

## // BUSINESS CONTEXT

Week 6 S2, S4 (queries), S5 (tracing toggles) and S6: the account side of the single log format — Lambda stores the
lines as JSON, every function is traced, the standard Insights questions are saved, and an alarm e-mails the owner at
≥ 1 error/s over 5 min. Nothing here needs the new code or the Bedrock endpoint, so it can run before T06-03.

## // TECHNICAL CONSTRAINTS

- No AWS access for the agent (CLAUDE.md §3.11): step-by-step console runbook with exact values in Notes; the owner
  executes it and returns screenshots (account id masked). Shared corporate account: touch only the resources named
  here (`aws-challenge-*`); never the foreign endpoint listed in ENVIRONMENT.md, never account-wide metrics.
- Owner decisions 2026-11-27 (design `Accepted`): Q-25 A, Q-26 A, Q-27 (access log yes, throttling no); economy
  directive — nothing beyond the list below.
- Values exactly as spec 14 §Outputs: Lambda logging configuration (JSON, application INFO, system INFO, existing log
  group, retention **7 days** — replaces the 14 days set in Weeks 3–5) for `aws-challenge-admin`, `-chatbot`, `-sync`,
  `-post-confirmation`; active tracing on the same four, default sampling (no sampling rule, X-Ray group or Insights);
  X-Ray permissions per role checked (console-added policy or `AWSXRayDaemonWriteAccess`, nothing broader); access-log
  group `/aws/apigateway/aws-challenge-api` (retention 7 days) and the exact access-log format on stage `$default`;
  the three saved queries with exact names, text and log groups (the access-log group exists first); SNS standard
  topic `aws-challenge-alerts` + one e-mail subscription (address chosen by the owner, confirmed) and alarm
  `aws-challenge-errors` (metrics, expression, period, threshold, datapoints, missing data, action) — the only alarm.
  Tags `project`, `env`, `owner` on topic, alarm and log group.
- No code upload, no endpoint, no Live Tail session (T06-03); no stage throttling (Q-27); no new function, route, SG or
  VPC change; no Powertools layer (Q-24 A); no dashboard, second alarm or anomaly detection.
- Rollback per step (log format back to Text, tracing off, delete topic/alarm/queries/access-log setting).
- Cost line in Notes: ≈ $0.20/month for the alarm (design §Cost); everything else ≈ $0.

## // SCOPE

**Implement**
- Runbook: (1) per function logging configuration + retention; (2) per function active tracing + role permission
  check; (3) access-log group + stage access logging (Q-27); (4) three saved queries; (5) SNS topic + e-mail
  subscription + confirmation; (6) alarm; rollback; evidence table mapped to AC-14.8, AC-14.11, AC-14.15, AC-14.17,
  AC-14.19
- ENVIRONMENT.md: new section "Observability (Week 6)" — logging config, tracing, X-Ray policy names per role, access
  log group, saved queries, topic (no e-mail address), alarm; skill `http-api-jwt` (access log); skill `observability`
  "as built" part (console settings, how to change them) — the skill itself is created by T06-01

**Exclude**
- Uploads, traffic, Live Tail, Insights timings, X-Ray map, alarm notification test (T06-03); code (T06-01)

**Interfaces that must match**
- Saved queries read the spec 14 keys produced by T06-01; alarm metrics use the API id and function name of
  ENVIRONMENT.md; access-log `correlation_id` must equal the Lambda line's (checked in T06-03).

## Definition of Done

- [ ] Runbook executed by the owner; evidence recorded; ENVIRONMENT.md and skills updated
- [ ] ARCH review passed
- [ ] Status updated here (`Review`) and in [PLAN.md](../../PLAN.md)

## Runbook (owner executes in the AWS console, region **eu-west-1 / Europe (Ireland)**)

≈ 45 min, no code upload, no traffic needed. Check the region selector on every page. Menu names of the 2026 console may
differ slightly — look for the named setting, not the exact path. Do the steps in order (step 4 needs the log group of
step 3; step 6 needs the topic of step 5). Touch only `aws-challenge-*` resources; never account-level settings
(API Gateway *Settings*, X-Ray sampling rules / groups / Transaction Search, CloudWatch Application Signals).

| Placeholder / value | Value (home: ENVIRONMENT.md) |
|---|---|
| Functions | `aws-challenge-admin`, `aws-challenge-chatbot`, `aws-challenge-sync`, `aws-challenge-post-confirmation` |
| Lambda log groups | `/aws/lambda/aws-challenge-admin`, `/aws/lambda/aws-challenge-chatbot`, `/aws/lambda/aws-challenge-sync`, `/aws/lambda/aws-challenge-post-confirmation` |
| HTTP API / stage | `aws-challenge-api` (`o6cpz238i3`) / `$default` |
| New access-log group | `/aws/apigateway/aws-challenge-api` |
| New topic / alarm | `aws-challenge-alerts` / `aws-challenge-errors` |
| `<ACCOUNT_ID>` | not needed in any editor here; mask it in every screenshot (ARNs) |
| Tags (optional) | `project` = `aws-challenge`, `env` = `dev`, `owner` = `max` (log group, topic, alarm) |

### Step 1 — Lambda JSON logs + retention 7 days (× 4 functions; 10 min)

For **each** of the four functions:

1. Lambda → Functions → the function → **Configuration → Monitoring and operations tools** → panel **Logging
   configuration** → **Edit**.
2. Enter:
   - **Log format:** `JSON`
   - **Application log level:** `INFO`
   - **System log level:** `INFO` (spec 14; keeps `platform.report` with the init duration)
   - **Log group:** unchanged — default `/aws/lambda/<function name>` (do not pick *Custom*)
3. **Save**.

Then retention, for **each** of the four Lambda log groups:

4. CloudWatch → **Logs → Log groups** → filter `aws-challenge` → tick one `/aws/lambda/aws-challenge-…` group →
   **Actions → Edit retention setting(s)** → `1 week (7 days)` → **Save**. Repeat for the other three. Leave any other
   `aws-challenge` group as it is.

- **Report:** per function a screenshot of the *Logging configuration* panel (format, both levels, log group); one
  screenshot of the *Log groups* list filtered `aws-challenge` with the **Retention** column (four × 1 week).
- **Rollback:** Log format `Text` (levels disappear); retention back to `2 weeks (14 days)`.

### Step 2 — X-Ray active tracing + role permission (× 4 functions; 10 min)

For **each** of the four functions:

1. Lambda → the function → **Configuration → Monitoring and operations tools** → panel **Additional monitoring tools**
   (older name: *Monitoring and operations tools → Edit*) → **Edit**.
2. Turn **on** only **AWS X-Ray — Lambda service traces** (also called *Active tracing*). Leave **off**: *CloudWatch
   Application Signals*, *Enhanced monitoring / Lambda Insights*, *Lambda Profiler* — each adds cost or a layer.
3. **Save**. The console normally adds the permission to the role by itself (message like "the console will add
   permissions to the execution role"). If it shows an error about the role, continue with 4–5 and save again.
4. **Configuration → Permissions** → click the **role name** → IAM, tab **Permissions**. Look for a new
   customer-managed policy `AWSLambdaTracerAccessExecutionRole-<uuid>` → open it → JSON must contain
   `xray:PutTraceSegments` and `xray:PutTelemetryRecords` (nothing else for X-Ray).
5. **Only if no such policy exists:** **Add permissions → Attach policies** → search `AWSXRayDaemonWriteAccess` (AWS
   managed) → tick → **Add permissions**. Do not attach anything broader (no `AWSXrayFullAccess`, no `*` admin).

- **Report:** per function a screenshot of *Additional monitoring tools* (X-Ray traces on) and of the role's
  *Permissions policies* list; one screenshot of the tracer policy JSON (any one function); the **role name** of each
  function (the `admin` role name is not recorded yet) and the X-Ray policy name per role.
- **Rollback:** X-Ray traces off; detach/delete the tracer policy.

### Step 3 — HTTP API access log (5 min)

1. CloudWatch → **Logs → Log groups → Create log group**:
   - **Log group name:** `/aws/apigateway/aws-challenge-api`
   - **Retention setting:** `1 week (7 days)`
   - **Log class:** `Standard` (Insights and Live Tail need it)
   - **KMS key ARN:** empty; **Tags:** optional (above)
   - **Create**. Open the group and copy its **ARN** (`arn:aws:logs:eu-west-1:<ACCOUNT_ID>:log-group:/aws/apigateway/aws-challenge-api`;
     if the console shows `…:*` at the end, drop the `:*`).
2. API Gateway → APIs → `aws-challenge-api` → left menu **Monitor → Logging** → select stage **`$default`** → **Edit**
   (or *Select a stage* first).
3. **Access logging:** on.
   - **Log destination:** the ARN from 1.
   - **Log format:** replace everything with exactly this one line (spec 14 §Outputs):

   ```json
   {"service":"api","correlation_id":"$context.requestId","requestTime":"$context.requestTime","routeKey":"$context.routeKey","status":"$context.status","responseLatency":"$context.responseLatency","integrationLatency":"$context.integrationLatency","integrationStatus":"$context.integrationStatus","integrationErrorMessage":"$context.integrationErrorMessage","userSub":"$context.authorizer.claims.sub"}
   ```

4. **Save**. If the console asks for an account-level CloudWatch role: **stop and report** (HTTP APIs normally use a
   service-linked role; do not change API Gateway account *Settings* in the shared account).
5. Do **not** touch *Throttling* or *Detailed metrics* on the stage (Q-27).

- **Report:** screenshot of the log group (name, retention, class, ARN masked) and of the stage logging page (access
  logging on, destination, the full format text).
- **Rollback:** stage access logging off; delete the log group.

### Step 4 — Three saved Logs Insights queries (10 min)

For **each** row below:

1. CloudWatch → **Logs → Logs Insights**. Query language: **Logs Insights QL** (not PPL / SQL, if the selector exists).
2. **Select log groups:** exactly these five — `/aws/lambda/aws-challenge-admin`, `/aws/lambda/aws-challenge-chatbot`,
   `/aws/lambda/aws-challenge-sync`, `/aws/lambda/aws-challenge-post-confirmation`, `/aws/apigateway/aws-challenge-api`.
3. Replace the editor text with the query (exact text below). Running it is not needed.
4. **Save** (or *Actions → Save query*): **Query name** `errors` / `request` / `latency`, **Folder** → *Create new*
   `aws-challenge` (later saves: choose `aws-challenge`). The saved name then reads `aws-challenge/<name>`. If the
   dialog has no folder field, type the full name `aws-challenge/errors` etc. Check the dialog lists the five log
   groups → **Save**.

`aws-challenge/errors`

```text
fields @timestamp, service, level, message, correlation_id, errorClass, status
| filter level in ["ERROR", "WARN"] or status >= 500
| sort @timestamp desc
| limit 100
```

`aws-challenge/request` (`REPLACE_ME` stays; the owner edits it in place when using the query)

```text
fields @timestamp, service, level, message, status, durationMs, xray_trace_id
| filter correlation_id = "REPLACE_ME"
| sort @timestamp asc
```

`aws-challenge/latency`

```text
filter ispresent(durationMs)
| stats count(*) as n, avg(durationMs) as avgMs, pct(durationMs, 95) as p95Ms, max(durationMs) as maxMs by service, mode, cold_start
```

- **Report:** screenshot of the *Saved queries* panel with the folder `aws-challenge` and its three queries; for each
  query a screenshot after opening it (query text + the five selected log groups).
- **Rollback:** delete the three saved queries.

### Step 5 — SNS topic + e-mail subscription (5 min)

1. Simple Notification Service → **Topics → Create topic**:
   - **Type:** `Standard`
   - **Name:** `aws-challenge-alerts`; display name empty
   - Encryption, access policy, delivery policy, logging, data protection: **defaults** (no change); **Tags:** optional
   - **Create topic**.
2. On the topic → **Create subscription**: **Protocol** `Email`, **Endpoint** your e-mail address → **Create
   subscription**.
3. Open the mail "AWS Notification - Subscription Confirmation" → **Confirm subscription**. Back in the topic,
   *Subscriptions* shows **Confirmed** (refresh). Exactly one subscription.

- **Report:** screenshot of the topic page (name, type Standard, ARN masked) and of the *Subscriptions* tab
  (protocol Email, status Confirmed — blur the address if you prefer). The address is **not** recorded in the repo.
- **Rollback:** delete the subscription and the topic.

### Step 6 — Alarm `aws-challenge-errors` (10 min)

1. CloudWatch → **Alarms → All alarms → Create alarm → Select metric**.
2. **Browse:** **ApiGateway → By Api Id** → row with only **ApiId** = `o6cpz238i3`, metric **`5xx`** → tick.
   Back to *All* → **Lambda → By Function Name** → `aws-challenge-sync`, metric **`Errors`** → tick.
3. Tab **Graphed metrics**: the `5xx` row → **Id** `m1`, statistic **Sum**, period **5 minutes**; the `Errors` row → Id
   `m2`, **Sum**, **5 minutes** (edit the Id with the pencil icon).
4. **Add math → Start with empty expression** → expression **`m1 + m2`** → **Apply**; set its **Id** `e`, label
   `errors`, period **5 minutes**. Select only **`e`** as the alarm's metric (radio button / the only ticked row) →
   **Select metric**.

   If a metric is missing from *Browse* (no data in the last 2 weeks), use the tab **Source** instead, paste this and
   **Update**, then continue with step 4's *Select metric*:

   ```json
   {
     "metrics": [
       [ { "expression": "m1 + m2", "label": "errors", "id": "e", "period": 300 } ],
       [ "AWS/ApiGateway", "5xx", "ApiId", "o6cpz238i3", { "id": "m1", "stat": "Sum", "period": 300, "visible": false } ],
       [ "AWS/Lambda", "Errors", "FunctionName", "aws-challenge-sync", { "id": "m2", "stat": "Sum", "period": 300, "visible": false } ]
     ],
     "region": "eu-west-1",
     "period": 300
   }
   ```

5. **Conditions:** threshold type **Static**; **Greater/Equal** `>=`; threshold **`300`**. **Additional
   configuration:** datapoints to alarm **1 out of 1**; missing data treatment **Treat missing data as good (not
   breaching threshold)** → **Next**.
6. **Notification:** alarm state trigger **In alarm** → **Select an existing SNS topic** → `aws-challenge-alerts`.
   Do not add a second notification (no *OK* action); no Lambda / Auto Scaling / EC2 / Systems Manager / investigation
   actions → **Next**.
7. **Alarm name** `aws-challenge-errors`; description optional → **Next** → **Create alarm**. Tags (optional): if the
   wizard has no tag field, alarm → tab **Tags → Manage tags**.
8. Wait ≈ 5 min: state **OK** (or *Insufficient data* while idle — report what you see).

- **Report:** screenshots of the alarm's *Details* (metrics m1/m2 with dimensions, expression, period 5 min,
  `>= 300`, 1 of 1, missing data *not breaching*), *Actions* (In alarm → `aws-challenge-alerts`) and the state.
- **Rollback:** delete the alarm.

### Evidence → acceptance criteria

| AC | Evidence (owner, account id masked) | Step |
|---|---|---|
| AC-14.8 | four *Logging configuration* panels (JSON / INFO / INFO / default group); log-group list with 4 × 1 week | 1 |
| AC-14.15 | four *Additional monitoring tools* panels (X-Ray on); four role policy lists; tracer policy JSON (or `AWSXRayDaemonWriteAccess`); role names | 2 |
| AC-14.19 (config part) | access-log group (1 week); stage `$default` logging page with the exact format. The request line and `correlation_id` match are checked in T06-03 | 3 |
| AC-14.11 | saved queries panel (folder + 3 names); each query's text and five log groups | 4 |
| AC-14.17 | topic + Confirmed subscription; alarm details, actions and state `OK` (the notification test is AC-14.18, T06-03) | 5, 6 |

### Cost (new resources)

| Resource | Always on | Monthly |
|---|---|---|
| Alarm `aws-challenge-errors` (metric math, 2 metrics) | yes | ≈ $0.20 (≈ $0.10 per metric; re-check metric-math billing) |
| Topic `aws-challenge-alerts` + 1 e-mail subscription | yes | $0 (1 000 e-mails/month free) |
| Access-log group, 7 days | yes (storage only) | ≈ $0 (KBs; $0.50/GB ingested, $0.03/GB-month) |
| Lambda JSON format, retention 7 days | — | ≈ $0 (retention lowers stored volume) |
| Active tracing ×4 | per request only | $0 within 100 k traces/month |
| Saved queries | — | free |

New always-on cost: **≈ $0.20/month**.

## Notes

- 2026-11-26: created by Week 6 planning; `Blocked` by Q-25 (whether tracing is toggled at all / X-Ray scope), Q-26
  (alarm metrics and action) and Q-27 (access log).
- 2026-11-27: Q-25 A, Q-26 A, Q-27 answered by the owner, design `Accepted` → `Todo` (startable). Retention 7 days
  (economy directive) for the four Lambda groups and the access-log group.
- 2026-11-27: runbook written (devops), status `In progress`. System log level `INFO` per spec 14 (not `WARN`).
  Finding for the architect: in CloudWatch metric math a binary `m1 + m2` yields a datapoint only where both series
  have one; `sync` errors in a 5-min period without any API request produce no `e` value (→ missing → not breaching).
  Harmless at threshold 300, but `FILL(m1, 0) + FILL(m2, 0)` would be exact — spec 14 says "FILL not used"; runbook
  follows the spec until the architect/owner decide.
- 2026-11-27 (coordinator decision on the devops question): the alarm expression uses `FILL(m1,0) + FILL(m2,0)` instead of `m1 + m2`, so sync errors in a period without API traffic still count; no cost difference. Spec 14 "FILL not used" is superseded on this point (to be aligned at acceptance).
- 2026-12-02 (owner screenshots + statement): all six steps done — JSON log format INFO/INFO and 7-day retention on the four Lambda log groups; X-Ray "Lambda service traces" on (Application Signals off); access-log group `/aws/apigateway/aws-challenge-api` (7 days, Standard) and stage `$default` access logging with the spec 14 format; saved queries `aws-challenge/errors|request|latency` over the five log groups (Logs Insights QL; the console redirected to the new "Log Analytics" UI — owner opted out to classic Logs Insights); SNS topic `aws-challenge-alerts` with a confirmed e-mail subscription; alarm `aws-challenge-errors` = `FILL(m1,0) + FILL(m2,0)` (m1 AWS/ApiGateway 5xx ApiId o6cpz238i3 Sum, m2 AWS/Lambda Errors aws-challenge-sync Sum), 5 min, >= 300, 1/1, missing = not breaching, In alarm → SNS; state OK. → `Review`.
- 2026-12-03: set to `Done` by the owner (Week 6 closed; course complete).
