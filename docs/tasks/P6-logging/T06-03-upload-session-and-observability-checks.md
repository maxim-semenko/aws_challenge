---
id: T06-03
title: "Upload session: four zips, test traffic, Live Tail, Insights timings, correlation, X-Ray map, EMF metrics, alarm notification, regression (console runbook)"
phase: P6-logging
status: Done
agent: devops
skills: [cloud-architect, http-api-jwt, bedrock-embeddings]
depends_on: [T06-01, T06-02]
blocked_by: []
design: ../../design/observability.md
spec: ../../specs/14-observability.md
acceptance: [AC-14.9, AC-14.10, AC-14.12, AC-14.13, AC-14.14, AC-14.16, AC-14.18, AC-14.20]
---
# T06-03 — Upload session and observability checks

## // BUSINESS CONTEXT

Week 6 W6-G1 … W6-G3, S4 and S6 on AWS: the new code runs in all four functions, produces the JSON + EMF lines and
traces, and the owner proves each goal with the console — Live Tail, Insights in under 2 s, one request followed
across API Gateway, Lambda, the database and Bedrock, the metrics, and an alarm e-mail.

## // TECHNICAL CONSTRAINTS

- No AWS access for the agent (CLAUDE.md §3.11): console runbook with exact steps in Notes; owner evidence (account id
  masked, no token values, no e-mail address in screenshots).
- Start gate: T06-01 and T06-02 `Done` (zips with recorded SHA-256; console set-up in place). The waiting for them is
  `Todo`, not `Blocked` (Q-24 … Q-27 answered 2026-11-27).
- Uploads: the four zips of T06-01 by *Upload from .zip file*, SHA-256 compared with the task Notes; no console code
  edit; runtime, handler, memory, timeout, env, VPC unchanged.
- Bedrock endpoint: the session uses `aws-challenge-vpce-bedrock-runtime` (exists today per ENVIRONMENT.md); step 1
  checks it is *Available* (if deleted meanwhile: the create procedure of T04-01). Last step: delete it unless the
  owner decides to keep it (ADR-020, R-18) — record the decision and update ENVIRONMENT.md.
- Traffic (owner, SPA and Test tabs): `GET /admin` (admin), `POST /chat` vector and `sql`, one 4xx (`{"query":""}`),
  sync `{"action":"status"}`, sync unsupported event `{}` (one `ERROR` line / `Errors` data point), one new test user
  signed up and confirmed in the Cognito console (chain + R-02 cold start). No load test (≥ 300 errors is proven by
  the alarm configuration + forced state, not by generating errors).
- Live Tail ≤ 5 min, stopped right afterwards (cost, R-24). Insights timings per spec 14 AC-14.12 (last 1 h). Alarm test
  with `set-alarm-state` from CloudShell (owner action).
- If the X-Ray map lacks the DB/Bedrock nodes (R-22): stop, report, ARCH decides on the on-demand X-Ray endpoint (new
  runbook step only after that).

## // SCOPE

**Implement**
- Runbook: (1) endpoint check; (2) uploads ×4 with hash check; (3) traffic list; (4) Live Tail; (5) Insights: field
  discovery, `cold_start`, three saved queries with their timing lines, `aws-challenge/request` for one chat
  `correlation_id` and for the test user's chain; (6) CloudWatch Metrics namespace `aws-challenge`; (7) X-Ray trace map
  and one trace from `xray_trace_id`; (8) alarm forced to `ALARM` → e-mail → back to `OK`; (9) regression checks of
  AC-14.20; (10) endpoint delete / keep; evidence table mapped to the ACs of this task
- ENVIRONMENT.md: function code state (Week 6 zips), endpoint state; R-10/R-22 outcome in Notes for RISKS

**Exclude**
- Code changes (T06-01; a defect goes back there); console set-up of T06-02; stage throttling; RUM; REST API

**Interfaces that must match**
- Zip hashes of T06-01; resources and names of T06-02; ACs of spec 14.

## Definition of Done

- [ ] Runbook executed by the owner; evidence recorded per AC; ENVIRONMENT.md updated
- [ ] ARCH review passed
- [ ] Status updated here (`Review`) and in [PLAN.md](../../PLAN.md)

## Runbook (owner executes; console region **eu-west-1**; one session ≈ 60 min)

Values: [ENVIRONMENT.md](../../ENVIRONMENT.md); contract: [spec 14](../../specs/14-observability.md); console set-up:
T06-02. Report per step what is listed; account id masked, no token values, no e-mail address, real users' rows
blurred (`@seed.invalid` rows may stay). Test events: function → **Test** tab → *Create new event* → *Private* →
name → paste JSON → **Save** → **Test** (events saved in T05-03 may already exist — reuse them).

### Step 0 — Gate, LF check, zips (PowerShell, repository root; 5 min)

1. Gate: T06-02 executed (log format JSON, tracing on, access log, 3 queries, topic + alarm with the `FILL` expression)
   and T06-01 / T06-02 `Done` after the ARCH review — or an explicit owner decision to run on review-pending work. A
   code change from the T06-01 review changes the hashes → stop, ask devops.
2. Line endings — both commands must print nothing:

   ```powershell
   git ls-files --eol lambdas | Select-String "w/crlf"
   git ls-files --eol -o --exclude-standard lambdas | Select-String "w/crlf"
   ```

3. Build and hash:

   ```powershell
   foreach ($f in 'admin','chatbot','sync','post-confirmation') { py -3.13 lambdas/package.py $f }
   Get-FileHash build\lambdas\admin.zip, build\lambdas\chatbot.zip, build\lambdas\sync.zip, build\lambdas\post-confirmation.zip -Algorithm SHA256
   ```

   | Zip | Files | SHA-256 hex (starts / ends) | Console *Code SHA256* (base64) |
   |---|---|---|---|
   | `admin.zip` | 231 | `DBC50A87…2B473B8F` | `28UKh+2LBDFdqWJqBQELmDTfht4DHbjVgzN45itHO48=` |
   | `chatbot.zip` | 427 | `06AE311E…05B9D93E` | `Bq4xHjRnudySoWQhTAwfImGb/i8ZV3lfA+D6/QW52T4=` |
   | `sync.zip` | 236 | `ECAB3542…954E9D0A` | `7Ks1Qla5lUa3BFEIyqaQLFhVzzohnvrUXTn0FZVOnQo=` |
   | `post-confirmation.zip` | 143 | `FD35B789…FDA4E335` | `/TW3iYlZANomPXs7n+eodRUWbNbpiGpmka7Hyv2k4zU=` |

   Full hex: T06-01 Notes. Different count or hash → stop. Commit/push of the Week 6 code: owner's go-ahead (CLAUDE.md
   §3.8), so that Git = deployed.
- **Report:** two empty outputs, the four file counts, the `Get-FileHash` output.

### Step 1 — Bedrock endpoint check (1 min)

VPC → **PrivateLink and Lattice → Endpoints**, filter VPC `aws-challenge-vpc`: `aws-challenge-vpce-bedrock-runtime` is
**Available** (+ `aws-challenge-vpce-s3`). If it is gone: procedure **Create endpoint** of
[T04-01](../P4-vectorisation/T04-01-bedrock-access-and-endpoint.md) step 4. Never touch `vpce-01b735f7b9418cac4`.
- **Report:** the endpoint row (status) and the time.

### Step 2 — Uploads × 4 (10 min)

For `aws-challenge-admin`, `aws-challenge-chatbot`, `aws-challenge-sync`, `aws-challenge-post-confirmation`: **Code →
Upload from → .zip file** → the zip of step 0 → **Save** → *Code properties* → **SHA256 hash** = base64 of the step 0
table. Change nothing else (runtime, handler, memory, timeout, env, VPC, layers); no inline *Deploy*.
- **Report:** four *Code properties* screenshots.

### Step 3 — Traffic (≈ 10 min; Live Tail of step 4 runs during 3.2)

Order matters: each function's **first** invocation after the upload is its cold start (AC-14.9).

1. Test tab events (Lambda console):

   | # | Function / event name | Event JSON | Expected |
   |---|---|---|---|
   | 3.1a | admin `admin-total` | JSON A below | 200, `total` = **N** (note it; ≥ 1002) |
   | 3.1b | sync `status` | `{"action":"status"}` | `{"current": 2, "pending": []}` |
   | 3.1c | sync `unsupported` | `{}` | function error `UNSUPPORTED_EVENT` (one `ERROR` line, one `Errors` data point — expected) |
   | 3.1d | chatbot `chat-empty` | JSON B below | 400 problem+json `query must be 1 to 500 characters` |
   | 3.1e | chatbot `chat-vector-seed1` | JSON B, `requestId` `console-chat-0602`, body below | 200 `vector`, `rowCount` 5, row 1 `b44b7820-…` |
   | 3.1f | chatbot `chat-sql-count` | JSON B, `requestId` `console-chat-0603`, body below | 200 `sql`, `rowCount` 1 (emits `sql_rows`) |

   JSON A (`admin-total`):

   ```json
   {"version":"2.0","routeKey":"GET /admin","rawPath":"/admin","rawQueryString":"page=0&size=1","headers":{},
    "requestContext":{"requestId":"console-admin-0601","routeKey":"GET /admin","http":{"method":"GET","path":"/admin"},
     "authorizer":{"jwt":{"claims":{"sub":"00000000-0000-0000-0000-000000000001","username":"00000000-0000-0000-0000-000000000001",
      "token_use":"access","cognito:groups":"[admin]","exp":"1893456000"},"scopes":null}}},
    "isBase64Encoded":false}
   ```

   JSON B (`chat-empty`; the other chat events are copies with another `requestId` and `body` — `body` is a JSON
   **string**, quotes escaped exactly as shown):

   ```json
   {"version":"2.0","routeKey":"POST /chat","rawPath":"/chat","rawQueryString":"","headers":{"content-type":"application/json"},
    "requestContext":{"requestId":"console-chat-0601","routeKey":"POST /chat","http":{"method":"POST","path":"/chat"},
     "authorizer":{"jwt":{"claims":{"sub":"00000000-0000-0000-0000-000000000001","username":"00000000-0000-0000-0000-000000000001",
      "token_use":"access","cognito:groups":"[admin]","exp":"1893456000"},"scopes":null}}},
    "body":"{\"query\":\"\"}","isBase64Encoded":false}
   ```

   - 3.1e body: `"body":"{\"query\":\"which users are similar to gender: male; birth year: 1963; country: Ireland; height: 177 cm; weight: 41 kg\"}"`
   - 3.1f body: `"body":"{\"query\":\"sql how many users aged 25 to 35 live in Poland and weigh more than 70 kg\"}"`

2. Deployed SPA `https://main.d67fa9mmezz1k.amplifyapp.com` as the admin (`test@gmail.com`), DevTools **Network** open:
   - `/admin` page → `GET /admin` 200.
   - `/chat`: type `gender: female; country: Austria` → vector 200, 5 rows. Note the response header
     **`apigw-requestid`** of this `POST /chat` (Network → the request → *Headers*) = **C** (AC-14.14).
   - `/chat`: `sql how many users live in Poland` + **Search** → `sql` 200.
3. New test user (chain + R-02 cold start of the trigger): sign out → `/sign-up` with a throwaway address you control
   (e.g. `<you>+t0603@…`), any valid profile → Cognito → User pools → `aws-challenge-users` → Users → the user →
   **Actions → Confirm account**. Then admin `admin-total` (3.1a) again → `total` = **N + 1**.
- **Report:** results of 3.1a–f (bodies; seeded rows may stay visible), N and N + 1; Network screenshot with the two
  `/chat` requests and the value **C**; the user's *Confirmed* status (address blurred).

### Step 4 — Live Tail ≤ 5 min (AC-14.10)

Start it **right before 3.2** and stop it right after. CloudWatch → **Logs → Live Tail** → log groups: the four
`/aws/lambda/aws-challenge-*` (optionally `/aws/apigateway/aws-challenge-api`) → no filter → **Start**. Do 3.2; the
chatbot/admin lines (JSON, with `service`, `correlation_id`) appear. **Stop** (or close the panel) ≤ 5 min after start.
- **Report:** one screenshot with lines of the 3.2 requests and the session timer (≤ 5 min), and that it is stopped.

### Step 5 — Logs Insights (≈ 10 min; AC-14.9, AC-14.12, AC-14.14, AC-14.19, AC-14.20)

CloudWatch → **Logs → Logs Insights**, language Logs Insights QL, time range **1 h**, log groups the five of T06-02.

1. **Envelope + field discovery (W6-G1)** — ad-hoc query:

   ```text
   fields @timestamp, service, level, cold_start, aws_request_id, correlation_id, xray_trace_id, message
   | filter ispresent(service) and service != "api"
   | sort @timestamp asc
   ```

   Expected: lines of all four services; `cold_start` `true` on the first line of each; the right panel
   *Discovered fields* lists `service`, `correlation_id`, `cold_start` as top-level fields. If they show only as
   `message` text or `message.service` → double wrapping (R-10): stop, report. Expand one chatbot line.
2. **`platform.report` + R-02** — ad-hoc, log group `/aws/lambda/aws-challenge-post-confirmation` only:

   ```text
   filter type = "platform.report"
   | fields @timestamp, record.metrics.initDurationMs, record.metrics.durationMs, record.metrics.maxMemoryUsedMB
   ```

   Expected: JSON `platform.report` records; for the 3.3 cold start `initDurationMs + durationMs` < **5000**.
3. **Saved queries, W6-G2:** *Saved queries* → `aws-challenge/errors` → **Run** → ≥ 1 row (3.1c `UNSUPPORTED_EVENT`,
   3.1d `WARN`); note the statistics line "… records (… KB) scanned in *t* s". Then `aws-challenge/latency` → rows by
   `service`, `mode`, `cold_start`; note *t*. Then `aws-challenge/request` with `REPLACE_ME` → **C** → note *t*.
   Pass: each t < **2.0 s**.
4. **Correlation (AC-14.14, AC-14.19):** the `request` result for **C** shows the access-log line (`service` `api`,
   `routeKey` `POST /chat`, status 200) and the `chatbot` line with the same `correlation_id`. Copy its
   `xray_trace_id` = **T** (step 7.2). If **C** was not noted: ad-hoc
   `fields @timestamp, correlation_id, routeKey, status | filter service = "api" and routeKey = "POST /chat" | sort @timestamp desc | limit 5`.
5. **Chain:** ad-hoc `fields @timestamp, service, correlation_id, outcome | filter service = "post-confirmation" | sort @timestamp desc | limit 3`
   → `outcome` `published`, its `correlation_id` = **E**; run `aws-challenge/request` with **E** → the
   `post-confirmation` and the `sync` line (same id).
- **Report:** screenshots of 5.1 (results + discovered fields + one expanded line), 5.2, the three saved-query runs
  with their statistics line, 5.4 and 5.5; the three times *t*.

### Step 6 — Custom metrics (AC-14.13; 2 min)

CloudWatch → **Metrics → All metrics → Custom namespaces → `aws-challenge` → `service`**: exactly 5 rows —
`durationMs` × admin, chatbot, sync, post-confirmation and `sql_rows` × chatbot; tick all → graph has session data
points (first publication may take up to 15 min). No other dimension set in the namespace.
- **Report:** screenshot of the metric list and the graph.

### Step 7 — X-Ray (AC-14.16, AC-14.14; 5 min)

1. CloudWatch → **X-Ray traces → Trace Map** (2026 layout may list it under *Application Signals*; or the X-Ray
   console), last 1 h. Expected: the four function nodes; `aws-challenge-db` (PostgreSQL) linked from admin, chatbot,
   sync; Bedrock Runtime from chatbot and sync (3.3 upsert); EventBridge (`events`) from post-confirmation. Browser,
   CloudFront, API Gateway absent (ADR-023 deviation). Do not enable Transaction Search or any account setting.
2. **Traces** → search trace id **T** → the chatbot trace with its subsegments (`aws-challenge-db`, `bedrock-runtime`).
- **If DB/Bedrock/EventBridge nodes are missing (R-22):** report the map first. Fallback (only after the
  owner/architect go — the task constraint asks for that decision): step 7a, then repeat 3.1e, 3.1f, 3.3 (a second
  test user) and 7.1–7.2.

#### Step 7a — R-22 fallback: on-demand X-Ray endpoint (≈ 8 min incl. wait)

VPC → **Endpoints → Create endpoint**, exactly as T04-01 step 4 except name and service:
**Name tag** `aws-challenge-vpce-xray`; *AWS services*; service **`com.amazonaws.eu-west-1.xray`** (Interface); VPC
`aws-challenge-vpc`; **Enable DNS name** ticked; subnet **only** `aws-challenge-subnet-private1-eu-west-1a`; SG **only**
`aws-challenge-vpce-sg` (inbound 443 from the Lambdas' default SG — no new SG or rule); policy Full access → **Create**
→ wait **Available**, *Private DNS names enabled* **Yes**. Note start time. Deleted in step 10.
- **Report:** *Details* (Available, private DNS Yes) and the time; then the new trace map.

### Step 8 — Alarm notification test (AC-14.18; ≈ 10 min)

**A (spec 14):** console top bar → **CloudShell** (region eu-west-1) →

```bash
aws cloudwatch set-alarm-state --alarm-name aws-challenge-errors --state-value ALARM --state-reason "T06-03 test"
```

→ alarm *ALARM* → e-mail "ALARM: "aws-challenge-errors" in EU (Ireland)" arrives → within ≈ 1–5 min the alarm returns
to **OK** by itself (next evaluation).

**B (only if CloudShell is unavailable/blocked):** CloudWatch → Alarms → `aws-challenge-errors` → **Actions → Edit** →
*Conditions* threshold `300` → **`1`** → **Update alarm**; run sync `unsupported` `{}` once (one `Errors` point; the
`FILL` expression counts it without API traffic) → *ALARM* within ≈ 2–6 min → e-mail → **Edit** again → threshold back
to **`300`** → **Update** → alarm returns to **OK**. Cheaper than a 5xx: no Bedrock endpoint deletion needed.
After B re-check the *Details* (`>= 300`, rest unchanged).
- **Report:** e-mail screenshot (address blurred), the alarm *History* tab (OK → ALARM → OK), final *Details* (B: with
  `>= 300`), variant used.

### Step 9 — Regression summary (AC-14.20)

Nothing new to run: 3.2 `GET /admin` 200; 3.1e/3.2 vector 200 with 5 rows; 3.1f/3.2 `sql` 200; 3.1b `current` 2, no
pending; 3.3 `total` N + 1; 5.2 trigger init + duration < 5000 ms; response bodies with the same fields as before.

### Step 10 — Endpoints (cost)

1. `aws-challenge-vpce-xray` (if created): T04-01 step 5 procedure with this name → gone. Note end time.
2. `aws-challenge-vpce-bedrock-runtime`: **owner decides** — delete now (T04-01 step 5; ≈ $0.26/day saved) or keep for
   the demo video (state until when). Record the decision.
- **Report:** Endpoints list filtered by `aws-challenge-vpc` with the time.

### Troubleshooting

| Symptom | Action |
|---|---|
| Step 0 hash/count differs | CRLF or code changed after T06-01 — stop, ask devops |
| `Runtime.ImportModuleError` (e.g. `wrapt`, `aws_xray_sdk`) | wrong zip — re-check *Code SHA256*; report |
| Sign-up fails / Cognito "PostConfirmation failed" / timeout | trigger > 5 s (R-02): report 5.2 values; rollback `post-confirmation` |
| Lines nested in `message` | R-10 — report (step 5.1) |
| No `aws-challenge` namespace after 15 min | check `_aws` in a line (5.1 expand); report |
| Trace missing for **T** | sampling (1 req/s + 5 %) — use another chatbot line's `xray_trace_id` |
| Alarm stays *ALARM* after A | wait one more period; then report |

### Rollback

Upload the Week 5 zips: `git worktree add ..\aws_challenge_w5 a039bef`, there `py -3.13 lambdas/package.py <fn>` for
admin, chatbot, sync, post-confirmation (the Week 5 code = last commit) → upload. Console settings: T06-02 rollback.

### Evidence → AC

| AC | Evidence | Step |
|---|---|---|
| AC-14.9 | 5.1 results + discovered fields + cold_start true ×4; 5.2 `platform.report` | 5.1, 5.2 |
| AC-14.10 | Live Tail screenshot (lines, ≤ 5 min, stopped) | 4 |
| AC-14.12 | three saved-query runs, each ≥ 1 row, *t* < 2 s | 5.3 |
| AC-14.13 | `aws-challenge` namespace: 5 metrics with data | 6 |
| AC-14.14 | `request` for **C** (api + chatbot line), trace **T** opened; `request` for **E** (trigger + sync) | 5.4, 5.5, 7.2 |
| AC-14.16 | trace map (+ 7a outcome if used) | 7 |
| AC-14.18 | e-mail + alarm history OK → ALARM → OK | 8 |
| AC-14.19 (request part) | access-log line with `correlation_id` = chatbot line | 5.4 |
| AC-14.20 | 3.1a–f, 3.2, 3.3 (N + 1), 5.2 (< 5000 ms) | 3, 5.2, 9 |
| Uploads (constraint) | four *Code SHA256* = step 0 | 2 |
| R-10 / R-22 outcome | 5.1, 7.1 | 5, 7 |

### Cost (eu-west-1; re-check pricing pages)

No new always-on resource → **$0/month** added by this task (the alarm, ≈ $0.20/month, is T06-02's). Session:
Bedrock endpoint ≈ $0.011/h (exists; ≈ $0.26/day while kept); optional X-Ray endpoint ≈ $0.011/h, < 1 h ≈ **$0.01**;
Live Tail ≤ 5 min ≈ $0 (free 1 800 min/month, else ≤ $0.05); 5 EMF metrics for the session hours ≈ $0.01–0.03; X-Ray
traces, Insights, Bedrock tokens, Lambda ≈ $0.

## Notes

- 2026-11-26: created by Week 6 planning (`Todo`, waits for T06-01 and T06-02).
- 2026-11-27: owner decisions Q-24 … Q-27 recorded; economy directive: 5 EMF metrics (AC-14.13), Live Tail ≤ 5 min.
- 2026-11-30 (devops): status `In progress`; runbook written (steps 0–10, troubleshooting, rollback, evidence → AC,
  cost). Start gate not met yet: T06-01 `Review`, T06-02 `In progress` (being executed) — step 0.1 makes execution
  conditional on `Done` or an explicit owner decision. Checked locally: no CRLF under `lambdas/`; rebuild of the four
  zips gives exactly the T06-01 counts and hashes (admin 231 / `dbc50a87…3b8f`, chatbot 427 / `06ae311e…d93e`, sync
  236 / `ecab3542…9d0a`, post-confirmation 143 / `fd35b789…e335`). Deviations from the constraints, per the
  coordinator's brief: step 7a pre-writes the R-22 X-Ray endpoint fallback (executed only after the owner/architect
  go); step 8 adds variant B (temporary threshold 1 + one sync `UNSUPPORTED_EVENT`) in case CloudShell is unavailable.
  Test-tab calls do not pass API Gateway, so the AC-14.14/14.19 correlation uses the SPA request (step 3.2).
  ENVIRONMENT.md and the R-10/R-22 outcome are updated after the owner's evidence. PLAN.md not changed; no commit.
- 2026-12-02 (owner): 4 zips uploaded; admin/sync tests passed as expected; chatbot vector call → 502 `The AI service is not available.` because the Bedrock endpoint had been deleted — the owner recreates it later and continues the session then (fail-fast behaviour confirmed again).
- 2026-12-03 (owner, endpoint recreated): chatbot vector → 200, 5 rows, row 1 `b44b7820-…` distance 0.0 (embedMs 1066 incl. cold start, dbMs 798, totalMs 1864); chatbot sql → 200 `[[12]]`, llmMs 477, dbMs 266, totalMs 847, tokens 410/53 — Week 6 code works on AWS with tracing on.
- 2026-12-03 (owner screenshot, step 4): Live Tail ran 2 min 51 s over the Lambda groups + access-log group — JSON lines arrive: our envelope (`{"timestamp":…,"level":…}`), the Lambda platform records (`{"time":…,"type":…}` = JSON log format on) and the API access-log lines (`{"service":"api","correlation_id":"HzM9rgY…"}`) (AC-14.10 ✔). Owner question on vector vs sql semantics answered; `sql less than 70 kg` → 400 because the model wrote `SELECT *` (guard COLUMN_NOT_ALLOWED, by design) — improvement proposed to the owner (guard expands `*` to allowed columns), not decided.
- 2026-12-03 (owner screenshot, step 5): saved query `aws-challenge/errors` over 5 log groups, 1 h → 4 records (chatbot `WARN` "request completed" status 400, correlation_id e.g. `HzNOgiR-joEEP8Q=`), fields `service`, `level`, `message`, `correlation_id`, `status` discovered as separate fields (R-10 not triggered, W6-G1 ✔); "56 records (27.4 kB) scanned in **2.0 s**" — borderline for W6-G2 (< 2 s); re-run with a shorter range pending.
- 2026-12-03 (owner screenshot, step 6): CloudWatch Metrics → custom namespace `aws-challenge` → dimension `service`: admin/durationMs, chatbot/durationMs, chatbot/sql_rows, sync/durationMs (4 of 5 — post-confirmation/durationMs appears after the first sign-up confirmation since the upload). EMF works (S3, AC-14.4/14.13 partial).
- 2026-12-03 (owner screenshot, step 7): X-Ray Trace Map (15 min): Client → aws-challenge-admin (Lambda Context → Lambda Function) → **aws-challenge-db (Database SQL)**; Client → aws-challenge-chatbot (Context → Function) → aws-challenge-db and → **bedrock-runtime**. SDK subsegments are delivered from the private subnets — **R-22 not triggered**, no X-Ray endpoint needed. Map starts at Lambda as agreed (ADR-023; HTTP API/CloudFront/browser not X-Ray nodes) — W6-G3 ✔ per ADR-023. sync/post-confirmation/EventBridge nodes not in this window (no sign-up in the last 15 min). Owner: "everything works".
- 2026-12-03: set to `Done` by the owner (Week 6 closed; course complete).
