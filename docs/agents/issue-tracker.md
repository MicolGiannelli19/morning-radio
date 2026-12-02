# Issue tracker: Linear

Issues, specs and wayfinder maps for this repo live in Linear, managed through the Linear MCP server (`claude.ai Linear`). If the Linear tools are unavailable, stop and tell the user to sign in to the Linear connector in their claude.ai connector settings. Do not fall back to GitHub Issues or local files.

## Where

- **Workspace / team:** workspace `Jobs-micla`, team `Micla-taskflow` (key `MIC`, so issues are `MIC-n`)
- **Project:** `Morning Radio` (`P-MIC-4`). Every issue a skill creates goes into this project. Never create issues outside it: the team also holds unrelated work. The earlier `Morning Briefing` project (`P-MIC-3`) holds the morning-brief issues.
- **Link:** https://linear.app/micla-taskflow/project/morning-radio-97ef5572f1f1
- **Statuses:** Backlog → Todo → In Progress → In Review → Done; Canceled and Duplicate for closing without doing.

## Conventions

- **Create an issue:** create it in the team and project above, with a Markdown description.
- **Read an issue:** fetch the issue and its comments. Issues are referenced by their identifier (e.g. `MIC-12`) or URL.
- **List issues:** list issues in the project, filtered by label and status as needed.
- **Comment:** add a comment to the issue.
- **Labels:** apply or remove labels by name. If a label doesn't exist yet, create it in the team first.
- **Close:** move the issue to a completed status ("Done"), or a canceled status for `wontfix`, and add a closing comment.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Linear holds the issues; PRs stay on GitHub and are not triaged.)_

## When a skill says "publish to the issue tracker"

Create a Linear issue in the project above.

## When a skill says "fetch the relevant ticket"

Fetch the Linear issue by identifier or URL, including its comments.

## Wayfinding operations

Used by `/wayfinder`. The **map** is a single parent issue with **child** issues as tickets.

- **Map:** one issue labelled `wayfinder:map`, holding the Destination / Notes / Decisions-so-far / Not-yet-specified / Out-of-scope body.
- **Child ticket:** a sub-issue of the map (set the map as its parent). Label it `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`).
- **Blocking:** Linear's native "blocked by" issue relation, so the frontier is visible in Linear's UI. Create all children first, then add the relations in a second pass. If the relation can't be set through the tools available, fall back to a `Blocked by: MIC-n, MIC-n` line at the top of the child's description. A ticket is unblocked when every blocker is in a completed or canceled status.
- **Frontier query:** list the map's open sub-issues, then drop any with an open blocker or an assignee. The first one in map order wins.
- **Claim:** assign the issue to the user driving the map (and move it to "In Progress"). Do this first, before any other work.
- **Resolve:** post the answer as a comment, move the issue to "Done", then append a context pointer (issue title linked to its URL, plus a one-line gist) to the map's Decisions-so-far.
