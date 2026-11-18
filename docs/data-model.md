# Data model

The backend's data model: what each piece of data is, where it lives, and why it has that shape. The terms follow [CONTEXT.md](../CONTEXT.md). The Index's own records (Sources, chunks, statuses) belong to the pipeline and are covered in [index-pipeline.md](../decisions/index-pipeline.md) and [ADR 0001](adr/0001-postgres-records-qdrant-vectors.md).

The second half of this page, [Models](#models), is generated from the code. The rest is written by hand.

## How it stays current

The Pydantic models in [backend/app/models.py](../backend/app/models.py) are the single definition of the data. FastAPI validates requests with them and builds the OpenAPI schema from them, and the stores return them. There is no second copy to keep in step.

[Models](#models) is rebuilt from those models and the routes that use them:

```bash
cd backend && uv run python -m scripts.gen_data_model_doc
```

`uv run pytest` fails if a model or route changed and this page wasn't regenerated (`tests/test_data_model_doc.py`), so the page can't silently drift. Another test checks that every model has a docstring, because that docstring is its description here and in `/docs`.

For the live API contract (every route, request and response), run the backend and open http://localhost:8000/docs.

## What is stored, and where

| Data | Model | Stored today | Stored later |
| --- | --- | --- | --- |
| A User and their Profile | `User`, which contains `Profile` | `backend/data/users.json`, one list | App DB (Postgres) |
| A Briefing | `Briefing` | `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`. The id, date and headline come from the file name and its first `# ` heading | App DB, with `briefing_citation` rows |

Everything else is an **API shape**, never stored:

- `ProfileUpdate`: the body of `PUT /me/profile`.
- `UserSummary` and `BriefingSummary`: cut-down views for the login list and the briefing list.
- `ErrorResponse`: the body of every 401 and 404.

The stores ([backend/app/store.py](../backend/app/store.py)) are the only code that knows the file layout. Routes see only the `UserStore` and `BriefingStore` interfaces ([ADR 0005](adr/0005-storage-behind-interfaces.md)).

## Decisions

- **One model per concept, shared by the API and storage.** Routes return the Pydantic models, never storage rows or file contents. When Postgres arrives, its row types stay inside the store module and are converted to these models, so the API contract doesn't change.
- **Input rules live on the request model, not the stored one.** `ProfileUpdate` trims each field, rejects empty or over-long text, caps interests and drops repeats. `Profile` has none of these rules, so data saved under older rules still loads. A rule change only affects new writes.
- **The interest cap is a cost control.** Each interest is one retrieval per briefing, so at most 20 interests of at most 80 characters keep one profile from multiplying the cost of every run. The same text is embedded and sent to the LLM, which is why it is trimmed and length-capped.
- **One Profile per User, inside the User.** A Profile has no identity of its own. In Postgres it may still become its own table, but the API keeps returning it nested.
- **A Briefing's id is its date, for now.** That allows one briefing per user per day, which fits the daily demo. Once briefings live in the App DB, ids become opaque, so treat the id as a string, not a date. The `date` field holds the date.
- **List views leave the body out.** `GET /me/briefings` returns `BriefingSummary` (id, date, headline) so the list stays small, however long the briefings are.
- **Briefing Markdown is untrusted.** It quotes scraped web pages. Clients render it without raw HTML, and the file store only opens files named like a date.
- **Every error has the same shape.** FastAPI's `{"detail": "..."}`, declared as `ErrorResponse` on each route that can return 401 or 404, so the OpenAPI schema lists them. Validation errors (422) use FastAPI's standard body.

## Planned App DB schema (not built yet)

This is where the model goes when the App DB replaces the files. It follows [architecture.md](architecture.md) and [requirements.md](../decisions/requirements.md). Nothing here exists in code yet, so it isn't generated.

```mermaid
erDiagram
    USER ||--|| PROFILE : has
    USER ||--o{ BRIEFING : receives
    BRIEFING ||--o{ BRIEFING_CITATION : cites
    RUN ||--o{ BRIEFING : produced

    USER {
        text id PK
        text name
    }
    PROFILE {
        text user_id FK
        text position
        text location
        text_array interests
    }
    BRIEFING {
        uuid id PK
        text user_id FK
        date as_of
        text headline
        text markdown
        jsonb profile_snapshot "G7: the profile it was built from"
        uuid run_id FK
    }
    BRIEFING_CITATION {
        uuid briefing_id FK
        text source_id "plain value: the Index DB is a separate server"
        text url
        text cluster_id "the Story, so it is never repeated"
    }
    RUN {
        uuid id PK
        text kind "index or generate"
        date as_of
        jsonb settings
        jsonb metrics "counts, cost, time, scores"
    }
```

- **Citations are rows, not just links in the Markdown.** They make up the Briefing history, so a new briefing can leave out stories already sent (G13).
- **Citations hold `source_id` and `url` as plain values.** Index records live on their own Postgres server ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)), so they can't be joined or given foreign keys.
- **`profile_snapshot` is copied, not referenced.** A past briefing must still make sense after the profile changes.

Still open: SQLModel or plain SQLAlchemy for the rows, Alembic for migrations, a cadence field on the Profile (MIC-25), and paging for the briefing list.

## Models

<!-- BEGIN GENERATED: uv run python -m scripts.gen_data_model_doc -->

_Generated from `backend/app/models.py` and the FastAPI routes. Do not edit by hand; edit the code and rerun the command above._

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
