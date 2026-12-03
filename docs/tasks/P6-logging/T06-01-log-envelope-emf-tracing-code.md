---
id: T06-01
title: "Shared log wrapper (envelope + EMF) and X-Ray SDK instrumentation in admin, chatbot, sync, post-confirmation (Python, pytest)"
phase: P6-logging
status: Done
agent: backend
skills: [python-lambda, admin-api, chatbot-api, user-sync, bedrock-embeddings, postgres-migrations, test-master]
depends_on: []
blocked_by: []
design: ../../design/observability.md
spec: ../../specs/14-observability.md
acceptance: [AC-14.1, AC-14.2, AC-14.3, AC-14.4, AC-14.5, AC-14.6, AC-14.7]
---
# T06-01 — Log envelope, EMF and X-Ray instrumentation (code)

## // BUSINESS CONTEXT

Week 6 S1/S3/S5 and W6-G1: every function writes one structured JSON line per invocation with `level`, `service`,
`correlation_id`, `cold_start`, `aws_request_id`, carries EMF metrics (ms, `sql_rows`) in that line and is traced in
X-Ray down to the database and Bedrock. Today each function prints its own line by hand; this task moves the common
part into one shared module and adds tracing, without changing any API response or function result.

## // TECHNICAL CONSTRAINTS

- Owner decisions 2026-11-27 (design `Accepted`): Q-24 A (own wrapper, no Powertools) and Q-25 A (`aws-xray-sdk`,
  default sampling); economy directive — no metric, dimension or log line beyond spec 14.
- Conventions of the `python-lambda` skill: Python 3.12 runtime (no 3.13-only API), `lambda_handler(event, context)`,
  no network call at import (`patch(["botocore"])` is local), pytest with doubles (no AWS, no DB, no X-Ray daemon).
- Contract exactly as spec 14 §Outputs: envelope keys and rules, replaced keys, EMF directives (5 metrics, dimension
  `service` only, nothing more), DB subsegment name/namespace/`sql` fields, annotations allowlist, logger levels. Function fields of specs 06,
  07, 08, 10, 11, 12 keep name and meaning; `WARNING` → `WARN`.
- One shared module `lambdas/shared/obs.py` (no copy per function); DB tracing hook in `lambdas/shared/db.py` or in
  `obs.py`, used by every DB phase (`admin`, `chatbot` search, `sync` upsert/actions/migrator).
- A tracing or wrapper failure never changes a response, a return value or a raised error (spec 14 Behaviour 1, 4).
  `post-confirmation` still never raises and returns the Cognito event unchanged.
- Dependencies: `aws-xray-sdk==2.16.0` and `wrapt==2.5.2` (re-check latest at implementation, pin exact) in the
  `requirements.txt` of **all four** functions (`post-confirmation` gets one for the first time) and in
  `lambdas/requirements-dev.txt`; `botocore` comes from the runtime (not pinned). `package.py`: add `--platform any`
  (spec 14 Behaviour 5) and extend `lambdas/tests` for it; the pure-Python check stays.
- Logging hygiene (CLAUDE.md §7) unchanged; X-Ray must never receive SQL text, query text, prompts, vectors or values.
- No AWS change, no upload (T06-02, T06-03); no change to routes, responses, SQL, migrations or the dispatch table.

## // SCOPE

**Implement**
- `lambdas/shared/obs.py` (+ `lambdas/shared/tests/test_obs.py`): envelope, `cold_start`, `correlation_id` helpers,
  `xray_trace_id` parsing, EMF block, single print, X-Ray helpers (patch at import, DB subsegment context manager,
  context-missing ignored, annotations)
- The four functions and `sync` modules (`user_sync.py`, `vectors.py`, `migrator.py`, dispatcher) and `chatbot`
  (`search.py` DB phase): use the wrapper; `post-confirmation` reads `EventId`; tests updated for the new keys and
  extended for AC-14.1 … AC-14.6
- `requirements.txt` ×4, `requirements-dev.txt`, `package.py --platform any`, `lambdas/tests`
- Zip builds of all four functions with files / bytes / SHA-256 (hex + base64) in Notes (AC-14.7); import time of the
  extracted `post-confirmation` zip measured locally (R-02 indication)
- Skills: new `.claude/skills/observability/SKILL.md` (envelope, EMF table, tracing helpers, how to add a metric —
  spec change first, cost); updates `python-lambda` (log-line section → pointer, `--platform any`, new pins),
  `admin-api`, `chatbot-api`, `user-sync`, `bedrock-embeddings`, `postgres-migrations` (log-line pointers);
  `lambdas/README.md`

**Exclude**
- Lambda logging config, tracing toggles, IAM, access log, queries, alarm (T06-02); uploads and AWS checks (T06-03);
  Powertools (Q-24 A); SPA changes; stage throttling (Q-27)

**Interfaces that must match**
- Spec 14 envelope / EMF / trace names (T06-02 saved queries and T06-03 checks read them); access-log `correlation_id`
  = `requestContext.requestId`; DB env names of `db.py`; existing pytest doubles of `db`, Bedrock and EventBridge.

## Definition of Done

- [x] `pytest` green for `lambdas/shared`, `lambdas/admin`, `lambdas/chatbot`, `lambdas/sync`,
  `lambdas/post-confirmation`, `lambdas/tests` (counts ≥ Week 5, in Notes); four zips build; 3.12 check stated
- [x] Skills added/updated (done); ARCH review passed (2026-11-30, non-blocking findings in Notes)
- [ ] Status updated here (`Review`) and in [PLAN.md](../../PLAN.md)

## Notes

- 2026-11-26: created by Week 6 planning; `Blocked` by Q-24 (wrapper vs Powertools changes the code shape and
  dependencies) and Q-25 (whether the X-Ray SDK is added at all).
- 2026-11-27: Q-24 A, Q-25 A answered by the owner, design `Accepted` → `Todo` (startable). Spec 14 reduced the EMF
  set from 7 to 5 metrics (no `[service, mode]` directive) on the owner's economy directive.
- 2026-11-27 (backend): `In progress` → `Review`. PLAN.md row not touched (devops runbook work in parallel; the owner
  or architect syncs the index).
  - **Code:** new `lambdas/shared/obs.py` (`emit` = envelope + EMF + single print, never raises; `api_request_id`,
    `trace_id`; X-Ray: `aws_xray_sdk` import + `configure(context_missing="IGNORE_ERROR")` + `patch(["botocore"])` at
    import, failure → `_recorder = None`; `begin_db`/`end_db`; `aws_xray_sdk`/`botocore` loggers at `WARNING`).
    `shared/db.py`: `connect` opens the remote subsegment `aws-challenge-db` (`sql` = `database_type` + `url`
    host:5432/db only), `close_quietly` ends it, marking an in-flight exception with its **class name only** (empty
    stand-in exception — the SDK would record `str(exc)`); a connect failure ends it at once. All four handlers and
    `sync` `migrator`/`vectors`/`user_sync`/dispatcher call `obs.emit`; `function`/`awsRequestId`/`apiRequestId`/
    `eventId` removed, `WARNING` → `WARN`; `post-confirmation` reads `Entries[0].EventId` (correlation only when
    `published`); chatbot adds `sql_rows` = `rowCount` for `sql` + 200. No response, result, SQL, route or dispatch
    change. No annotations written (spec: "at most"; Lambda's facade segment cannot be annotated) — economy.
  - **Deps:** `aws-xray-sdk==2.16.0`, `wrapt==2.5.2` (latest on PyPI 2026-11-27) in all four `requirements.txt`
    (`post-confirmation/requirements.txt` new) and `requirements-dev.txt`; `package.py` adds `--platform any`
    (`lambdas/tests` asserts it).
  - **Tests** (temp venv outside the repo, `py -3.13`, pytest 9.2.0; one session each, Week 5 counts in brackets):
    `shared` 105 (78), `shared+admin` 201 + 6 skipped (169), `shared+chatbot` 394 + 22 skipped (364), `shared+sync`
    296 + 3 skipped (265), `shared+post-confirmation` 123 (91), `lambdas/tests` 7 (7) — all green; skips = optional
    PostgreSQL integration tests (not run). AC-14.1/14.4: autouse fixture `log_lines` in every function conftest
    validates **every** line any test writes (envelope, replaced keys absent, EMF directive per service, `sql_rows`
    only chatbot); 5 (metric, service) pairs = 4 × `durationMs` + `sql_rows`×chatbot. AC-14.2: correlation tests per
    function (API id / fallbacks, event `id` / fallbacks, `EventId` / fallbacks), trace-id parsing. AC-14.3:
    `test_cold_start_is_true_only_for_the_first_line_after_loading`. AC-14.5: existing sentinel tests now on
    `envelope.sentinel_text`, subsegment `sql` checked for no token/user. AC-14.6: recorder double (open/close around
    the DB phase, error class only, handled error not marked), broken recorder per function, no-segment no-op,
    `botocore` in `_PATCHED_MODULES`. Ran the suites 5× (a first flaky failure — EMF timestamp digits matching the
    sentinel "62" — fixed by `sentinel_text`).
  - **Smoke (local, simulated Lambda env from the extracted sync zip, emitter stubbed):** real `Subsegment`
    `aws-challenge-db`, namespace `remote`, parent = trace header, `cause` = `{type: ValueError}` without message.
  - **Zips** (`py -3.13 lambdas/package.py <fn>`, `--platform any`; no `.pyd`/`.so`; `wrapt` and `aws_xray_sdk` from
    `py3-none-any` wheels; rebuild gives the same hash):

    | Zip | Files | Bytes | SHA-256 (hex) | SHA-256 (base64) |
    |---|---|---|---|---|
    | `admin.zip` | 231 | 625769 | `dbc50a87ed8b04315da9626a05010b9834df86de031db8d5833378e62b473b8f` | `28UKh+2LBDFdqWJqBQELmDTfht4DHbjVgzN45itHO48=` |
    | `chatbot.zip` | 427 | 1482663 | `06ae311e3467b9dc92a164214c0c1f22619bfe2f1957795f03e0fafd05b9d93e` | `Bq4xHjRnudySoWQhTAwfImGb/i8ZV3lfA+D6/QW52T4=` |
    | `sync.zip` | 236 | 635658 | `ecab354256b99546b7045108caa6902c5855cf3a219efad45d39f415954e9d0a` | `7Ks1Qla5lUa3BFEIyqaQLFhVzzohnvrUXTn0FZVOnQo=` |
    | `post-confirmation.zip` | 143 | 198398 | `fd35b789895900da263d7b3b9fe7a87515166cd6e9886a6691aec7cafda4e335` | `/TW3iYlZANomPXs7n+eodRUWbNbpiGpmka7Hyv2k4zU=` |

  - **R-02 indication:** import of `lambda_function` from the extracted `post-confirmation` zip (after `boto3`,
    Windows laptop): 766 ms first (cold disk), then 329 / 337 ms — the SDK adds ≈ 0.3 s locally; AWS value not
    verified (AC-14.20, T06-03).
  - **3.12 check:** static check only — no 3.13-only API or syntax in the changed code.
  - **Skills:** new `.claude/skills/observability/SKILL.md`; updated `python-lambda`, `admin-api`, `chatbot-api`,
    `user-sync`, `bedrock-embeddings`, `postgres-migrations`; `lambdas/README.md`.
  - **Not verified:** anything on AWS (AC-14.8 … AC-14.20; X-Ray delivery from the VPC, R-22); optional integration
    tests against local PostgreSQL (not run). No commit.
- **ARCH review 2026-11-30: pass — no blocking findings, 5 non-blocking.**
  - Re-run (temp venv outside the repo, `py -3.13`): `shared` 105, `shared+admin` 201 + 6 s, `shared+chatbot` 394 + 22 s,
    `shared+sync` 296 + 3 s, `shared+post-confirmation` 123, `lambdas/tests` 7 — all green, = backend counts. Packager:
    four zips rebuilt, files / bytes / SHA-256 (hex + base64) identical to the table above; no `.pyd`/`.so`;
    `wrapt` and `aws_xray_sdk` from `py3-none-any` / `py2.py3` wheels.
  - Checked against spec 14: envelope keys and rules, `WARN`, replaced keys gone, `correlation_id` sources and
    fallbacks (API `requestId`, event `id`, `EventId` only when `published`), RFC 3339 `…mmmZ` timestamp = EMF
    `Timestamp`; EMF block valid (`_aws.Timestamp` epoch ms, one directive `Namespace` `aws-challenge`,
    `Dimensions` `[["service"]]`, `Metrics` `durationMs`/Milliseconds + `sql_rows`/Count only for chatbot `sql` + 200,
    numeric values and `service` at top level) → 5 custom metrics; no annotations or metadata; no change to
    responses, SQL, `sql_guard.py`, `search.py`, `llm.py`, routes or dispatch (diff reviewed).
  - Tracing safety (smoke from the extracted `sync.zip`, simulated Lambda env, daemon address unreachable): sampled →
    real remote subsegment `aws-challenge-db`, `sql` = `database_type` + `url` only, `cause` = class name, no message;
    `Sampled=0` → dummy subsegment, nothing sent; no trace header → SDK `WARNING` only, line written. UDP send is
    fire-and-forget inside a `try` (SDK `udp_emitter.send_entity`), so R-22 (no egress) can only lose subsegments,
    never fail an invocation. `post-confirmation` cold-start impact ≈ 0.3 s locally (AWS value: AC-14.20, T06-03).
  - Non-blocking findings:
    1. `lambdas/shared/obs.py:34` (`patch(["botocore"])`) — on an AWS error the SDK records `str(ClientError)` in the
       Bedrock / EventBridge subsegment `cause` (only URL signatures masked); spec 14 §Outputs ("forbidden in every
       trace: `str()` of a foreign exception") and the observability skill (line 50) say otherwise. Content is AWS
       error text, no request/response body (`bedrock-runtime`, `events` are not in the SDK parameter whitelist).
       Fix: architect proposes a spec 14 / skill wording that accepts AWS service error messages in SDK subsegments
       (owner to confirm); no code change.
    2. `lambdas/shared/obs.py:33` — `context_missing="IGNORE_ERROR"` is overridden by the env var
       `AWS_XRAY_CONTEXT_MISSING` that Lambda sets (`LOG_ERROR`), and Lambda's context never reaches context-missing
       (facade segment from `_X_AMZN_TRACE_ID`). Harmless; fix only the wording in the skill (line 51) when next
       touched.
    3. `lambdas/shared/obs.py:108-110` — if `add_exception` raises, `end_subsegment()` is skipped and the DB
       subsegment stays open for the rest of the invocation. Fix: call `_recorder.end_subsegment()` in a `finally`
       (or its own `try`). Low probability; can go with the next code change.
    4. AC-14.4 "set over all tests = exactly 5" is enforced per line (checker allowlist) plus per-case tests, not as
       one aggregate assertion (pytest runs one session per function). Acceptable; tester states it in T06-04.
    5. `lambdas/shared/db.py:1` — docstring "VPC Lambda functions (admin, sync)" omits `chatbot`. Nit.
- 2026-12-03: set to `Done` by the owner (Week 6 closed; course complete).
