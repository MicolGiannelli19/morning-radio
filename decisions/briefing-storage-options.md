# Briefing storage options

> The labels I*n*, G*n*, Gen #*n* and "decision *n*" refer to the Index and Generate plans, removed when the project restarted as morning-radio. They are in the git tag `morning-brief-v1`.

Where generated briefings are stored, and in what format. **Proposal: rendered Markdown in a Postgres `text` column, in tables partitioned by day on `as_of`. No object storage for now.** The reasoning, the numbers and what would change it are below. Nothing here is built yet; [data-model.md](../docs/data-model.md) has the planned schema this refines.

Every fact about Postgres or S3 links to its official page. Numbers about our own data come from a local test against the `postgres:18` Docker image (PostgreSQL 18.7), described in [The test](#the-test). Anything else that is my own estimate is marked **(estimate)**.

## The question

1. **Where:** a `text` column in the App DB, a file in object storage (S3, or MinIO locally) with a pointer row in Postgres, or a hybrid (recent briefings in Postgres, old ones archived to object storage).
2. **What:** the rendered Markdown, the structured JSON the writer returns (sections, items, citation ids), or both.

## What we know about briefings

| Fact | Value | Source |
|---|---|---|
| Users | 1,000,000 | [morning-brief-requirements.md](morning-brief-requirements.md) |
| Briefings a day | up to 1,000,000, written in a morning batch | the Generate plan G10 |
| Size | about 5 KB of Markdown (600–900 words, 10–12 sources) | Gen #13 |
| Changes after saving | never: immutable | G7, G8 |
| Reads | mostly once, the morning it is written. Sometimes again from the history list | product assumption |
| Citations | about 10 `briefing_citation` rows per briefing | G13 |
| Profile snapshot | JSONB, about 200 bytes | G7. 200 bytes measured |
| Who writes | only the `brief` CLI (later a worker) | [architecture.md](../docs/architecture.md) |
| Who reads | only FastAPI, always scoped to one user | [ADR 0004](../docs/adr/0004-per-user-api-under-me.md) |
| What clients get | Markdown | `Briefing.markdown` in [data-model.md](../docs/data-model.md) |

## The test

Real briefings don't exist yet, so I built 300 stand-ins from `sources_06-05-25.json`. Each has the planned layout: a headline, a short summary, four interest sections with 10 cited items, and a Sources list with real URLs. They average **5.96 KB of Markdown** (5.0–6.8 KB), and their JSON equivalent averages 6.16 KB. The text is scraped English, not LLM prose, so treat the ratios as a guide. Once Generate exists, re-measure on real output with the query at the end of this section.

Results (averages per briefing):

| Stored as | Bytes | Share of raw |
|---|---|---|
| Markdown, raw | 5,953 | 100% |
| Markdown, `text` with pglz (the default) | 3,276 | 55% |
| Markdown, `text` with lz4 | 3,582 | 60% |
| Writer JSON as `json`, lz4 | 3,830 | 62% of the JSON text |
| Writer JSON as `jsonb`, lz4 | 4,067 | 66% |
| Writer JSON as `jsonb`, pglz | 3,789 | 62% |
| Markdown with gzip -6 (what you'd upload to S3) | about 2,450 | 41% |
| Markdown with zstd -3 | about 2,560 | 43% |

The value sizes come from [`pg_column_size`](https://www.postgresql.org/docs/current/functions-admin.html), which "reflects any compression that was done". On-disk sizes include the heap, the TOAST table (explained below) and the indexes, from `pg_total_relation_size`:

| Table (30,000 briefings: 10,000 users × 3 days) | On disk per briefing |
|---|---|
| `briefing` row, lz4, with a primary key and a unique `(user_id, as_of)` index | **4,663 bytes** (heap 400, TOAST 4,096, indexes 116) |
| 10 `briefing_citation` rows, with a primary key and an index on `(user_id, as_of)` | **3,071 bytes** |
| `briefing` row holding Markdown **and** writer JSON, both lz4 | 8,792 bytes |

To re-measure on real briefings:

```sql
SELECT avg(octet_length(markdown))     AS raw_bytes,
       avg(pg_column_size(markdown))   AS stored_bytes,
       pg_total_relation_size('briefing_2026_11') / count(*) AS disk_bytes_per_row
FROM briefing_2026_11;
```

## 1. Where to store it

| | A. Postgres `text` column | B. Object storage plus a pointer row | C. Hybrid: recent in Postgres, old archived to object storage |
|---|---|---|---|
| How it works | The Markdown is a column on the `briefing` row | The CLI uploads `briefings/<user>/<id>.md`, then saves the row with its key | Like A. A nightly job moves partitions older than N days to object storage and leaves a pointer |
| Read path | One indexed row read | Row read, then an S3 GET. Small S3 objects take "roughly 100–200 milliseconds" ([S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)) | Like A for recent briefings, like B for old ones |
| Write path | One transaction for the briefing and its citations | Two systems with no shared transaction (see below) | Like A. The archive job is the hard part |
| Atomicity | Briefing and citations commit together or not at all | S3 has "no way to make atomic updates across keys", or across S3 and a database ([S3 consistency](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)) | Like A, until archiving |
| Cost at the target | Database storage (see section 5) | About $150 a month in PUT requests, plus cheap storage | Lowest at long retention, if archived in batches |
| Backups, WAL, replicas | Every briefing is in each | Kept out of all three | Old briefings kept out |
| Local development | Postgres is already in Compose | Needs an S3-compatible server. The MinIO community repo was archived on 25 Apr 2026 and no longer publishes pre-built binaries ([minio/minio](https://github.com/minio/minio)) | Needs both |
| Swapping (ADR 0005) | `PostgresBriefingStore` | The same interface with a body store behind it | The same |

### Keeping S3 and Postgres consistent (option B)

S3 now has strong read-after-write consistency: "Any read (GET or LIST request) that is initiated following the receipt of a successful PUT response will return the data written by the PUT request" ([S3 consistency](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)). So a read straight after an upload is safe. The open problem is the two writes:

- **Upload first, then insert the row.** A crash in between leaves an orphan object that nothing points to. It costs a little and needs a clean-up job that lists objects without rows.
- **Insert the row first, then upload.** A crash leaves a row pointing at nothing, and the API returns a broken briefing. Never do this.
- **Deleting** for retention: drop the rows, then delete objects with an S3 lifecycle expiry rule keyed on the prefix date. The two clocks have to agree.
- **Request rate is not a problem.** S3 takes "at least 3,500 PUT … requests per second per partitioned … prefix" ([S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)). 1M uploads over two hours is about 140 a second.

## 2. Format: Markdown, JSON, or both

The writer returns JSON that matches a schema, and code renders it to Markdown with a Sources list (Gen #16). The question is which of the two to keep.

| | Markdown only | Writer JSON only, rendered on each read | Both |
|---|---|---|---|
| What the user saw (audit, G7) | Exact. It is the bytes that were served | Only if the renderer never changes. A template change silently alters old briefings | Exact |
| Re-rendering after a template change | Not possible. Old briefings keep the old look | Automatic, which can be good or bad | Possible when wanted |
| API contract (clients get Markdown) | Served as stored | Renders on every read and must render every past schema version forever | Served as stored |
| G8 checks (fresh, cited, length) | The pipeline checks before saving, so this doesn't depend on what is stored. | Same | Same |
| Citations for history and the dashboard (G13) | Already rows in `briefing_citation` | Same | Same |
| Requirement 13 (what retrieval found) | Not covered by either: candidates and scores belong to the run log (G12), not the briefing | Same | Same |
| Size per row on disk (measured) | 4.7 KB | about 5 KB | 8.8 KB, nearly double |

What decides it:

- **Store what the user saw.** The Markdown is the record. A briefing is a dated document, and history should show it as it was.
- **The structured parts that matter are already rows.** Citations (`briefing_citation`) and the profile (`profile_snapshot`) are stored separately. The rest of the JSON (section titles, item text) is the Markdown in another shape.
- **Store versions, not the JSON.** Add `prompt_version` and `renderer_version` columns (or keep them in the run's `settings`). Then a future change can be traced, and a sample can be re-rendered from the run log if ever needed.
- **If the writer's JSON is kept for debugging or evaluation, keep it in the run log, for a sample of users.** Not on every briefing row.

**JSON column types.** Postgres stores `json` as "an exact copy of the input text", and `jsonb` in "a decomposed binary format" that is "significantly faster to process" and can be indexed ([JSON types](https://www.postgresql.org/docs/current/datatype-json.html)). Use `jsonb` for `profile_snapshot`, which may be queried and is tiny. If the writer's raw output is ever kept, `json` is the better fit: it is the exact text the model returned and was about 6% smaller in the test.

## 3. Postgres specifics

### TOAST and compression

- **When it applies.** TOAST (Postgres's way of storing large values) starts "only when a row value … is wider than `TOAST_TUPLE_THRESHOLD` bytes (normally 2 kB)". With the default strategy, "compression will be attempted first, then out-of-line storage if the row is still too big" ([TOAST](https://www.postgresql.org/docs/current/storage-toast.html)).
- **What happens to a 5 KB briefing.** It compresses to about 3 KB, which is still over 2 KB, so it moves to the table's TOAST table in roughly 2 KB chunks. The test showed this: 4,096 of the 4,663 bytes per row sit in TOAST. A read is then one heap lookup plus one TOAST index lookup. That is cheap for one briefing at a time.
- **pglz or lz4.** Both are supported. lz4 needs a server built `--with-lz4`, and "the default is `pglz`" ([`default_toast_compression`](https://www.postgresql.org/docs/current/runtime-config-client.html#GUC-DEFAULT-TOAST-COMPRESSION)). lz4 arrived in PostgreSQL 14 ([14 release notes](https://www.postgresql.org/docs/release/14.0/)). The official Docker image accepted lz4 in the test. pglz gave about 9% smaller values on our text (3,276 against 3,582 bytes). lz4 is built for speed: its own benchmark shows 770 MB/s compression against 36 MB/s for zlib -6 ([lz4 README](https://github.com/lz4/lz4)). pglz is not in that benchmark. With one read per briefing, either is fine. lz4 is suggested for the morning write burst, but this choice matters little.
- **Setting it.** `markdown text COMPRESSION lz4` when the table is created, or `ALTER TABLE … ALTER COLUMN … SET COMPRESSION lz4`, which only affects "values inserted in future". Existing values are not rewritten ([ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html)).
- **pglz skips text that doesn't compress.** It gives up if it saves less than 25%, or finds nothing to compress in the first 1 KB ([pg_lzcompress.c](https://github.com/postgres/postgres/blob/master/src/common/pg_lzcompress.c)). Briefings are well above that threshold.
- **Optional tuning:** `SET STORAGE MAIN` with a higher `toast_tuple_target` keeps the compressed value in the main table (4.2 KB per row in the test, with no TOAST lookup). Measure it before adopting it. It isn't needed.
- **Why the TOAST table needs care at scale.** Hatchet reports an anti-wraparound autovacuum (Postgres's background clean-up) on one TOAST table that ran for nearly 18 hours ([Hatchet, Supertoast tables](https://hatchet.run/blog/supertoast-tables)). Briefings are insert-only, so they leave no dead rows. Daily partitions also keep each TOAST table small and let old ones be frozen once and left alone.

### Partitioning by date

The plan is to partition `briefing` and `briefing_citation` by range on `as_of`, one partition per day. The Index DB drops weekly partitions of sources ([ADR 0001](../docs/adr/0001-postgres-records-qdrant-vectors.md)), but on a different date (`published_at`), so the two never needed to line up.

- **Why daily, not monthly.** A partition can only be dropped once all of it has expired. With one month kept, monthly partitions hold between one and two months (up to about 470 GB at the target), while daily partitions hold one month plus a day (about 245 GB). Each `as_of` is also one generation run, so a failed day can be emptied with `TRUNCATE` and run again. Hatchet partitions by day too (section 6).

- **Keys must include `as_of`.** "The constraint's columns must include all of the partition key columns" ([partitioning limitations](https://www.postgresql.org/docs/current/ddl-partitioning.html#DDL-PARTITIONING-DECLARATIVE-LIMITATIONS)). The test confirmed it: `PRIMARY KEY (id)` was refused with "unique constraint on partitioned table must include all partitioning columns". So:
  - Primary key `(as_of, id)`, with `id uuid DEFAULT uuidv7()`. `uuidv7()` is built in from PostgreSQL 18 and is "temporally sortable" ([18 release notes](https://www.postgresql.org/docs/18/release-18.html), [UUID functions](https://www.postgresql.org/docs/current/functions-uuid.html)). Uniqueness of `id` alone isn't enforced across partitions. A UUIDv7 clash is practically impossible.
  - The planned `UNIQUE (user_id, as_of)` already includes the partition key, so it works unchanged. It also serves the hot query, "this user's briefing for this date", which the test plan showed hitting one partition's index.
  - `briefing_citation` carries `as_of` too, so a foreign key can point at `(as_of, id)` and both tables drop together.
  - A lookup by `id` alone can't skip partitions. Keep API lookups scoped by `user_id` plus a date, or derive the date from the UUIDv7 timestamp (`uuid_extract_timestamp`).
- **Partition count.** The planner handles "up to a few thousand partitions fairly well" when queries prune to a few ([partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)). Daily partitions give about 32 live ones with one month kept, or 365 a year. Queries must filter `as_of` to the window so the planner skips the rest.
- **Retention.** `DROP TABLE` on an old partition "can very quickly delete millions of records", but it locks the parent. `DETACH PARTITION … CONCURRENTLY` takes a weaker lock and keeps the data as a standalone table to archive first ([partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)). It "cannot be run in a transaction block" and is not allowed with a default partition ([ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html)).
- **Automation.** [pg_partman](https://github.com/pgpartman/pg_partman) (PostgreSQL 14 or later) creates future partitions and drops old ones "based on a retention policy", optionally from a background worker. A 20-line nightly job in the CLI does the same and is easier to test. Either works.

### WAL, backups and replicas

Every change is logged to the WAL (write-ahead log) before it reaches the table files, and that log is what point-in-time recovery replays ([WAL](https://www.postgresql.org/docs/current/wal-intro.html)). So each stored briefing is written roughly twice on the primary, is shipped to every replica, and sits in every base backup and WAL archive. At about 7 GB a day (section 5) that is ordinary for Postgres **(estimate)**. It becomes a reason to move bodies out once retention reaches terabytes, which is exactly Hatchet's reason: payloads that "can take up well over 90%" of their storage, are rarely read after a day, and make backups bigger ([Hatchet](https://hatchet.run/blog/supertoast-tables)).

## 4. Object storage specifics

US East (N. Virginia) list prices, from the [AWS Price List API](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-1/index.json) (published 18 Nov 2026; the same figures appear on [S3 pricing](https://aws.amazon.com/s3/pricing/)):

| Item | S3 Standard | S3 Standard-IA | S3 Glacier Instant Retrieval |
|---|---|---|---|
| Storage, per GB-month | $0.023 (first 50 TB) | $0.0125 | $0.004 |
| PUT, COPY, POST, LIST, per 1,000 | $0.005 | $0.01 | $0.02 |
| GET, per 1,000 | $0.0004 | $0.001 | $0.01 |
| Retrieval, per GB | none | $0.01 | $0.03 |
| Minimum billable object size | none | **128 KB** | **128 KB** |
| Minimum storage duration | none | 30 days | 90 days |

Minimums are from [S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html): "If an object is less than 128 KB, Amazon S3 charges you for 128 KB."

What this means for 5 KB briefings:

- **The cheaper classes are a trap for single briefings.** A 5 KB object in Standard-IA is billed as 128 KB, about 25 times its size. That is 25 times the bytes at about half the price, so roughly 13 times the cost of Standard.
- **Lifecycle rules won't move them anyway.** Since September 2024, "the default behavior prevents objects smaller than 128 KB from being transitioned to any storage class", and AWS doesn't recommend it because each transition is a billed request ([lifecycle transitions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html)). Intelligent-Tiering doesn't monitor objects under 128 KB either.
- **Requests, not storage, dominate.** One PUT per briefing is $5 a day. Storing a year of gzipped briefings costs about $18 a month (section 5).
- **The fix is batching.** Pack a day's briefings, compressed, into large objects and store `key:offset:length` as the pointer, then read with a byte-range GET. Hatchet does exactly this, because per-row PUTs "would cost tens of thousands of dollars per month" at their volume of "hundreds of millions of payloads each day" ([Hatchet](https://hatchet.run/blog/supertoast-tables)). Large objects also qualify for the cheaper classes.
- **Write-once protection is available if compliance ever needs it.** S3 Object Lock gives write-once-read-many storage ([S3 features](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html)). Postgres has no direct equivalent.

## 5. Size and cost at the target

Assumptions: 1,000,000 briefings a day, 5 KB of Markdown each, 10 citations each, and 1 KB = 1,000 bytes. Per-briefing sizes are scaled from the test (4,663 bytes per row at 5.96 KB of Markdown) **(estimate)**:

| Per briefing | Bytes |
|---|---|
| Markdown, raw | 5,000 |
| `briefing` row on disk: heap, TOAST, two indexes, lz4 | about 3,900 (4,663 × 5.0 / 5.96) |
| 10 citation rows on disk, with two indexes | about 3,070 (measured, URLs about 110 characters) |
| **Total in Postgres** | **about 7,000** |
| Markdown gzipped, as an S3 object | about 2,100 (41%) |

### Volume by retention

| Keep | Briefing rows | Citation rows | Raw Markdown | Postgres on disk (briefings + citations) |
|---|---|---|---|---|
| 1 day | 1M | 10M | 5 GB | 3.9 + 3.1 = **7 GB** |
| 1 month (30 days) | 30M | 300M | 150 GB | 117 + 92 = **about 210 GB** |
| 3 months (90 days) | 90M | 900M | 450 GB | 351 + 276 = **about 630 GB** |
| 1 year (365 days) | 365M | 3.65B | 1.83 TB | 1.42 + 1.12 = **about 2.5 TB** |

These figures were measured before `briefing_citation` gained `title` and `published_at` columns. Copying them adds about 0.8 KB per briefing (titles are 75 bytes on average in the sample), so the settled schema needs about 7.8 KB per briefing, 8 GB a day and 235 GB a month. [data-model.md](../docs/data-model.md#store-briefings-in-postgres-not-in-object-storage) uses the updated figures.

Two things stand out:

- **Citations are almost half the total.** Moving only the Markdown to S3 leaves about 1.1 TB of citation rows after a year. Gen #26 proposes that the no-repeat history looks back only one month, and every briefing's Markdown already carries its Sources list. So citation rows older than the lookback could be dropped or rolled up for the dashboard. That saves about as much as moving the bodies.
- **Even a year fits one Postgres server.** Notion caps tables at 500 GB and databases at 10 TB ([Notion](https://www.notion.com/blog/sharding-postgres-at-notion)). A month here is about 117 GB of briefings and 92 GB of citations, split into daily partitions of about 4 GB and 3 GB.

### Cost by option (list prices, estimate)

Postgres storage on AWS RDS gp3 costs $0.115 per GB-month (Single-AZ) or $0.23 (Multi-AZ). Backup storage beyond the free allowance is $0.095 ([AWS Price List API, RDS us-east-1](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json)). The table below covers storage and requests only, not instance size, IOPS or engineering time.

| Monthly cost at steady state | Keep 1 month | Keep 1 year |
|---|---|---|
| **A. All in Postgres**, Multi-AZ (Single-AZ in brackets) | 210 GB → **$48** ($24) | 2.5 TB → **$580** ($290) |
| **B. Bodies in S3, one object each**: Postgres part (pointer rows about 0.5 KB, plus citations) | 107 GB → $25 ($12) | 1.3 TB → $300 ($150) |
| B: S3 part, PUTs (30M × $0.005 per 1,000) | $150 | $150 |
| B: S3 part, GETs (an assumed 1.2 reads per briefing, 36M × $0.0004 per 1,000) | $14 | $14 |
| B: S3 part, storage (gzipped, $0.023 per GB) | 63 GB → $1.50 | 767 GB → $18 |
| **B total**, Multi-AZ (Single-AZ in brackets) | **about $190** ($178) | **about $480** ($330) |

**Break-even (estimate).** Each month of retention puts about 117 GB of bodies in Postgres: $26.90 a month on Multi-AZ, $13.50 on Single-AZ. In S3 the same month costs about $1.45, plus a fixed $165 a month in requests. So per-object S3 only pays off when briefings are kept longer than about **6.5 months (Multi-AZ)** or **14 months (Single-AZ)**. Each read replica adds its own copy of Postgres storage, which moves the break-even earlier. Batched archiving (option C) removes most of the request cost, so it pays off from about the first month of archived data, at the price of one more nightly job.

Either way, these sums are small next to generation itself, at about $20,000 a day (the Generate plan). Storage cost shouldn't drive this decision. Simplicity and correctness should.

## 6. What established systems do

I found no primary source from a company describing generated documents of this kind (digests, newsletters, reports) stored per user. The closest primary sources:

| System | What they store, and where | Source |
|---|---|---|
| Discord | Trillions of messages in a database (Cassandra, then ScyllaDB), "partition[ed] … by the channel they're sent in, along with a bucket, which is a static time window". No blob store for message text | [How Discord stores trillions of messages](https://discord.com/blog/how-discord-stores-trillions-of-messages) |
| Slack | Messages in MySQL, now through Vitess, sharded by workspace and moving to channel. No object store for message bodies | [Scaling datastores at Slack with Vitess](https://slack.engineering/scaling-datastores-at-slack-with-vitess/) |
| Notion | Every block of user content is a Postgres row. 480 logical shards on 32 databases, tables capped at 500 GB | [Sharding Postgres at Notion](https://www.notion.com/blog/sharding-postgres-at-notion) |
| Hatchet | JSON task payloads in Postgres partitioned by day. After 24 hours, payloads move to S3 in batched, compressed objects with a byte-range pointer | [Supertoast tables](https://hatchet.run/blog/supertoast-tables) |

The pattern: **small text records that are read by key stay in the database, and are partitioned or sharded by owner and time.** Object storage comes in for large binaries, or, as at Hatchet, for cold data once volume makes database storage the main cost, and then in batches. Reddit's media-metadata move to Postgres is often quoted, but its primary post is on reddit.com, which I couldn't fetch. Only secondary write-ups were available, so it isn't used here.

## Recommendation

1. **Store the rendered Markdown in Postgres**, as `markdown text COMPRESSION lz4` on the `briefing` row. It is what the user saw, it is what the API returns, and briefing plus citations commit in one transaction. No second system in Compose.
2. **Don't store the writer's JSON on the briefing.** Store `prompt_version` and `renderer_version` (or the `run_id` whose settings hold them). Keep `profile_snapshot` as `jsonb`. If the raw JSON is wanted for evaluation, it goes in the run log for a sample of users, as `json`.
3. **Partition `briefing` and `briefing_citation` by day on `as_of` from the first migration.** Use primary key `(as_of, id)` with `id uuid DEFAULT uuidv7()`, `UNIQUE (user_id, as_of)`, and `as_of` on every citation row. Adding partitioning to a large table later means rewriting it, but it costs nothing at the start.
4. **Retention by dropping partitions**, from a nightly job (or pg_partman). Briefings and citations can have different retention: citations only need the history lookback (Gen #26), plus whatever the dashboard needs.
5. **Keep the body behind `BriefingStore`** ([ADR 0005](../docs/adr/0005-storage-behind-interfaces.md)), so that moving bodies to object storage later is one new implementation, not an API change.

**What would change this:**

- **Long retention at full scale.** Keeping briefings longer than about 6 months on Multi-AZ, or more than a few TB in the App DB, points to option C: archive whole old partitions to object storage in batches, Hatchet-style. Single objects per briefing (option B) are never the best choice at this size.
- **Backups, restores or replica lag** dominated by briefing data.
- **Briefings stop being small text:** images, audio or PDFs belong in object storage from the start.
- **Serving briefings from a CDN** or emailing them as hosted pages.
- **A need to re-render history** (for example, a redesigned briefing view applied to the past). Then store the writer's JSON as well, accepting about double the size.
- **A compliance requirement for write-once storage** (S3 Object Lock).

## Open questions

- **How long are briefings kept?** One month, a year, or forever? This is a product question, and it is the main input to the size and cost tables.
- **How long are citation rows kept,** separately from briefings? The no-repeat history needs one month (Gen #26). The dashboard may want aggregates only.
- **More than one briefing a day.** Regenerate or cadence changes would break `UNIQUE (user_id, as_of)`. It would become `(user_id, as_of, version)`, or a partial unique index on the current briefing.
- **Where the run log lives.** Requirement 13 and G12 log retrieval candidates. At about 5 interests × 30 candidates per user, that is roughly 150M rows a day **(estimate)**, 15 times the citation volume. That store, not briefings, is the likelier candidate for sampling, columnar files or object storage. It needs its own decision.
- **Single-AZ or Multi-AZ, and how many read replicas.** This roughly doubles or triples the Postgres side of the cost tables.
- **pglz or lz4.** Re-measure on real `gpt-5.6-luna` output once Generate runs.

## Sources

PostgreSQL (version 18 documentation unless noted):

- [TOAST](https://www.postgresql.org/docs/current/storage-toast.html)
- [Client connection defaults: `default_toast_compression`](https://www.postgresql.org/docs/current/runtime-config-client.html#GUC-DEFAULT-TOAST-COMPRESSION)
- [ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html)
- [Table partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- [JSON types](https://www.postgresql.org/docs/current/datatype-json.html)
- [UUID functions](https://www.postgresql.org/docs/current/functions-uuid.html)
- [Database object size functions](https://www.postgresql.org/docs/current/functions-admin.html)
- [Write-ahead logging](https://www.postgresql.org/docs/current/wal-intro.html)
- [PostgreSQL 14 release notes](https://www.postgresql.org/docs/release/14.0/)
- [PostgreSQL 18 release notes](https://www.postgresql.org/docs/18/release-18.html)
- [pg_lzcompress.c](https://github.com/postgres/postgres/blob/master/src/common/pg_lzcompress.c)
- [pg_partman](https://github.com/pgpartman/pg_partman)

AWS:

- [S3 price list, us-east-1 (Price List API)](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-1/index.json) and [S3 pricing page](https://aws.amazon.com/s3/pricing/)
- [RDS price list, us-east-1 (Price List API)](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json)
- [S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html)
- [S3 consistency model](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)
- [S3 lifecycle transitions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-transition-general-considerations.html)
- [S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html)

Other:

- [lz4 README (benchmark)](https://github.com/lz4/lz4)
- [minio/minio repository (archived)](https://github.com/minio/minio)
- [Discord: How Discord stores trillions of messages](https://discord.com/blog/how-discord-stores-trillions-of-messages)
- [Slack: Scaling datastores at Slack with Vitess](https://slack.engineering/scaling-datastores-at-slack-with-vitess/)
- [Notion: Sharding Postgres at Notion](https://www.notion.com/blog/sharding-postgres-at-notion)
- [Hatchet: Supertoast tables](https://hatchet.run/blog/supertoast-tables)
