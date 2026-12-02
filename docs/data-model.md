# Data model

The backend's data: what each model is, where it lives, and what replaces the files. The terms follow [CONTEXT.md](../CONTEXT.md). The Index's own records belong to the RAG pipeline ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)).

## Where data lives

| Data | Model | Today | Later |
| --- | --- | --- | --- |
| A user and their profile | `User`, containing `Profile` | `backend/data/users.json` | App DB rows: `app_user`, `profile`, shared `interest` rows |
| A briefing | `Briefing` | `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md` | App DB: a `briefing` row with `briefing_citation` rows |

Only the stores (`backend/app/store.py`) know the file layout ([ADR 0005](adr/0005-storage-behind-interfaces.md)). `ProfileUpdate`, `UserSummary`, `BriefingSummary` and `ErrorResponse` are API shapes, never stored.

## API models

<!-- BEGIN GENERATED DIAGRAM: uv run python -m scripts.gen_data_model_doc -->

_Generated from `backend/app/models.py` and the FastAPI routes. Do not edit by hand; edit the code and rerun `uv run python -m scripts.gen_data_model_doc`._

```mermaid
classDiagram
    class Profile {
        +str position
        +list~str~ interests
        +str location
    }
    class ProfileUpdate {
        +str position
        +str location
        +list~str~ interests
    }
    class User {
        +str id
        +str name
        +Profile profile
    }
    class UserSummary {
        +str id
        +str name
    }
    class BriefingSummary {
        +str id
        +date date
        +str headline
    }
    class Briefing {
        +str markdown
    }
    class ErrorResponse {
        +str detail
    }
    ProfileUpdate ..> Profile : to_profile()
    User *-- Profile : profile
    BriefingSummary <|-- Briefing
```
<!-- END GENERATED DIAGRAM -->

- **One model per concept**, shared by the API and the stores. Database rows stay inside the store module.
- **Input rules live on `ProfileUpdate`**, not `Profile`, so data saved under older rules still loads. At most 20 interests of 80 characters, because each interest is one retrieval per briefing.
- **Briefing ids are opaque strings.** Today the id is the date, so one briefing a day. Lists return `BriefingSummary`, without the body.
- **Briefing Markdown is untrusted**: it quotes scraped pages, so clients render it without raw HTML.

## App DB schema (decided, not built yet)

```mermaid
erDiagram
    APP_USER ||--|| PROFILE : has
    PROFILE ||--o{ PROFILE_INTEREST : lists
    INTEREST ||--o{ PROFILE_INTEREST : "followed in"
    APP_USER ||--o{ BRIEFING : receives
    BRIEFING ||--o{ BRIEFING_CITATION : cites
    RUN ||--o{ BRIEFING : produced

    APP_USER {
        uuid id PK "uuidv7()"
        text name
        timestamptz created_at
    }
    PROFILE {
        uuid user_id PK, FK
        text position
        text location
        timestamptz updated_at
    }
    INTEREST {
        uuid id PK
        text key UK "normalised: trimmed, case-folded (MIC-47)"
    }
    PROFILE_INTEREST {
        uuid user_id PK, FK
        uuid interest_id PK, FK
        smallint position "the user's order"
        text label "exactly as the user typed it"
    }
    BRIEFING {
        date as_of PK "partition key, one partition a day"
        uuid id PK "uuidv7()"
        uuid user_id FK "UNIQUE (user_id, as_of)"
        uuid run_id FK "its settings hold the prompt and renderer versions"
        text headline
        text markdown "rendered Markdown, COMPRESSION lz4"
        jsonb profile_snapshot "the profile it was built from"
        timestamptz created_at
    }
    BRIEFING_CITATION {
        date as_of PK, FK "partition key, same days as briefing"
        uuid briefing_id PK, FK
        smallint position PK
        uuid user_id "copied, for the history lookup"
        text source_id "plain value: the Index DB is a separate server"
        text url
        text title "copied from the Source"
        date published_at "copied from the Source"
        text cluster_id "the Story, so it is never repeated"
    }
    RUN {
        uuid id PK "uuidv7()"
        text kind "index, generate or seed"
        date as_of
        jsonb settings "models, prompt and renderer versions"
        jsonb metrics "counts, cost, time, scores"
        timestamptz started_at
        timestamptz finished_at
    }
```

- **Postgres 18** (for `uuidv7()`), SQLAlchemy 2.0 and Alembic. Postgres stores replace the file stores and pass the same contract tests.
- **Interests are shared rows**, so users with the same interest can share retrieval work. For now two interests match only apart from case and spaces.

### One briefing per user per day

`UNIQUE (user_id, as_of)`, so re-running generation replaces the day's briefing.

### Citations are rows, not just links in the Markdown

They make up the history the no-repeat rule reads. Each copies its source's URL, title and date, because the Index DB is a separate server and sources expire.

## Briefing storage

### Store briefings in Postgres, not in object storage

The rendered Markdown sits in the `briefing` row, saved in one transaction with its citations. That is about 8 GB a day at 1M users, which Postgres holds easily, while S3 is a poor fit for 5 KB files ([briefing-storage-options.md](../decisions/briefing-storage-options.md)).

### Keep one month, partitioned by day

`briefing` and `briefing_citation` are partitioned by day, so the nightly cleanup of data older than a month is one partition drop instead of millions of deletes.

## Model reference

`uv run pytest` fails if this section or the diagram above is out of date. Regenerate them with `cd backend && uv run python -m scripts.gen_data_model_doc`.

<!-- BEGIN GENERATED: uv run python -m scripts.gen_data_model_doc -->

_Generated from `backend/app/models.py` and the FastAPI routes. Do not edit by hand; edit the code and rerun `uv run python -m scripts.gen_data_model_doc`._

### Profile

What a user's briefings are personalised from.

Nested in: **User**.`profile`.

Used by: no route directly.

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `position` | `str` | yes |  |  |
| `interests` | `list[str]` | yes |  |  |
| `location` | `str` | yes |  |  |

### ProfileUpdate

The profile a user saves from the profile page.

Every field is trimmed and must be non-empty, though the interest list
itself may be empty. Repeated interests (ignoring case) are dropped,
keeping the first spelling. The caps keep one profile from fanning out
into an unbounded number of retrievals.

Used by: `PUT /api/v1/me/profile` (request).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `position` | `str` | yes | min length 1; max length 80 |  |
| `location` | `str` | yes | min length 1; max length 80 |  |
| `interests` | `list[str]` | yes | max 20 items; each min length 1, max length 80 |  |

### User

Someone who reads their own briefings. Stored; returned by `GET /me`.

Used by: `GET /api/v1/me` (response), `PUT /api/v1/me/profile` (response).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `id` | `str` | yes |  | Stable, URL-safe id; the stub login sends it. |
| `name` | `str` | yes |  | Display name. |
| `profile` | `Profile` | yes |  |  |

### UserSummary

Just enough to pick a user on the stub login screen.

Used by: `GET /api/v1/login/users` (response).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `id` | `str` | yes |  |  |
| `name` | `str` | yes |  |  |

### BriefingSummary

A briefing without its body, for listing past briefings.

Used by: `GET /api/v1/me/briefings` (response).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `id` | `str` | yes |  | Unique per user. The date (YYYY-MM-DD) for now, so one a day. |
| `date` | `date` | yes |  | The as-of date it was written for. |
| `headline` | `str` | yes |  | The first level-1 heading of the Markdown. |

### Briefing

One user's briefing. Stored; the body is Markdown that cites its sources.

Extends **BriefingSummary** and adds the fields below.

Used by: `GET /api/v1/me/briefings/latest` (response), `GET /api/v1/me/briefings/{briefing_id}` (response).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `markdown` | `str` | yes |  | Untrusted: render it without raw HTML. |

### ErrorResponse

The body of every 4xx error FastAPI raises (`HTTPException`).

Used by: `GET /api/v1/me` (401 error), `PUT /api/v1/me/profile` (401 error), `PUT /api/v1/me/profile` (404 error), `GET /api/v1/me/briefings` (401 error), `GET /api/v1/me/briefings/latest` (401 error), `GET /api/v1/me/briefings/latest` (404 error), `GET /api/v1/me/briefings/{briefing_id}` (401 error), `GET /api/v1/me/briefings/{briefing_id}` (404 error).

| Field | Type | Required | Constraints | Description |
| --- | --- | --- | --- | --- |
| `detail` | `str` | yes |  |  |
<!-- END GENERATED -->
