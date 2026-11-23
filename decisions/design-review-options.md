# Design review: options considered

**Goal:** keep the code's design consistent as it grows. Every pull request should be checked against the same written rules, and a broken rule should block the merge.

**Decision:** E and C together. Our own `design-review` skill runs in CI through Anthropic's ready-made GitHub Action (`claude-code-action`), on my Claude subscription. Next to it, a CI job runs the linters and tests (`make check`, [ci.yml](../.github/workflows/ci.yml)). How it works and how to swap each part: [docs/ci-and-testing/design-review.md](../docs/ci-and-testing/design-review.md).

## Options

| Option | For | Against |
| --- | --- | --- |
| **A. Third-party AI review app** (CodeRabbit, Copilot code review, Qodo PR-Agent, Greptile) | Nothing to build. Inline comments and PR summaries out of the box | General review, not a check against our rules. Custom instructions live in each tool's own config, a second copy of the rules. Comments on the PR but doesn't give a clear pass/fail to gate the merge on. Another paid subscription for a private repo, and another vendor reading the code |
| **B. Ready-made review action with its default prompt** (`claude-code-action` with a generic "review this PR" prompt) | A few lines of YAML | Same problem as A: it reviews against general good practice, not R1–R8. Gives free text, so there's nothing to fail the check on |
| **C. Linters and tests only** (import-linter, semgrep, custom ruff rules, AST tests like `test_boundaries.py`) (chosen, alongside E) | Free, fast and exact. No usage limits | Only covers structural rules (imports, names matching a pattern). Can't judge whether a docstring's promise is pinned by a contract test, whether a module is just a pass-through, or whether a design scales |
| **D. Local check only** (`/design-review` by hand or in a pre-push hook) | Free, and the same skill | Optional, so easy to skip. The result never shows up on the PR |
| **E. Our own skill, run by the ready-made action** (chosen) | The rules live in one place, the skill ([SKILL.md](../.claude/skills/design-review/SKILL.md)), used by both the CI check and the local `/design-review`. CI takes it from the base branch, so a PR cannot loosen the rules it is reviewed against. Rules gate the merge, preferences only comment. The action handles running Claude, so we only write the prompt and the output format | We maintain the skill. A review takes a few minutes, and the check can fail on usage limits rather than on the code |

E keeps the parts of the others that hold up. It uses B's action to run Claude, and D's local command is the same skill. C isn't an alternative to E; it complements it. The linters and tests run as their own free CI job for everything they can check exactly (formatting, types, the import ban), and the review covers only what they can't. Each rule sits in the cheapest check that can enforce it.

## Paying for it

| Option | Cost | Trade-off |
| --- | --- | --- |
| Anthropic API key | Pay per review. About $0.77 for the 1,800-line MIC-31 diff, less for normal PRs | Predictable and independent of my own Claude use |
| **Claude subscription token** (chosen) | Nothing extra | Shares the 5-hour usage limit with my interactive sessions. A used-up limit fails the check until it resets |
| Amazon Bedrock or Google Vertex | Billed by the cloud provider | Only worth it if the project already runs there |

## When to revisit

- **Reviews hit the usage limit often:** switch to an API key, or review only when a PR is opened or marked ready (drop `synchronize`).
- **A rule becomes mechanical** (for example, a name check): move it to a test or linter (option C) and list it under _Enforced by tooling_.
- **A team joins:** option A's inline-comment experience may be worth paying for. Point its custom instructions at the skill's rules, and keep this check as the gate.
