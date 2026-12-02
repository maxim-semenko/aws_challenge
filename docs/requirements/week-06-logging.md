# Requirements — Week 6: Logging

Source: challenge curriculum, "Week 6: Logging" (Alex Ramasheuski, 2025-09-02), screenshot provided by the owner on
2026-11-26. Translated to English. This file is the input for design docs and specs; it is not edited except to fix
the export.

## Task (as given)

Introduce a single log format (JSON + EMF) and X-Ray tracing for all functions; set up alerts.

## Week goals (as given)

| # | Goal |
|---|---|
| W6-G1 | All Lambdas write structured logs (level, service, correlation_id) |
| W6-G2 | CloudWatch Logs Insights returns a result set in < 2 s |
| W6-G3 | The X-Ray map shows the full path Browser → CloudFront → API Gateway → Lambda → RDS |

## Implementation steps (as given)

| # | Step |
|---|---|
| S1 | Plug in the Powertools logger or an own JSON wrapper; include the fields cold_start, aws_request_id |
| S2 | In the Lambda settings choose "JSON structured logs" |
| S3 | Add EMF for custom metrics (ms, sql_rows) |
| S4 | Enable Live Tail and Insights queries for testing |
| S5 | Activate X-Ray tracing in every Lambda and in API Gateway |
| S6 | Create a CloudWatch Alarm on errors ≥ 1 RPS over 5 min |

## Materials (as given)

JSON log format for Lambda · Advanced logging controls · Article on the importance of structured logging ·
Accelerate troubleshooting with structured logs · X-Ray + Lambda docs.

## Traceability

Design: [observability](../design/observability.md) (Accepted 2026-11-27). Accepted deviation (Q-25 A, ADR-023): the X-Ray map starts
at the Lambda functions — HTTP APIs have no X-Ray tracing, CloudFront emits no segments, the browser is not
instrumented; API Gateway → Lambda is correlated through logs.

| Requirement | Spec | Acceptance criteria | Tasks |
|---|---|---|---|
| Task: one log format (JSON + EMF) and X-Ray for all functions; alerts | [14](../specs/14-observability.md) | AC-14.1, AC-14.4, AC-14.15, AC-14.17 | T06-01, T06-02 |
| W6-G1 structured logs (level, service, correlation_id) | [14](../specs/14-observability.md) | AC-14.1, AC-14.2, AC-14.9 | T06-01, T06-03 |
| W6-G2 Logs Insights result < 2 s | [14](../specs/14-observability.md) | AC-14.12 (saved queries, last 1 h) | T06-02, T06-03 |
| W6-G3 X-Ray map Browser → CloudFront → API Gateway → Lambda → RDS | [14](../specs/14-observability.md) | AC-14.16 (per Q-25), AC-14.14 (log correlation API GW → Lambda) | T06-01, T06-02, T06-03 |
| S1 Powertools logger or own JSON wrapper; cold_start, aws_request_id | [14](../specs/14-observability.md) | AC-14.1, AC-14.3 | T06-01 |
| S2 Lambda "JSON structured logs" | [14](../specs/14-observability.md) | AC-14.8, AC-14.9 | T06-02, T06-03 |
| S3 EMF custom metrics (ms, sql_rows) | [14](../specs/14-observability.md) | AC-14.4, AC-14.13 | T06-01, T06-03 |
| S4 Live Tail and Insights queries | [14](../specs/14-observability.md) | AC-14.10, AC-14.11, AC-14.12 | T06-02, T06-03 |
| S5 X-Ray in every Lambda and in API Gateway | [14](../specs/14-observability.md) | AC-14.6, AC-14.15, AC-14.16 (API Gateway: deviation, Q-25) | T06-01, T06-02, T06-03 |
| S6 alarm on errors ≥ 1 RPS over 5 min | [14](../specs/14-observability.md) | AC-14.17, AC-14.18 | T06-02, T06-03 |
| Deferred to Week 6 (2026-11-17): API access log | [14](../specs/14-observability.md) | AC-14.19 (per Q-27) | T06-02 |
