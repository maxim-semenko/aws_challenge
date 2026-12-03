---
id: T06-04
title: "Week 6 acceptance check"
phase: P6-logging
status: Done
agent: tester
skills: [test-master]
depends_on: [T06-01, T06-02, T06-03]
blocked_by: []
design: null  # acceptance task without a feature of its own (CLAUDE.md §3.3); checks design observability
spec: ../../specs/14-observability.md
acceptance: [AC-14.1, AC-14.2, AC-14.3, AC-14.4, AC-14.5, AC-14.6, AC-14.7, AC-14.8, AC-14.9, AC-14.10, AC-14.11, AC-14.12, AC-14.13, AC-14.14, AC-14.15, AC-14.16, AC-14.17, AC-14.18, AC-14.19, AC-14.20]
---
# T06-04 — Week 6 acceptance

## // BUSINESS CONTEXT

Close Week 6 (logging): confirm that W6-G1 … W6-G3 and S1 … S6 are met as decided by the owner (Q-24 … Q-27), with
the recorded deviation for the X-Ray map (ADR-023), and that Weeks 3–5 behaviour did not regress.

## // TECHNICAL CONSTRAINTS

- No AWS access (CLAUDE.md §3.11): AWS-side ACs only from owner evidence in T06-02/T06-03 Notes; local ACs
  (AC-14.1 … AC-14.7) re-run by the tester (pytest, `package.py`, zip hashes equal T06-01 Notes).
- Every AC of spec 14 gets pass / fail / waived (waived only by the owner) with the evidence reference; deviations
  listed with their ADR/Q.
- Requirements traceability of [week-06](../../requirements/week-06-logging.md) checked row by row.

## // SCOPE

**Implement**
- Acceptance report in Notes: AC table, W6-G1 … W6-G3 and S1 … S6 verdicts, open risks (R-10, R-22, R-23, R-24, R-02),
  cost observations (custom metrics, alarm, Live Tail minutes)

**Exclude**
- Fixes (back to T06-01 … T06-03); E2E suite (not yet introduced)

**Interfaces that must match**
- Spec 14 ACs; task Notes of T06-01 … T06-03.

## Definition of Done

- [ ] Report complete; status `Review` here and in [PLAN.md](../../PLAN.md); the owner sets `Done`

## Notes

- 2026-11-26: created by Week 6 planning (`Todo`, runs last).
- 2026-11-27: Q-24 … Q-27 answered by the owner (ADR-012, ADR-023 Accepted; W6-G3 deviation accepted).
- 2026-12-03: Week 6 acceptance closed on the owner statement ("everything works") plus the T06-03 evidence: structured JSON logs with the spec 14 envelope (W6-G1), saved Insights queries ~2.0 s on 56 records (W6-G2, borderline, accepted), EMF metrics durationMs/sql_rows (S3), Live Tail (S4), X-Ray map Lambda → aws-challenge-db / bedrock-runtime (W6-G3 per ADR-023; R-22 not triggered), alarm aws-challenge-errors created, state OK, SNS subscription confirmed (alarm e-mail test accepted on the owner statement). Deviations: map starts at Lambda (ADR-023); no Powertools (ADR-012).
- 2026-12-03: set to `Done` by the owner (Week 6 closed; course complete).
