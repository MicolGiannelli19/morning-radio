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
| A User and their Profile | `User`, which contains `Profile` | `backend/data/users.json`, one list | App DB (Postgres): an `app_user` row, a `profile` row, and the interests as shared `interest` rows linked through `profile_interest` |
| A Briefing | `Briefing` | `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`. The id, date and headline come from the file name and its first `# ` heading | App DB: a `briefing` row holding the rendered Markdown, with `briefing_citation` rows. Both tables are partitioned by month ([Briefing storage](#briefing-storage)) |

Everything else is an **API shape**, never stored:

- `ProfileUpdate`: the body of `PUT /me/profile`.
- `UserSummary` and `BriefingSummary`: cut-down views for the login list and the briefing list.
- `ErrorResponse`: the body of every 401 and 404.

The stores ([backend/app/store.py](../backend/app/store.py)) are the only code that knows the file layout. Routes see only the `UserStore` and `BriefingStore` interfaces ([ADR 0005](adr/0005-storage-behind-interfaces.md)).

## Decisions

- **One model per concept, shared by the API and storage.** Routes return the Pydantic models, never storage rows or file contents. When Postgres arrives, its row types stay inside the store module and are converted to these models, so the API contract doesn't change.
- **Input rules live on the request model, not the stored one.** `ProfileUpdate` trims each field, rejects empty or over-long text, caps interests and drops repeats. `Profile` has none of these rules, so data saved under older rules still loads. A rule change only affects new writes.
- **The interest cap is a cost control.** Each interest is one retrieval per briefing, so at most 20 interests of at most 80 characters keep one profile from multiplying the cost of every run. The same text is embedded and sent to the LLM, which is why it is trimmed and length-capped.
- **One Profile per User, nested in the User.** A Profile has no identity of its own, so the API always returns it inside the User. In the App DB it is its own table, keyed by the user's id, so that identity (which real auth will own) stays apart from what briefings are built from.
- **A Briefing's id is its date, for now.** That allows one briefing per user per day, which fits the daily demo. In the App DB, ids become opaque UUIDv7s, so treat the id as a string, not a date. The `date` field holds the date.
- **List views leave the body out.** `GET /me/briefings` returns `BriefingSummary` (id, date, headline) so the list stays small, however long the briefings are.
- **Briefing Markdown is untrusted.** It quotes scraped web pages. Clients render it without raw HTML, and the file store only opens files named like a date.
- **Every error has the same shape.** FastAPI's `{"detail": "..."}`, declared as `ErrorResponse` on each route that can return 401 or 404, so the OpenAPI schema lists them. Validation errors (422) use FastAPI's standard body.

## App DB schema (decided, not built yet)

This is where the model goes when the App DB replaces the files. It follows [architecture.md](architecture.md) and [requirements.md](../decisions/requirements.md), and it is sized for the 1M-user target, not the sample. Nothing here exists in code yet, so it isn't generated.

How it will be built:

- **Postgres 18**, for the built-in `uuidv7()`. One container in Compose for local development.
- **SQLAlchemy 2.0** (typed `Mapped[]` rows), **Alembic** for migrations and the **psycopg 3** driver. SQLModel was ruled out because its point is one class for both the table and the API, and the rows here stay inside the store module (see [Decisions](#decisions)).
- **One first migration with every table below.** The partitioned tables are written by hand in it, because Alembic can't generate partitioning.
- **Postgres stores replace the file stores.** `PostgresUserStore` and `PostgresBriefingStore` must pass the shared contract tests in `tests/test_store.py` ([ADR 0005](adr/0005-storage-behind-interfaces.md)). A seed command loads the demo users and briefings, and the file stores are deleted.
- **Routes stay plain `def`** with a connection pool. Reads take milliseconds, so async would only change code inside the stores.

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
        date as_of PK "partition key, one partition a month"
        uuid id PK "uuidv7()"
        uuid user_id FK "UNIQUE (user_id, as_of)"
        uuid run_id FK "its settings hold the prompt and renderer versions"
        text headline
        text markdown "rendered Markdown, COMPRESSION lz4"
        jsonb profile_snapshot "G7: the profile it was built from"
        timestamptz created_at
    }
    BRIEFING_CITATION {
        date as_of PK, FK "partition key, same months as briefing"
        uuid briefing_id PK, FK
        smallint position PK
        uuid user_id "copied, for the history lookup"
        text source_id "plain value: the Index DB is a separate server"
        text url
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

- **`app_user`, not `user`.** `user` is a reserved word in Postgres.
- **Deleting a user deletes everything of theirs.** Profile, interest links, briefings and citations all cascade, so a user can be removed completely.
- **Interests are shared rows.** Each interest is stored once and users link to it, so users with the same interest can later share query embeddings, retrieval and caching (Gen #8, #11), and interests can be counted. Each link keeps the user's own wording and order, which is what the profile page shows. Saving a profile replaces the user's links in one transaction.
- **For now, two interests are the same only if they match apart from case and spacing.** "AI" and "ai" are one interest; "AI" and "artificial intelligence" are two. This errs towards near-copies, never towards merging two meanings. The real rule needs research: [MIC-47](https://linear.app/micla-taskflow/issue/MIC-47/research-when-are-two-interests-the-same) (Gen #6).
- **One briefing per user per day.** `UNIQUE (user_id, as_of)` makes `brief generate --all` safe to re-run: it replaces the day's briefing rather than adding one. It changes once regenerate exists (see below).
- **Citations are rows, not just links in the Markdown.** They make up the Briefing history, so a new briefing can leave out stories already sent (G13). Each row copies `user_id` and `as_of`, so the history lookup reads one index with no join.
- **Citations hold `source_id` and `url` as plain values.** Index records live on their own Postgres server ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)), so they can't be joined or given foreign keys.
- **`profile_snapshot` is copied, not referenced.** A past briefing must still make sense after the profile changes. At about 200 bytes, a profile-versions table would save little and add joins.
- **No cache in front of the App DB.** The morning peak is about 150 reads a second at 1M users, which one indexed Postgres handles. Briefings never change once written, so HTTP caching (ETag, `Cache-Control`) is the cheaper next step if ever needed.

### Briefing storage

**Decision: a briefing is stored as its rendered Markdown, in a `text` column on the `briefing` row in Postgres. `briefing` and `briefing_citation` are partitioned by month on `as_of` from the first migration. No object storage (S3) for now.** The full research, with sources and a local test on Postgres 18, is in [briefing-storage-options.md](../decisions/briefing-storage-options.md).

**Why Markdown, and not the JSON the writer returns.** The writer returns JSON, and code renders it to Markdown (Gen #16).

- The Markdown is what the user saw. A briefing is a dated document, so its history should show it exactly as sent. Rendering stored JSON on every read would silently change old briefings whenever the template changes, and the code would have to render every past JSON format forever.
- The structured parts that matter are already stored on their own: citations as rows, the profile as `profile_snapshot`. The rest of the JSON is the Markdown in another shape.
- Storing both nearly doubles each row (8.8 KB against 4.7 KB in the test). Instead, the briefing points to its `run`, whose settings hold the prompt and renderer versions. If the raw JSON is wanted for evaluation, it belongs in the run log for a sample of users.

**Why Postgres, and not S3.**

- The briefing and its citations save in one transaction. With S3 there are two writes and no shared transaction, so a crash can leave a file with no row or a row with no file.
- It fits. Measured on Postgres 18, the Markdown compresses to 55–60% of its size, and a briefing with its 10 citation rows takes about 7 KB on disk. At 1M briefings a day that is about **7 GB a day, 210 GB a month and 2.5 TB a year**, which one Postgres server holds.
- S3 is a poor fit for 5 KB files. One object per briefing costs about $165 a month in requests whatever the retention. The cheaper storage classes bill anything under 128 KB as 128 KB, and lifecycle rules won't move such small objects. S3 only becomes cheaper if briefings are kept longer than about 6.5 months on a Multi-AZ database (estimates from AWS list prices).
- It keeps local development simple: no S3-compatible server in Compose. MinIO archived its open-source repository in April 2026.
- Other systems with small text records read by key do the same. Discord, Slack and Notion keep message and document text in their databases, split by owner and time.
- Storage cost doesn't drive this anyway. Both options cost a few hundred dollars a month at most, next to about $20,000 a day for generation.

**Why partition by month from the start.**

- Retention becomes dropping a month's partition, which is instant, instead of deleting millions of rows.
- Each partition stays small (about 117 GB of briefings and 92 GB of citations a month at the target), so vacuum and indexes stay manageable.
- Partitioning a large table later means rewriting it. At the start it costs nothing.
- Postgres requires every primary key and unique rule on a partitioned table to include the partition key. So the primary key is `(as_of, id)` rather than `id`, and citations carry `as_of` so their foreign key can point at it. `UNIQUE (user_id, as_of)` already qualifies.
- A lookup by `id` alone checks every month's index. That is fine here: API lookups always include the user, and there are 12 partitions a year.
- The migration creates partitions for the demo month (May 2025) and the current months. A nightly job that creates future months and drops expired ones comes with retention.

**Compression.** The column uses lz4 (`markdown text COMPRESSION lz4`). It was faster but about 9% bigger than Postgres's default (pglz) on the test text. Either is fine for one read per briefing; re-measure on real output once Generate runs.

**What would change this decision:**

- Keeping briefings for more than about 6 months at full scale, or several TB in the App DB. Then archive whole old partitions to object storage in large, batched files, not one file per briefing.
- Backups, restores or replica lag dominated by briefing data.
- Briefings containing images, audio or PDFs, serving them from a CDN, or emailing them as hosted pages.
- Needing to re-render past briefings. Then store the writer's JSON as well, accepting about double the size.

The `BriefingStore` interface hides all of this, so moving the bodies later is a new store implementation, not an API change.

### Still open

- **How long briefings are kept, and separately citations.** This is a product question, and the main input to size and cost. The no-repeat history only needs one month of citations (Gen #26). Partitioning means it can be decided later without rework.
- **More than one briefing a day.** Regenerate or a cadence change would break `UNIQUE (user_id, as_of)`. It would become `(user_id, as_of, version)`, or a unique rule on the current briefing only.
- **Where the retrieval log lives** (G12, Requirement 13). At about 5 interests × 30 candidates per user it could reach about 150M rows a day, far more than briefings. `run` holds only settings and metrics until this is decided.
- **The interest matching rule** ([MIC-47](https://linear.app/micla-taskflow/issue/MIC-47/research-when-are-two-interests-the-same)), a cadence field on the Profile (MIC-25), and paging for the briefing list.
- **Single-AZ or Multi-AZ, and how many read replicas,** once deployment is in scope.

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
