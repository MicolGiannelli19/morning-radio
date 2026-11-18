---
name: design-review
description: Check a branch's diff against this repo's design principles (docs/design-principles.md) and give a pass/fail verdict. Use before opening a PR, when asked whether a change follows the design principles, or when CI runs the design check.
argument-hint: "[base ref, default origin/main]"
---

Review the diff between `HEAD` and a base ref against [`docs/design-principles.md`](../../../docs/design-principles.md). That file is the only rulebook: every finding cites a rule or preference from it by id or heading. Findings not grounded in it are out of scope.

## 1. Pin the diff

The base is the argument, or `origin/main` if none was given. Run `git rev-parse <base>`, then `git diff --stat <base>...HEAD`. If the ref does not resolve, or the diff is empty, stop and report that as the verdict's summary with `verdict: "pass"` and no findings.

Done when you have the list of changed files and the full diff (`git diff <base>...HEAD`).

## 2. Load the rulebook and its references

Read `docs/design-principles.md` in full. Then read what the diff makes relevant: `CONTEXT.md` when new public names appear (R6), the ADRs and `docs/architecture.md` sections the changed modules implement (R7), and the existing Protocol, fake and contract test for any component the diff touches (R1, R2).

## 3. Apply every rule to every changed file

Walk the rules R1 to R8 against each changed file, then the preferences. Read surrounding code when a hunk alone cannot settle a rule: for R3, look for the matching test file; for R1, check whether a constructed class is a concrete adapter.

- A **rule** finding needs a file, a line, the rule id, and the quoted code. If you cannot quote the line that breaks the rule, it is not a rule finding.
- A **preference** finding is phrased as a judgement ("possible pass-through: ...") and never affects the verdict.
- Skip anything listed under _Enforced by tooling_.
- Report each problem once, under the most specific rule.

Done when every rule has been checked against every changed file, and each one either passed or has a finding with a quoted line.

## 4. Report

Verdict is `fail` if there is at least one rule finding, otherwise `pass`.

When a JSON schema was supplied (CI), return exactly that object. Otherwise print:

```
## Design review: PASS | FAIL

### Rules
- **R3** `backend/pipeline/index/rank.py:12`: <one sentence>. `<quoted line>` → <fix>

### Preferences
- **Deep modules** `path:line`: <one sentence>

<one line: n rule findings, m preferences, worst issue>
```

Leave out an empty section. Keep the whole report under 400 words; a long list of preferences is trimmed to the five that matter most.
