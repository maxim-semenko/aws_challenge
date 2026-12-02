# RISKS.md — Open Decisions and Risk Register

Related: [ARCHITECTURE.md](ARCHITECTURE.md) · [PLAN.md](PLAN.md) · [design/](design/) · [tasks/](tasks/)
Last updated: 2026-11-27

This file has two registers:

1. **Open decisions (`Q-xx`)** — questions that must be answered before some work can start. They **block** tasks.
2. **Risks (`R-xx`)** — things that may go wrong. They do not block tasks by themselves; they carry a mitigation
   and are watched by the tasks listed against them.

## Blocking rules

- A task that lists an **Open** `Q-xx` (or an `R-xx` escalated to *Blocking*) in its `blocked_by` field has status
  **Blocked**. No design detail, code or infrastructure is produced for it until the item is resolved.
- Resolving an item = recording the decision (or the accepted risk) in this file with date and owner, then
  updating every affected task: `Blocked` → `Todo`, scope adjusted to the decision, `Blocked by` cleared.
- New blockers discovered during work are added here first, then referenced from the task. A task is never
  silently paused.
- A risk is escalated to *Blocking* when its trigger occurs and no mitigation is in place.

---

## 1. Open decisions

| ID | Decision needed | Recommendation | Owner | Status | Blocks |
|---|---|---|---|---|---|
| [Q-02](#q-02) | Infrastructure-as-Code tool for the later IaC task | AWS CDK in Python | OWNER + ARCH | Open (deferred by Q-12 C) | T00-03 |

Q-24 … Q-27 were answered by the owner on 2026-11-27, Q-21 … Q-23 on 2026-11-25 (§3 Closed items); their option
tables below are kept as the record of the alternatives.

### Q-24 — Logger for the single JSON format (Week 6 S1, ADR-012) — answered A (2026-11-27)

S1: "Powertools logger **or** an own JSON wrapper" with `cold_start`, `aws_request_id`. All four functions already print
one JSON line per invocation. Lambda's JSON log format does not double-encode lines that are already JSON (AWS docs,
2026-11-26) — true for both options. Detail: [design/observability](design/observability.md) §1, §Alternatives.

| Option | Pros | Cons |
|---|---|---|
| **A: own wrapper `lambdas/shared/obs.py` (recommended)** | zero dependencies; exact curriculum names (`cold_start`, `aws_request_id`, `correlation_id`); keeps one line per invocation with EMF inside it; existing tests stay | ≈ 80 lines of own code + tests |
| B: Powertools Logger + Metrics (`aws-lambda-powertools` 3.41.0 + `jmespath`, `typing-extensions`) in every zip | AWS standard; cold start, correlation id, EMF built in | +≈ 1 MB per zip; its names differ (`function_request_id`) → custom formatter; every log call rewritten; metrics flushed as a second line |
| C: Powertools from the AWS-managed Lambda layer | no zip growth | layer ARN per function and per upgrade (console ×4); local tests still need the package; version drift between layer and tests |

### Q-25 — X-Ray tracing scope and the W6-G3 deviation (Week 6 S5) — answered A (2026-11-27)

W6-G3 wants Browser → CloudFront → API Gateway → Lambda → RDS in the X-Ray map. **HTTP APIs do not support X-Ray
tracing** (API Gateway docs, 2026-11-26; ADR-003 keeps the HTTP API), CloudFront emits no segments, the browser needs
client instrumentation. Lambda active tracing shows only the Lambda service and function nodes; RDS/Bedrock nodes need
code (`pg8000.native` is not covered by the SDK's `pg8000` patch). The X-Ray SDKs are in maintenance mode, end of
support 2027-02-25 (R-23). Detail: [design/observability](design/observability.md) §5.

| Option | Pros | Cons |
|---|---|---|
| **A: active tracing ×4 + `aws-xray-sdk` 2.16.0 (+ `wrapt`): `patch(["botocore"])` + one remote subsegment `aws-challenge-db` per DB phase (recommended)** | map Client → functions → `aws-challenge-db` / Bedrock / EventBridge (W6-G3 from Lambda on); one console toggle per function; X-Ray free tier | SDK in maintenance mode; 2 more pins per zip; `package.py --platform any`; deviation for Browser/CloudFront/API Gateway |
| B: active tracing only | zero code, fewest changes | map ends at the functions — "→ RDS" not met |
| C: own minimal subsegment emitter (UDP to the Lambda X-Ray daemon) | zero dependencies, no EOS | own protocol code, verifiable only on AWS |
| D: ADOT (OpenTelemetry) Lambda layer | AWS-recommended successor | layer + exec wrapper per function (console ×4); slower cold start (5 s Cognito limit, R-02); no `pg8000` instrumentation either |
| Rejected: CloudWatch RUM for the Browser node | — | ≈ $1 per 100 k events, app monitor + Cognito identity pool, SPA change; client trace likely not joined through an HTTP API |
| Rejected: migrate to a REST API | API Gateway node | contradicts ADR-003, ≈ 3.5× price, rework; CloudFront/Browser still absent |

In every option the deviation is recorded (ARCHITECTURE §2, ADR-023): Browser, CloudFront and API Gateway are not
X-Ray nodes; the API Gateway → Lambda link is shown by logs (access-log `correlation_id` = Lambda `correlation_id`).

### Q-26 — Alarm "errors ≥ 1 RPS over 5 min" (Week 6 S6) — answered A (2026-11-27)

`admin`/`chatbot` return 5xx responses instead of raising, so their Lambda `Errors` stay 0; only `sync` raises; the
account-wide `Errors` metric includes foreign functions of the shared account. ≥ 1 RPS over 5 min = ≥ 300 errors in a
300 s period.

| Option | Pros | Cons |
|---|---|---|
| **A: metric math `AWS/ApiGateway 5xx` (ApiId) + `AWS/Lambda Errors` (`aws-challenge-sync`), action SNS topic `aws-challenge-alerts` + one e-mail (recommended)** | AWS metrics only, no code; includes crashes and timeouts; real notification | ≈ $0.20/month (2 alarm metrics, always on); SNS topic + confirmation mail |
| A′: as A without an action | least console work | nobody is notified |
| B: own EMF metric `errors` from every line with `outcome` failure (all four functions) | one metric for the whole chain incl. `publish_failed` | +1 custom metric; misses crashes before the line is written |

### Q-27 — HTTP API access log and stage throttling (deferred to Week 6, 2026-11-17) — answered (2026-11-27)

ADR-018's consequences moved both to Week 6; the Week 6 curriculum names neither.

| Option | Pros | Cons |
|---|---|---|
| **Access log JSON on `$default` → `/aws/apigateway/aws-challenge-api` (recommended)** | proves API Gateway → Lambda correlation (`correlation_id`), part of G8 "whole request chain"; ≈ $0 | one log group + stage setting |
| Stage throttling 50 rps / burst 100 | cost guard for Bedrock (R-21) | not in the curriculum; admins only already (R-21 Low/Low) — **recommended: not in Week 6** (later task if wanted) |

### <a id="q-02"></a>Q-02 — IaC tool

Deferred by Q-12 (option C): Week 1 and Week 2 resources are created manually by the owner in the console (from
devops console runbooks); a dedicated task (T00-03) codifies them later. The tool should import existing resources
(the Cognito pool cannot be recreated without losing users). Agents have no AWS access (CLAUDE.md §3.11), so the owner
runs the IaC tool's deploy/import commands.

| Option | Pros | Cons |
|---|---|---|
| **AWS CDK, Python (recommended)** | same language as the Lambdas (ADR-015); good L2 constructs (HTTP API, Cognito, RDS Proxy); `cdk import` / `cdk migrate --from-scan` for existing resources; cdk-nag | needs the CDK CLI (Node) and `cdk bootstrap` |
| AWS CDK, TypeScript | same language as the SPA; CDK's primary language | IaC and Lambdas in different languages and toolchains |
| Terraform | industry standard, `import` blocks | second configuration language (HCL), more boilerplate |
| AWS SAM | simple for Lambda | weak for VPC/RDS/Proxy and Cognito details |

### Q-21 — Bedrock Agent or direct model call (Week 5) — answered A (2026-11-25)

The Week 5 task line says the Chatbot Lambda converts the query "through a Bedrock Agent"; step S2 says "Bedrock LLM →
SQL" when the query contains "sql", otherwise embedding + pgvector. Detail: [design/semantic-search](design/semantic-search.md)
§1, §Alternatives.

| Option | Pros | Cons |
|---|---|---|
| **A: direct `Converse` on `bedrock-runtime` from `chatbot` (recommended)** | matches S2 literally; one model call (≈ 1–3 s, fewest tokens); reuses the on-demand endpoint of ADR-020; SQL fully controlled in code; no new AWS resource, least console work | deviates from the task line's "Bedrock Agent" (recorded in ARCHITECTURE §2, ADR-021) |
| B: Bedrock Agent + action-group Lambda executing the SQL | the task line literally | agent, alias, agent service role, action-group schema, Lambda permission; second on-demand endpoint `bedrock-agent-runtime` (+ ≈ $0.011/h per session); several model calls per question (≈ 3–10 s, 3–5× tokens); the same SQL guard still needed |
| C: Bedrock Agent with return of control | agent in the loop; `chatbot` keeps execution | same console set-up and second endpoint as B; several model calls; more complex parsing |

### Q-22 — LLM for NL → SQL (Week 5) — answered Nova Micro (2026-11-25)

The materials name Claude 3 Sonnet; it is not usable from eu-west-1 (Claude 3 Haiku EOL there since 2026-09-10, no
active eu-west-1 entry for Claude 3 Sonnet — AWS model lifecycle page, 2026-11-25). Prices are list prices to re-check
on the Bedrock pricing page; the owner confirms the exact id and model state in the console (T05-01 step 1).

| Option | Pros | Cons |
|---|---|---|
| **Amazon Nova Micro via `eu.amazon.nova-micro-v1:0` (recommended)** | cheapest (US $0.035 / $0.14 per 1 M input/output tokens, EU slightly higher; ≈ $0.00004 per question); fast; Amazon model — no Marketplace, no use-case form | weakest reasoning (mitigated by the guard and a narrow prompt); cross-region only: IAM on the profile + the model in eu-central-1, eu-north-1, eu-west-1, eu-west-3 (R-20) |
| Amazon Nova Lite via `eu.amazon.nova-lite-v1:0` | ≈ 2× Micro, still cents; better instruction following | cross-region only — kept as the fallback (code constant + IAM ARNs) |
| Claude Haiku 4.5 via the `eu.` profile | strongest SQL of the cheap options | ≈ 25–35× Nova Micro ($1 / $5 per 1 M in the US); AWS Marketplace billing and a one-time Anthropic use-case form (more console work) |

### Q-23 — Database privileges for LLM-generated SQL (Week 5) — answered A (2026-11-25)

Every function connects as the proxy's only DB user, the master `postgres` (R-16). The SQL path runs model-generated
text. Detail: [design/semantic-search](design/semantic-search.md) §5.

| Option | Pros | Cons |
|---|---|---|
| **A: master user + `sqlglot` guard (single `SELECT` on `users`, column/function allowlists, `embedding` never, `LIMIT` ≤ 100) + `BEGIN READ ONLY` + `statement_timeout` 4 s + `ROLLBACK`; admins only (recommended)** | $0, no console work; layered: parse/allowlist in code, read-only enforced by PostgreSQL | DB user could write in principle if guard and read-only both fail (R-19, accepted as an extension of R-16) |
| B: A + migration V3 with a `NOLOGIN` role `chat_reader` (`SELECT` on `users` only) and `SET LOCAL ROLE chat_reader` | table/column privileges enforced by the DB | sync upload + migrate run; `SET ROLE` reversible by SQL (the guard still has to block it); small gain over A |
| C: own login DB user for `chatbot` (secret registered in RDS Proxy, own `rds-db:connect` ARN) | real least privilege | most console work (secret, proxy auth, password set by hand); secret ≈ $0.40/month |

---

## 2. Risk register

Scale: Likelihood / Impact — Low · Medium · High.

| ID | Risk | L | I | Mitigation | Watched by | Status |
|---|---|---|---|---|---|---|
| R-02 | A synchronous Cognito trigger in the sync chain times out (5 s hard limit) on a cold start → confirmation fails | Medium | High | Q-17 A: the trigger is outside the VPC, only `boto3` + one `PutEvents`, never raises on a `PutEvents` failure (logs it, returns the event; R-11 re-sync); memory 256 MB; cold-start duration recorded by T03-05 (AC-07.4); Week 6 adds `aws-xray-sdk` to the trigger zip → cold start re-measured (AC-14.20) | T03-04, T03-05, T06-03 | Open |
| R-06 | Cost of the idle environment (RDS, RDS Proxy, NAT if any) — figures in [backend-foundation](design/backend-foundation.md) §Cost; a manually built environment cannot be removed and recreated cheaply | High | Medium | AWS Budgets alert (T00-01); stop the RDS instance when idle; Bedrock interface endpoint only during working sessions (ADR-020); record every change as a console runbook; IaC task T00-03 | owner | Open |
| R-09 | No outbound path from the private subnets: the owner's VPC network map (2026-11-12, [ARCHITECTURE §4](ARCHITECTURE.md#4-network)) shows no NAT gateway (curriculum Week 1 S3 asked for one) and only an S3 gateway endpoint, so calls from private-subnet Lambdas to Secrets Manager, Cognito, EventBridge or Bedrock time out. Not a Week 2 blocker: Week 2 adds no Lambda code (spec 05, reduced 2026-11-13). Open point: the Week 1 `admin` probe reads the DB secret from Secrets Manager — if it works, either a NAT/interface endpoint exists after all, or the function is not in the private subnets, or it does not read Secrets Manager | Medium | Medium | Week 3: [Q-18](#q-18) A (IAM auth to the proxy needs no egress) together with Q-17 A (event carries the attributes; the trigger runs outside the VPC); the open point is answered by the owner facts F1–F5 collected in step 1 of the T03-03 runbook. Week 4–5 (Bedrock): [Q-20](#q-20) A — `bedrock-runtime` interface endpoint created on demand (ADR-020; consequences in R-18); every new AWS dependency of a VPC Lambda checked by ARCH | owner, T03-03, T04-01 | Open |
| R-18 | The `bedrock-runtime` endpoint exists only during working sessions (ADR-020): users confirmed while it is absent get `embedding` NULL (not found by similarity search until back-filled); a forgotten endpoint costs ≈ $8/month; Week 5's `chatbot` needs it for every query | High | Low | `sync` fails fast and never raises on a Bedrock error (spec 10); every Week 4+ runbook that needs Bedrock starts with "create endpoint", runs `embed-missing`, and ends with "delete endpoint" (T04-01 procedure); AWS Budgets alert (T00-01). Week 5: `POST /chat` answers 502 within seconds while the endpoint is absent (spec 12 AC-12.12) and the SPA says the AI service is on only during working sessions (spec 13) | T04-01, T04-03, T05-03 | Open |
| R-17 | The 1000 synthetic users of the Week 4 latency check (spec 11) sit in `users` next to real users: they appear in the admin table and in Week 5 similarity results | High | Low | Fictitious values only, e-mail domain `seed.invalid` (identifiable, never deliverable), deterministic ids; kept on purpose for Week 5 (W5-G2 uses a seeded user as the reference); value forms differ from real users (`gender` `female`/`male` vs `F`/`M`, country name vs code) — covered by the LLM prompt (spec 12); removal (a `DELETE … WHERE email LIKE '%@seed.invalid'` action) only as a later task if the owner wants it | T04-03, T05-03 | Open |
| R-19 | LLM-generated SQL (Week 5 `sql` mode) runs as the master DB user (R-16): a guard bypass combined with a PostgreSQL feature that writes or leaks despite a `READ ONLY` transaction could change data or read beyond `users`; prompt injection by the caller steers the model | Low | High | Q-23 A layers: `sqlglot` parse, single plain `SELECT`, `FROM users` only, column/function/cast allowlists (`embedding` never), executed text = guard rendering, `LIMIT` ≤ 100, `BEGIN READ ONLY` + `statement_timeout` 4 s + `ROLLBACK`, admins only, hostile-statement unit tests (AC-12.2) and the on-AWS delete/drop check (AC-12.10); per-function DB roles (Q-23 B/C) later if wanted | T05-02, T05-03 | Accepted (OWNER, 2026-11-25, Q-23 A) |
| R-20 | The EU cross-region inference profile (Q-22) routes to eu-central-1, eu-north-1, eu-west-1, eu-west-3: a corporate SCP of the shared account that denies Bedrock in one destination region, a missing destination-region ARN in the role, or a model state change makes `sql` mode fail (502 `AccessDeniedException`) | Medium | Medium | IAM lists the profile and all destination-region model ARNs (T05-01); the first call of the T05-03 session proves the path; fallback Nova Lite (same pattern); the owner checks the model state in the console (T05-01 step 1) | T05-01, T05-03 | Open |
| R-21 | Bedrock cost grows with use: every `sql` question is an LLM call; no API throttling until Week 6 (ADR-018) | Low | Low | Only admins can call `POST /chat`; `sql` questions only on explicit submit, auto-requests only in the vector mode (Titan ≈ $0.000001 each); `maxTokens` 300, no retries; Nova Micro ≈ $0.00004 per question; AWS Budgets alert (T00-01); stage throttling was deferred to Week 6 — *not* in Week 6 (owner, 2026-11-27, [Q-27](#q-27)), later task if wanted | T05-02, T05-04, Q-27 | Open |
| R-10 | Double-wrapped or unparsable logs when Lambda advanced logging (JSON) meets own/Powertools JSON | Low | Low | AWS docs (checked 2026-11-26): Lambda does not double-encode lines that are already JSON; level filtering needs `level` + RFC 3339 `timestamp` in the line — both are envelope fields (spec 14); verified on AWS by AC-14.9 | T06-01, T06-03 | Open (mitigated by design, to verify) |
| R-22 | X-Ray SDK subsegments (DB, Bedrock, EventBridge) of the VPC functions are not delivered because the private subnets have no egress (R-09) — the map then lacks the DB/Bedrock nodes (W6-G3) | Low | Medium | Lambda active tracing is run by the platform; T06-03 checks the map right after the first traffic; fallback: on-demand interface endpoint `com.amazonaws.eu-west-1.xray` in the same subnet/SG pattern as ADR-020 (≈ $0.011/h per session) — new runbook step only if triggered | T06-03 | Open |
| R-23 | AWS X-Ray SDKs are in maintenance mode since 2026-02-25, end of support 2027-02-25 (X-Ray docs); AWS recommends OpenTelemetry | Medium | Low | Pinned version keeps working (X-Ray keeps accepting SDK traces); tracing calls isolated in `shared/obs.py`/`db.py`; migration to OpenTelemetry (ADOT) as a later task if the project continues past 2027-02 | owner, T06-01 | Open |
| R-24 | CloudWatch free tiers (10 custom metrics, 10 alarms, 1 800 Live Tail minutes) are per account; in the shared corporate account other teams may already use them, so Week 6 items are billed at list price | Medium | Low | Design limits (owner, 2026-11-27: maximum economy): 5 custom metrics, published only from invocation lines (no traffic = no metric-hours); 1 alarm (≈ $0.20/month), no other alarm; Live Tail ≤ 5 min per check; X-Ray default sampling, no custom rules/groups; log retention 7 days; AWS Budgets alert (T00-01) | T06-02, T06-03 | Open |
| R-11 | The user is `CONFIRMED` in Cognito but the copy in PostgreSQL is missing or late (sync failure, asynchronous chain) | Medium | Medium | Designed in Week 3 ([design/user-sync](design/user-sync.md), spec 07): idempotent upsert by `sub`; unparsable values stored as NULL, out-of-range values stored as is; the trigger never blocks confirmation; Lambda async retries; re-sync runbook (owner sends the event from the EventBridge console); users confirmed before the trigger existed are back-filled by the same runbook. With Q-19 A the personal page does not read the copy | T03-04, T03-05 | Open |
| R-12 | The SPA is the only validation of registration values (Q-14 C): a direct call to the public `SignUp` or `UpdateUserAttributes` API (the app client must allow writing the attributes for `SignUp`) can store out-of-range or missing values; later also drift against the PostgreSQL copy | Low | Low | Accepted for Week 2 (no edit feature). Week 3 (proposed in design/user-sync): attribute changes are **not** synced (only confirmation is an event; Cognito has no attribute-change trigger); the admin table may drift from Cognito until a re-sync; revisit if editing is ever added | T02-01, T03-04 | Open |
| R-13 | Cognito default e-mail sender is limited to a small daily quota (50 e-mails/day per AWS docs at the time of writing), so sign-up tests can stop receiving codes | Low | Low | Enough for learning; switch to Amazon SES only if the quota is hit (new task) | T02-01, T02-06 | Open |
| R-14 | PostgreSQL 14 (Week 1 build): RDS standard support ends 2027-02-28; from 2027-03-01 RDS Extended Support is charged per vCPU-hour (estimate at the PG 11–13 rate, $0.122/vCPU-h in eu-central-1: ~$178/month for 2 vCPUs, ~13× the instance). Local `docker-compose.yml` runs PostgreSQL 17 | Medium | High | Upgrade to a supported major as a dedicated task, or remove the instance, before 2027-02-28; T03-02 aligns `docker-compose.yml` with the RDS major (PostgreSQL 14) and keeps the Week 3 SQL valid on 14–17 (no syntax newer than 14) | owner, T03-02 | Open |
| R-15 | Week 1 resources and Lambda code exist only in AWS (console-built): the code is not in Git, settings are not reproducible, console edits can overwrite code deployed from Git | High | Medium | Known settings in ENVIRONMENT.md, the rest supplied by the owner on demand (facts F1–F5, step 1 of the T03-03 runbook); Week 3 brings `sync` (T03-02 runner, T03-04 upsert) and `admin` (T03-06) into Git and adds `post-confirmation` from Git; `chatbot` follows in Week 5 (T05-02 code, T05-03 upload replaces the Week 1 placeholder); no console code edits of a function once its code is in Git; IaC task T00-03 | T03-03, T03-05, T03-07, T05-02, T05-03 | Open |
| R-16 | With Q-18 A every function connects as the one DB user registered with RDS Proxy (the master user as built), so the API function could change the schema or data beyond its needs | Medium | Medium | Accepted for Week 3 by the owner with Q-18 A (2026-11-13; single learning environment): the admin handler runs only parameterised `SELECT`s, the sync handler one upsert per event and the repository's migration files only on the owner's explicit `migrate` invoke (ADR-017 revised); per-function DB roles (each with its own proxy secret) proposed as a later task when the owner wants it. *Week 5:* `chatbot` runs LLM-generated `SELECT`s as the same user — extension accepted with Q-23 A (R-19) | T03-06, T03-04, T05-02 | Accepted (OWNER, 2026-11-13); Week 5 extension accepted (OWNER, 2026-11-25) |

---

## 3. Closed items

| ID | Resolution | Date | Decided by |
|---|---|---|---|
| <a id="q-24"></a>Q-24 | Week 6 logger — option A: own zero-dependency wrapper `lambdas/shared/obs.py` (envelope `timestamp`, `level`, `message`, `service`, `cold_start`, `aws_request_id`, `correlation_id`, `xray_trace_id` + EMF block in the one existing line per invocation); **no Powertools** (neither in the zips nor as a layer). Recorded as ADR-012 (revised, Accepted); ADR-015 library list amended. Owner directive "maximum economy of resources and money" applied in spec 14: 5 EMF metrics (`durationMs` × `service`, `sql_rows` × chatbot; the `[service, mode]` dimension set dropped — per-mode latency from Logs Insights), log retention 7 days. T06-01 unblocked | 2026-11-27 | OWNER |
| <a id="q-25"></a>Q-25 | Week 6 tracing — option A: Lambda active tracing on all four functions + `aws-xray-sdk` (+ `wrapt`) — `patch(["botocore"])` + one remote subsegment `aws-challenge-db` per DB phase; X-Ray default sampling (no custom sampling rules, groups or Insights). **W6-G3 deviation accepted:** the X-Ray map starts at the Lambda functions; Browser, CloudFront and API Gateway are not X-Ray nodes (HTTP API has no X-Ray, ADR-003), API Gateway → Lambda correlated by the access log's `correlation_id`. Recorded as ADR-023 (Accepted); R-22, R-23 stay open. T06-01, T06-02 unblocked | 2026-11-27 | OWNER |
| <a id="q-26"></a>Q-26 | Week 6 alarm — option A: one alarm `aws-challenge-errors`, metric math `AWS/ApiGateway 5xx` (ApiId) + `AWS/Lambda Errors` (`aws-challenge-sync`), `≥ 300` per 300 s, 1 of 1, missing data not breaching, action SNS standard topic `aws-challenge-alerts` with one e-mail subscription; no other alarm (≈ $0.20/month always on). Spec 14 §Alarm | 2026-11-27 | OWNER |
| <a id="q-27"></a>Q-27 | Deferred Week 3 items — HTTP API access log in JSON on `$default` → `/aws/apigateway/aws-challenge-api` (retention 7 days, format in spec 14): **yes**; stage throttling: **not in Week 6** (later task if wanted; R-21) | 2026-11-27 | OWNER |
| <a id="q-21"></a>Q-21 | Week 5 orchestration — option A: `aws-challenge-chatbot` calls Bedrock **directly** (`bedrock-runtime` `Converse` once per `sql` question, Titan V2 `InvokeModel` otherwise), **no Bedrock Agent** — no agent, action group, alias, agent role, `bedrock-agent-runtime` endpoint or `bedrock:InvokeAgent`. Step S2 ("if 'sql' → Bedrock LLM → SQL, else embedding + pgvector similarity") is exactly this; the task line's "through a Bedrock Agent" is a recorded deviation (ARCHITECTURE §2). Recorded as ADR-021 (Accepted); options above and in [design/semantic-search](design/semantic-search.md) §Alternatives | 2026-11-25 | OWNER |
| <a id="q-22"></a>Q-22 | Week 5 LLM — **Amazon Nova Micro via the EU geo cross-region inference profile `eu.amazon.nova-micro-v1:0`** (cheapest; the curriculum sets no model requirement; Claude 3 Sonnet of the materials not usable from eu-west-1); `Converse`, temperature 0, `maxTokens` 300; Nova Lite stays the fallback (code constant + IAM ARNs). The owner confirms the profile id, destination regions and model state in the console (T05-01 step 1); consequences in R-20. Recorded as ADR-022 (Accepted) | 2026-11-25 | OWNER |
| <a id="q-23"></a>Q-23 | Week 5 DB privileges for LLM-generated SQL — option A: master DB user (R-16 extended) + `sqlglot` guard (single plain `SELECT` on `users` only, column/function/cast allowlists, `embedding` never, `LIMIT` ≤ 100, executed text = guard rendering) + `BEGIN READ ONLY` + `SET LOCAL statement_timeout = '4s'` + `ROLLBACK`, row cap, admins only; **R-19 accepted**. No V3 migration, no extra DB role or secret. Detail: [design/semantic-search](design/semantic-search.md) §5, [spec 12](specs/12-chat-api.md) | 2026-11-25 | OWNER |
| <a id="q-15"></a>Q-15 | Embedding model — option c: **Amazon Titan Text Embeddings V2** (`amazon.titan-embed-text-v2:0`) in eu-west-1, in-region, **dimension 1024**, normalised output; column `vector(1024)`. **Deliberate deviation from W4-G2 (1536):** the only 1536-dim Titan model (Titan Embeddings G1 – Text) is not offered in eu-west-1 and would need a NAT gateway plus a cross-region call (≈ $39/month); the curriculum goal G7 names Titan, and V2 is the cheapest model with no Marketplace subscription. Rejected: Cohere Embed v4 at 1536 (third-party, not Titan), Titan G1 in eu-central-1 (NAT). Recorded as ADR-019 (Accepted; supersedes ADR-007, whose original value — Titan V2, 1024 — it matches); options in [design/vectorisation](design/vectorisation.md) §Alternatives. T04-01, T04-02, T04-03 unblocked | 2026-11-18 | OWNER |
| <a id="q-20"></a>Q-20 | Network path to Bedrock — option A, **on demand**: interface endpoint `com.amazonaws.eu-west-1.bedrock-runtime` in one private subnet (private DNS, own SG with TCP 443 from the Lambda SG), created by the owner for a working session and deleted afterwards (≈ $0.011/h instead of ≈ $8/month); while it is absent `sync` fails fast, stores the row with `embedding` NULL and does not raise; `embed-missing` fills the gaps later (R-18). Rejected: NAT gateway (≈ $39/month), embedding in `post-confirmation` (contradicts S2). Recorded as ADR-020 (Accepted). T04-01, T04-03 unblocked | 2026-11-18 | OWNER |
| R-05 | Closed by Q-15 (2026-11-18): the chosen model, Titan Text Embeddings V2, is offered in-region in eu-west-1; the owner confirms access and the model id in T04-01 | 2026-11-18 | OWNER |
| <a id="q-05"></a>Q-05 | Answered by the curriculum (Week 4): embeddings are stored in `users.embedding`, so the search runs over the users table (Week 5); the ≥ 1000-record test dataset is seeded by the `seed` action of spec 11 | 2026-11-17 | OWNER (curriculum) |
| R-07 | Closed: RDS Proxy supports RDS for PostgreSQL 10–18 (AWS docs checked), so it does not limit the version choice | 2026-11-05 | ARCH |
| <a id="q-01"></a>Q-01 | Decided by the Week 1 build: the CloudFront distribution managed by Amplify Hosting; "isolated VPC" refers to the backend. Proof by response headers (AC-01.1); Amplify app id/domain not recorded yet (ARCHITECTURE §4) | 2026-11-12 | OWNER |
| <a id="q-03"></a>Q-03 | Decided by the Week 1 build: `eu-west-1` (ADR-009, ARCHITECTURE §4) | 2026-11-12 | OWNER |
| <a id="q-04"></a>Q-04 | Decided by the Week 1 build: GitHub (local `origin` remote `github.com/maxim-semenko/aws_challenge`), connected to Amplify Hosting (Week 1 accepted by the owner) | 2026-11-12 | OWNER |
| <a id="q-06"></a>Q-06 | Answered by the curriculum (Week 5): Bedrock Agent, NL→SQL when the query contains "sql", otherwise embedding similarity; designed when Week 5 is planned; ADR-010 superseded | 2026-11-12 | OWNER (curriculum) |
| <a id="q-07"></a>Q-07 | Decided by the Week 1 build: a single environment, resource names `aws-challenge-<name>` (CLAUDE.md §7, ARCHITECTURE §4) | 2026-11-12 | OWNER |
| <a id="q-08"></a>Q-08 | Decided by the Week 1 build: 2 public + 2 private subnets in 2 AZs, S3 gateway endpoint, NAT not confirmed (ARCHITECTURE §4, R-09); ADR-005 superseded | 2026-11-12 | OWNER |
| <a id="q-09"></a>Q-09 | PostgreSQL 14, as in the curriculum and the build; minor version not recorded yet; consequences in R-14 | 2026-11-12 | OWNER |
| <a id="q-10"></a>Q-10 | The three Week 1 functions were created manually in Python; runtime version, architecture, memory, timeout and the probe's driver not recorded yet (the owner supplies them for T02-02); T01-03 (Java handlers) deleted as obsolete; ADR-015 | 2026-11-12 | OWNER |
| <a id="q-11"></a>Q-11 | Decided by the Week 1 build (local SDK set-up on the owner's machine); agents use no SDK against AWS (CLAUDE.md §3.11) | 2026-11-12 | OWNER |
| <a id="q-12"></a>Q-12 | Option C, amended 2026-11-12: **agents have no AWS access**; the owner performs every AWS change manually in the console; the `devops` agent prepares a step-by-step console runbook (with the exact values to enter) in the task, the owner executes it and reports back the resulting identifiers and screenshots; evidence of AWS state comes from the owner; the `tester` verifies AWS-side ACs from that evidence and local ACs (SPA build, pytest) itself (CLAUDE.md §3.11). IaC in a separate later task (T00-03, tool per Q-02). Week 1 built manually and accepted by the owner; IaC ACs (AC-01.4, AC-02.9) deferred to T00-03 | 2026-11-12 | OWNER |
| <a id="q-13"></a>Q-13 | Closed by ADR-015: Python Lambda functions; `sync` moved to Week 3 with the curriculum. *Amended 2026-11-16 (owner):* runtime Python 3.12 (ADR-015 revised); no `migrate` function (ADR-017 revised) | 2026-11-12 | OWNER |
| <a id="q-14"></a>Q-14 | Registration fields — option C: custom attributes `custom:country` (String), `custom:height`, `custom:weight` (Number) created without min/max constraints in Cognito; all validation in the SPA with the proposed ranges unchanged; required standard attributes `given_name`, `family_name`, `email` (sign-in, auto-verified), `gender`, `birthdate`. Field table (single home): [spec 04 §Inputs](specs/04-user-registration-and-sign-in.md#inputs); decision recorded in [design/authentication](design/authentication.md); consequences in R-11, R-12. T02-01, T02-04 unblocked | 2026-11-12 | OWNER |
| <a id="q-16"></a>Q-16 | Database migrations — option A: versioned SQL files applied by a Python runner inside the VPC, invoked by the owner from the console Test tab; recorded as ADR-017 (Accepted, replaces ADR-008); detail and rejected options in [design/user-sync](design/user-sync.md) §2, §Alternatives; contract in [spec 06](specs/06-users-table-and-migrations.md). T03-02, T03-03 unblocked. *Amended 2026-11-16 (owner):* no function `aws-challenge-migrate`; the runner is a module of `aws-challenge-sync` (files `lambdas/sync/migrations/V<n>__<description>.sql`), reached by the direct invoke `{"action":"status"\|"migrate"}`, while EventBridge `UserConfirmed` events go to the upsert; reason: only the curriculum's functions (plus the ADR-016 trigger); ADR-017 revised | 2026-11-13, amended 2026-11-16 | OWNER |
| <a id="q-17"></a>Q-17 | Sync chain wiring — option A: PostConfirmation trigger `aws-challenge-post-confirmation` (outside the VPC) → `PutEvents` to the custom bus `aws-challenge-events` → rule `aws-challenge-user-confirmed` → `aws-challenge-sync`; recorded as ADR-016 (Accepted); detail and rejected options (CloudTrail + default bus, SQS + Pipes) in [design/user-sync](design/user-sync.md) §3, §Alternatives; contract in [spec 07](specs/07-user-sync.md). T03-04, T03-05 unblocked | 2026-11-13 | OWNER |
| <a id="q-18"></a>Q-18 | Database credentials and network path — option A: IAM authentication to RDS Proxy (local auth token, TLS, `rds-db:connect` on the proxy `dbuser` ARN), no egress from the private subnets in Week 3 ($0; rejected: Secrets Manager interface endpoint ≈ $8/AZ-month, NAT ≈ $39/month); recorded as the revised ADR-006 (Accepted); R-16 accepted. The owner facts F1–F5 are not a blocker: they are collected as step 1 of the T03-03 runbook (fact list there) and recorded in ENVIRONMENT.md. T03-02 … T03-07 unblocked | 2026-11-13 | OWNER |
| <a id="q-19"></a>Q-19 | Personal page source — option A: profile values stay from Cognito (`fetchUserAttributes`, ADR-013 unchanged); `GET /api/me` returns identity and groups from the token claims (no DB call) and drives the role line and the admin-only nav; detail in [design/admin-api](design/admin-api.md), [spec 08](specs/08-admin-api.md), [spec 09](specs/09-admin-page-and-role.md). T03-06, T03-08 unblocked. *Amended 2026-11-17 (owner, ADR-018):* no `GET /api/me`; the role line and the nav read `cognito:groups` from the access token | 2026-11-13 | OWNER |
| R-01 | Closed: Spring Boot is not used (ADR-015) | 2026-11-12 | OWNER |
| R-03 | Closed: `aws-serverless-java-container` is not used (ADR-015) | 2026-11-12 | OWNER |
| R-04 | Closed: the backend draft was deleted by the owner; the remaining `frontend/src` draft is handled by T00-04 (build), T02-04 (auth screens) and T02-05 (API client sends the access token, ADR-004) | 2026-11-12 | OWNER |
| R-08 | Closed: SnapStart is not used (ADR-015) | 2026-11-12 | OWNER |
