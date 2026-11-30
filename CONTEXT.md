# morning-brief

Personalised briefings, delivered on each user's cadence, for people with a professional role and a set of interests, built from a collection of public web sources.

## People

**User**:
Someone who logs in to read their own briefings and manage their own profile.
_Avoid_: person, reader, member, account

**Profile**:
What a user's briefings are personalised from: their position, interests and location. Each user has exactly one, and only they can edit it.
_Avoid_: preferences, settings, persona

**Interest**:
A short topic a user types into their profile, such as "telemedicine" or "startup funding".
_Avoid_: tag, topic, keyword

**Cadence**:
How often a user receives a briefing, such as daily, on weekdays or weekly, in their own timezone. It decides how far back each briefing looks.
_Avoid_: frequency, schedule, interval

## Briefings

**Briefing**:
A Markdown document written for one user, summarising the sources most relevant to them and citing each one. It keeps a copy of the profile it was built from, so past briefings still make sense after the profile changes. It contains only what is new since the user's previous briefing.
_Avoid_: brief, report, digest, summary

**Briefing history**:
The sources and stories a user has already been sent, taken from the citations of their past briefings. A new briefing never repeats them.
_Avoid_: seen list, read history, impressions

## Sources

**Source**:
One public web page that briefings can draw on, known by its web address. A newer copy of the same page replaces the older one.
_Avoid_: document, article, page, reference

**Chunk**:
A passage of a source's cleaned text that is searched on its own. Every chunk belongs to exactly one source.
_Avoid_: passage, segment, split

**Story**:
The piece of news a source reports. Sources from different sites that report the same news belong to the same story.
_Avoid_: cluster, event, duplicate group

**Primary source**:
The earliest source in a story, and the one a briefing cites for it.
_Avoid_: canonical source, main source

**Published date**:
The date a source was first published, taken from the page itself and never guessed. A month without a day isn't one.
_Avoid_: date, timestamp, created date

**First seen**:
The earliest as-of date of the runs that loaded a source. It is not a published date, and only decides when an undated source expires.
_Avoid_: created date, scraped date

**Undated source**:
A source whose published date can't be found. It is never used in a briefing.
_Avoid_: unknown-date source, missing date

**Region**:
A country, or a group of countries such as the EU, that a source is about. A source can have several. A user's location is matched to the same regions.
_Avoid_: location (for sources), geography, market

## Indexing

**Index**:
Every source and chunk that briefings can currently draw on. It only holds the last month.
_Avoid_: database, corpus, store, library

**As-of date**:
The date a run treats as today. Every freshness rule is measured from it.
_Avoid_: now, today, run date, current date

**Window**:
The period a briefing may draw sources from, ending on the as-of date and never more than one month long.
_Avoid_: range, lookback, period

**Check**:
A condition a source must meet before it can appear in a briefing, such as "the link is safe" or "an article was found in the page".
_Avoid_: filter, validator, guard, rule

**Check result**:
What one check said about one source: its verdict, and the reason unless it passed. The verdict is pass, reject, flag, fail, or skip when the check could not run.
_Avoid_: outcome, score

**Status**:
Where a source ended up after indexing: indexed, skipped, rejected, flagged, failed or dead. Every source ends a run with exactly one.
_Avoid_: state, outcome, result

**Rejected source**:
A source with a permanent problem, such as an unsafe link or no article in the page. It is never retried and never shown.
_Avoid_: dropped, discarded, invalid

**Flagged source**:
A source that is indexed but held back from briefings until someone reviews it, such as one with suspected prompt injection.
_Avoid_: quarantined, suspicious, held

**Failed source**:
A source that couldn't be processed because of a temporary problem, such as a timeout. It is kept, and later runs make another attempt, waiting longer each time. An older version of it may still be indexed. A problem every source would hit, such as a refused API key, fails no source: it stops the run.
_Avoid_: errored, pending

**Dead source**:
A source whose every attempt failed. It is left alone until someone re-queues it, and expires like any other source.
_Avoid_: abandoned, dead letter

**Run**:
One execution of indexing or briefing generation, with its settings, counts, cost and time.
_Avoid_: job, batch, execution
