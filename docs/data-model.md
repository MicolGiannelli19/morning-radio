# Data model

What each piece of the backend's data is, where it lives, and why it has that shape. The terms follow [CONTEXT.md](../CONTEXT.md). The Index's own records (Sources, chunks, statuses) belong to the RAG pipeline and are covered in [index-pipeline.md](../decisions/index-pipeline.md) and [ADR 0001](adr/0001-postgres-records-qdrant-vectors.md).

The [API models](#api-models) are built. Their diagram and the [Model reference](#model-reference) are generated from the code. The [App DB schema](#app-db-schema-decided-not-built-yet) is decided but not built yet.

## Core decisions

**API models (built)**

- [One model per concept, shared by the API and storage](#one-model-per-concept-shared-by-the-api-and-storage)
- [Input rules live on the request model, not the stored one](#input-rules-live-on-the-request-model-not-the-stored-one)
- [Briefing ids are opaque strings](#briefing-ids-are-opaque-strings)

**App DB (decided, not built)**

- [Postgres 18 with SQLAlchemy and Alembic](#postgres-18-with-sqlalchemy-and-alembic)
- [Postgres stores replace the file stores behind the same interfaces](#postgres-stores-replace-the-file-stores-behind-the-same-interfaces)
- [Interests are shared rows, linked to each profile](#interests-are-shared-rows-linked-to-each-profile)
- [One briefing per user per day](#one-briefing-per-user-per-day)
- [Citations are rows, not just links in the Markdown](#citations-are-rows-not-just-links-in-the-markdown)

**Briefing storage (decided, not built)**

- [Store the rendered Markdown, not the writer's JSON](#store-the-rendered-markdown-not-the-writers-json)
- [Store briefings in Postgres, not in object storage](#store-briefings-in-postgres-not-in-object-storage)
- [Clear out data older than one month](#clear-out-data-older-than-one-month): keep one month, partitioned by day so the nightly cleanup is one drop

## Where data lives

| Data | Model | Stored today | Stored later |
| --- | --- | --- | --- |
| A User and their Profile | `User`, which contains `Profile` | `backend/data/users.json`, one list | App DB (Postgres): an `app_user` row, a `profile` row, and the interests as shared `interest` rows linked through `profile_interest` |
| A Briefing | `Briefing` | `backend/data/briefings/<user_id>/<YYYY-MM-DD>.md`. The id, date and headline come from the file name and its first `# ` heading | App DB: a `briefing` row holding the rendered Markdown, with `briefing_citation` rows. Both tables are partitioned by day ([Briefing storage](#briefing-storage)) |

Everything else is an **API shape**, never stored:

- `ProfileUpdate`: the body of `PUT /me/profile`.
- `UserSummary` and `BriefingSummary`: cut-down views for the login list and the briefing list.
- `ErrorResponse`: the body of every 401 and 404.

The stores ([backend/app/store.py](../backend/app/store.py)) are the only code that knows the file layout. Routes see only the `UserStore` and `BriefingStore` interfaces ([ADR 0005](adr/0005-storage-behind-interfaces.md)).

## API models

The Pydantic models in [backend/app/models.py](../backend/app/models.py), as the API and the stores use them today. Field-by-field details are in the [Model reference](#model-reference).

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

### One model per concept, shared by the API and storage

Routes return the Pydantic models, never storage rows or file contents. When Postgres arrives, its row types stay inside the store module and are converted to these models, so the API contract doesn't change.

### Input rules live on the request model, not the stored one

`ProfileUpdate` trims each field, rejects empty or over-long text, caps interests and drops repeats. `Profile` has none of these rules, so data saved under older rules still loads. A rule change only affects new writes.

### At most 20 interests, to cap the cost of each briefing

Each interest is one retrieval per briefing, so at most 20 interests of at most 80 characters keep one profile from multiplying the cost of every run. The same text is embedded and sent to the LLM, which is why it is trimmed and length-capped.

### A Profile is always nested in its User

A Profile has no identity of its own, so the API always returns it inside the User. In the App DB it is its own table, keyed by the user's id, so that identity (which real auth will own) stays apart from what briefings are built from.

### Briefing ids are opaque strings

For now a briefing's id is its date. That allows one briefing per user per day, which fits the daily demo. In the App DB, ids become UUIDv7s, so treat the id as a string, not a date. The `date` field holds the date.

### Lists leave the briefing body out

`GET /me/briefings` returns `BriefingSummary` (id, date, headline) so the list stays small, however long the briefings are.

The list must not read the bodies either. In the App DB, `headline` is a column written once when the briefing is saved, so listing is an index scan on `(user_id, as_of)` that never touches `markdown`, and `/me/briefings/latest` is the same query with `LIMIT 1`. The file store parses the headline out of every file on each list call, and `/latest` then reads the newest file a second time. That is fine for the demo's handful of files only.

### Briefing Markdown is untrusted

It quotes scraped web pages. Clients render it without raw HTML, and the file store only opens files named after a real date (YYYY-MM-DD).

### Every error has the same shape

FastAPI's `{"detail": "..."}`, declared as `ErrorResponse` on each route that can return 401 or 404, so the OpenAPI schema lists them. Validation errors (422) use FastAPI's standard body.

### Citations and the profile snapshot come with Generate

Today a `Briefing` is only its Markdown, and its sources are links inside it. Generate returns both, but `brief` only saves the Markdown while the App DB is files. Once it saves them, `Briefing` gains a `citations` list (for each citation number: source id, URL, title and published date) and the profile it was built from ([architecture.md](architecture.md), [generate-pipeline.md](../decisions/generate-pipeline.md)). They are filled from the `briefing_citation` rows and `profile_snapshot`. `BriefingSummary` stays without them, so the list stays small.

## App DB schema (decided, not built yet)

Where the model goes when the App DB replaces the files. It follows [architecture.md](architecture.md) and [requirements.md](../decisions/requirements.md), and it is sized for the 1M-user target, not the sample. Nothing here exists in code yet, so it isn't generated.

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
        jsonb profile_snapshot "G7: the profile it was built from"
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

### Postgres 18 with SQLAlchemy and Alembic

- **Postgres 18**, for the built-in `uuidv7()`. One container in Compose for local development.
- **SQLAlchemy 2.0** (typed `Mapped[]` rows), **Alembic** for migrations and the **psycopg 3** driver. SQLModel was ruled out because its point is one class for both the table and the API, and the rows here stay inside the store module ([One model per concept](#one-model-per-concept-shared-by-the-api-and-storage)).
- **One first migration with every table above.** The partitioned tables are written by hand in it, because Alembic can't generate partitioning.

### Postgres stores replace the file stores behind the same interfaces

`PostgresUserStore` and `PostgresBriefingStore` must pass the shared contract tests in `tests/test_store.py` ([ADR 0005](adr/0005-storage-behind-interfaces.md)). A seed command loads the demo users and briefings, and the file stores are deleted.

Routes stay plain `def` with a connection pool. Reads take milliseconds, so async would only change code inside the stores.

### Interests are shared rows, linked to each profile

Each interest is stored once and users link to it, so users with the same interest can later share query embeddings, retrieval and caching (Gen #8, #11), and interests can be counted. Each link keeps the user's own wording and order, which is what the profile page shows. Saving a profile replaces the user's links in one transaction.

For now, two interests are the same only if they match apart from case and leading or trailing spaces. "AI" and "ai" are one interest; "AI" and "artificial intelligence" are two. This errs towards near-copies, never towards merging two meanings. The real rule needs research: [MIC-47](https://linear.app/micla-taskflow/issue/MIC-47/research-when-are-two-interests-the-same) (Gen #6).

### One briefing per user per day

A user never gets more than one briefing a day ([requirements.md](../decisions/requirements.md#assumptions)), so `UNIQUE (user_id, as_of)` holds. It also makes `brief generate --all` safe to re-run: it replaces the day's briefing rather than adding one. Regenerating, if it is built, works the same way, and the replaced briefing's citations are deleted with it.

Several briefings a day is not supported. It would need `UNIQUE (user_id, as_of, version)`, or a unique rule on the current briefing only.

### Citations are rows, not just links in the Markdown

Citations make up the Briefing history, so a new briefing can leave out stories already sent (G13). Each row copies `user_id` and `as_of`, so the history lookup reads one index with no join.

They hold `source_id`, `url`, `title` and `published_at` as plain values, copied from the Source when the briefing is saved. Index records live on their own Postgres server ([ADR 0001](adr/0001-postgres-records-qdrant-vectors.md)), so they can't be joined or given foreign keys. The copies are also everything the API's `citations` list needs ([Citations and the profile snapshot come with Generate](#citations-and-the-profile-snapshot-come-with-generate)), and they keep a past briefing readable after its Sources expire from the Index. Every cited Source has a date, because undated Sources are never indexed ([index-pipeline.md](../decisions/index-pipeline.md)), so `published_at` is never empty.

### Each briefing keeps a copy of the profile it was built from

`profile_snapshot` is copied, not referenced, because a past briefing must still make sense after the profile changes. At about 200 bytes, a profile-versions table would save little and add joins.

### No cache in front of the App DB

The morning peak is about 150 reads a second at 1M users, which one indexed Postgres handles. Briefings never change once written, so HTTP caching (ETag, `Cache-Control`) is the cheaper next step if ever needed.

### Smaller rules

- **`app_user`, not `user`.** `user` is a reserved word in Postgres.
- **Deleting a user deletes everything of theirs.** Profile, interest links, briefings and citations all cascade, so a user can be removed completely.

## Briefing storage

A briefing is stored as its rendered Markdown, in a `text` column on the `briefing` row in Postgres. `briefing` and `briefing_citation` are partitioned by day on `as_of` from the first migration. There is no object storage (S3) for now. The full research, with sources and a local test on Postgres 18, is in [briefing-storage-options.md](../decisions/briefing-storage-options.md).

### Store the rendered Markdown, not the writer's JSON

The writer returns JSON, and code renders it to Markdown (Gen #16).

- The Markdown is what the user saw. A briefing is a dated document, so its history should show it exactly as sent. Rendering stored JSON on every read would silently change old briefings whenever the template changes, and the code would have to render every past JSON format forever.
- The structured parts that matter are already stored on their own: citations as rows, the profile as `profile_snapshot`. The rest of the JSON is the Markdown in another shape.
- Storing both nearly doubles each row (8.8 KB against 4.7 KB in the test). Instead, the briefing points to its `run`, whose settings hold the prompt and renderer versions. If the raw JSON is wanted for evaluation, it belongs in the run log for a sample of users.

### Store briefings in Postgres, not in object storage

- The briefing and its citations save in one transaction. With S3 there are two writes and no shared transaction, so a crash can leave a file with no row or a row with no file.
- It fits. Measured on Postgres 18, the Markdown compresses to 55–60% of its size, and a briefing with its 10 citation rows took about 7 KB on disk. Copying each Source's title (75 bytes on average in the sample) and date into the citation rows adds about 0.8 KB, so about 7.8 KB in all (estimate). At 1M briefings a day that is about **8 GB a day and 235 GB a month**. With one month kept ([Retention](#keep-briefings-and-citations-for-one-month)), the App DB holds about 245 GB of briefings at any time, which one Postgres server holds easily.
- S3 is a poor fit for 5 KB files. One object per briefing costs about $165 a month in requests whatever the retention. The cheaper storage classes bill anything under 128 KB as 128 KB, and lifecycle rules won't move such small objects. S3 only becomes cheaper if briefings are kept longer than about 6.5 months on a Multi-AZ database (estimates from AWS list prices).
- It keeps local development simple: no S3-compatible server in Compose. MinIO archived its open-source repository in April 2026.
- Other systems with small text records read by key do the same. Discord, Slack and Notion keep message and document text in their databases, split by owner and time.
- Storage cost doesn't drive this anyway. Both options cost a few hundred dollars a month at most, next to about $20,000 a day for generation.

### Clear out data older than one month

Briefings and citations older than one month are deleted every night. **This cleanup is the reason `briefing` and `briefing_citation` are partitioned.** Partitioning doesn't make the usual reads faster: "this user's briefing for this date" and "this user's recent citations" are index lookups on `user_id` and `as_of`, which are as fast on one table. Without the nightly cleanup, these would be plain tables.

#### Keep briefings and citations for one month

Briefings and citations follow the same one-month window as sources ([requirements.md](../decisions/requirements.md#assumptions)). The no-repeat history only needs one month of citations (Gen #26), and one rule for both tables means one drop removes a day of each.

A day's partitions are dropped once that day is more than one month before `as_of`. So one month plus the current day is stored at any time, about 245 GB at the target: on 20 November, 20 October to 20 November are kept and 19 October is dropped. A citation always sits in the same day's partition as its briefing, so the foreign key never points at a dropped row.

Keeping briefings longer is a product decision that needs no rework: the nightly job drops days later. Past about 6 months, see [What would change this decision](#what-would-change-this-decision).

#### Partition by day, so the cleanup is one drop

Every night a day of data expires: about 1M briefings and 10M citation rows at the target, roughly 8 GB. Dropping that day's partition takes milliseconds and leaves nothing behind. Deleting the same rows from one large table writes every row to the WAL (and so to replicas and backups) a second time, leaves dead rows and index entries for vacuum to clean, and runs every night. Partitioning a 245 GB table later means rewriting it, so the tables are partitioned from the first migration.

Why daily rather than monthly: a partition can only be dropped once all of it has expired. Monthly partitions would hold between one and two months (up to about 470 GB), and a user's history would show anywhere from one to two months. Daily partitions hold one month plus one day. Hatchet partitions its Postgres task payloads by day for the same reason ([briefing-storage-options.md](../decisions/briefing-storage-options.md#6-what-established-systems-do)).

Smaller side benefits, none of which would justify partitioning on its own:

- Vacuum, freezing and index rebuilds work on small daily tables (about 4 GB of briefings and 4 GB of citations a day at the target) instead of one 245 GB table.
- A failed day can be re-run cleanly: `TRUNCATE` that day's partitions, then generate again.
- If briefings are ever kept long enough to archive ([What would change this decision](#what-would-change-this-decision)), a day's partition is a ready-made unit to detach and move.

#### What partitioning costs

- Postgres requires every primary key and unique rule on a partitioned table to include the partition key. So the primary key is `(as_of, id)` rather than `id`, and citations carry `as_of` so their foreign key can point at it. `UNIQUE (user_id, as_of)` already qualifies.
- A query without a date range checks every partition's index, about 32 of them. The API's briefing id is its date, so fetching one briefing hits one partition. The history list, the latest briefing and the no-repeat lookup must filter `as_of` to the one-month window, so Postgres skips the partitions outside it when planning. Postgres handles a few thousand partitions when queries are filtered like this.
- Partitions must exist before rows arrive, or inserts fail. The migration creates the partitioned tables but no partitions. A nightly job creates the partitions for the next 7 days, so one missed night doesn't stop generation, and drops expired days ([Retention](#keep-briefings-and-citations-for-one-month)). The seed command runs it once before loading the demo briefings. Its tests cover a missed night and a run on the day a partition expires.
- Alembic can't generate partitioning, so these tables are written by hand in the first migration.
- The job takes the same `as_of` as every run, from the shared clock ([index-pipeline.md](../decisions/index-pipeline.md), decision 2), not the wall-clock date. In the demo the clock sits in May 2025, so the demo's days are the current ones and are never dropped.

#### Considered instead: one plain table with nightly deletes

One plain table with a BRIN index on `as_of` and a nightly batched `DELETE`. It is simpler to build: a normal primary key, a generated migration and no partition job. Rows arrive in date order, so a BRIN index stays tiny and finds the expired range quickly. It would work at the target. It was not chosen because its cost comes back every night (about 11M row deletes, then vacuum, competing with morning reads) and grows with the user count, while partitioning costs a little once.

### Compress with lz4

The column uses lz4 (`markdown text COMPRESSION lz4`). It was faster but about 9% bigger than Postgres's default (pglz) on the test text. Either is fine for one read per briefing; re-measure on real output once Generate runs.

### What would change this decision

- Keeping briefings for more than about 6 months at full scale, or several TB in the App DB. Then archive whole old partitions to object storage in large, batched files, not one file per briefing.
- Backups, restores or replica lag dominated by briefing data.
- Briefings containing images, audio or PDFs, serving them from a CDN, or emailing them as hosted pages.
- Needing to re-render past briefings. Then store the writer's JSON as well, accepting about double the size.

The `BriefingStore` interface hides all of this, so moving the bodies later is a new store implementation, not an API change.

## Still open

- **Where the retrieval log lives** (G12, Requirement 13). At about 5 interests × 30 candidates per user it could reach about 150M rows a day, far more than briefings. `run` holds only settings and metrics until this is decided.
- **The interest matching rule** ([MIC-47](https://linear.app/micla-taskflow/issue/MIC-47/research-when-are-two-interests-the-same)), a cadence field on the Profile (MIC-25), and paging for the briefing list.
- **Single-AZ or Multi-AZ, and how many read replicas,** once deployment is in scope.

## How this page stays current

The Pydantic models in [backend/app/models.py](../backend/app/models.py) are the single definition of the data. FastAPI validates requests with them and builds the OpenAPI schema from them, and the stores return them. There is no second copy to keep in step.

The [API models](#api-models) diagram and the [Model reference](#model-reference) are rebuilt from those models and the routes that use them:

```bash
cd backend && uv run python -m scripts.gen_data_model_doc
```

`uv run pytest` fails if a model or route changed and this page wasn't regenerated (`tests/test_data_model_doc.py`), so the page can't silently drift. Another test checks that every model has a docstring, because that docstring is its description here and in `/docs`.

For the live API contract (every route, request and response), run the backend and open http://localhost:8000/docs.

## Model reference

Every Pydantic model the API uses today, field by field. Citations and the profile snapshot appear here once Generate adds them to `Briefing` ([Citations and the profile snapshot come with Generate](#citations-and-the-profile-snapshot-come-with-generate)). Tables the API never returns, such as `interest` and `run`, are only in the [App DB schema](#app-db-schema-decided-not-built-yet).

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
