# Design review

How the design check works, and how to swap each of its parts. Why it is built this way: [decisions/design-review-options.md](../decisions/design-review-options.md).

## How it fits together

```mermaid
flowchart LR
    RULES["Rulebook<br/>docs/design-principles.md"] --> REVIEW
    DIFF["PR diff"] --> REVIEW
    REVIEW["Reviewer<br/>design-review skill,<br/>run by claude-code-action"] --> VERDICT["Verdict JSON<br/>(the contract)"]
    VERDICT --> NOTES["Notes on the diff"]
    VERDICT --> COMMENT["PR comment"]
    VERDICT --> GATE["Pass / fail"]
```

Each part only knows the one next to it. The **verdict** sits between the reviewer and everything after it. Any reviewer that produces it can replace the current one without changing the steps that read it.

## The contract: the verdict

The reviewer step in [.github/workflows/design-review.yml](../.github/workflows/design-review.yml) has the id `review` and sets one output, `structured_output`: a JSON string of this shape. The authoritative copy is the `--json-schema` in the workflow.

```json
{
  "verdict": "pass | fail",
  "report": "Markdown report, posted as the PR comment",
  "findings": [
    { "tier": "rule | preference", "id": "R3", "file": "backend/...", "line": 12, "message": "..." }
  ]
}
```

`verdict` is `fail` exactly when at least one finding has the tier `rule`.

## The skill runs from the base branch

`claude-code-action` treats the PR head as untrusted. Before Claude starts, it replaces `.claude/`, `CLAUDE.md` and similar config with the base branch's copies. So the review always runs the skill as it is on the base branch, and a PR cannot weaken the skill that reviews it.

What follows from that:

- An edit to `.claude/skills/design-review/` takes effect on PRs opened after it merges, not on its own PR.
- If the base branch has no skill yet, the workflow skips the review and says so in the PR comment. Without that step, Claude would find no skill and improvise a review.
- `docs/design-principles.md` is not on that list, so the rulebook is read from the PR. A PR that changes a rule is reviewed against the new rule.

## Swapping a part

| To change | Edit | Nothing else changes because |
| --- | --- | --- |
| **The rules** | `docs/design-principles.md` only | The skill reads the rules from it on every run |
| **The model** | `--model` in the workflow's `claude_args` | |
| **How it's paid for** | The auth input of the `review` step: `claude_code_oauth_token` (subscription), `anthropic_api_key` (API), or `use_bedrock` / `use_vertex` with the cloud's credentials. Store the matching repository secret | The action takes any of them |
| **The reviewer** | Replace the `review` step with any step that has `id: review` and writes the verdict to `$GITHUB_OUTPUT` as `structured_output`. For example, a script that sends the diff and the rulebook to another LLM, or one that converts a third-party tool's output | The notes, comment and pass/fail steps only read the verdict |
| **Where the report goes** | The `Post the report on the PR` step (for example, swap the sticky-comment action for `gh pr comment`) | It reads `report.md`, written from the verdict |
| **A rule that tools can check exactly** | Write a test or linter rule for it (like `backend/tests/pipeline/test_boundaries.py`), then list the rule under _Enforced by tooling_ in the rulebook | The CI job ([ci.yml](../.github/workflows/ci.yml)) runs it with `make check`, and the reviewer skips anything listed there |
| **Replace the whole check with a third-party app** | Delete the workflow and the skill. Point the app's custom instructions at `docs/design-principles.md` | The rulebook stays the single source of the rules. You lose the pass/fail gate unless the app can block a merge |

Locally, `/design-review` runs the same skill with whatever model your Claude Code session uses, and prints the report instead of returning JSON.
