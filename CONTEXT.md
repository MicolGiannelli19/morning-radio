# morning-radio

A personalised morning show for each listener, built from facts on their interests, in the format and freshness they choose. The code grew out of morning-brief, a news-briefing pipeline, so some terms below still describe briefings: they are kept because the code uses them, and the [morning-radio](#morning-radio) section says how the new terms relate to them.

## People

**User**:
Someone who logs in to read their own shows and manage their own profile. In the show's own language they are a listener.
_Avoid_: person, reader, member, account

**Profile**:
What a user's shows are personalised from: their position, interests and location, plus their format and freshness. Each user has exactly one, and only they can edit it.
_Avoid_: preferences, settings, persona

**Interest**:
A short topic a user types into their profile, such as "telemedicine" or "startup funding".
_Avoid_: tag, topic, keyword

**Cadence**:
How often shows are made, such as daily or weekly. For now it is one setting for every user, read from the environment (weekly by default). It decides how far back a recent show looks.
_Avoid_: frequency, schedule, interval

## Briefings

**Briefing**:
The written-briefing format of a show: a Markdown document written for one user, summarising the sources most relevant to them and citing each one. It keeps a copy of the profile it was built from, so past briefings still make sense after the profile changes. It contains only what is new since the user's previous briefing.
_Avoid_: brief, report, digest, summary

**Briefing history**:
The sources and stories a user has already been sent, taken from the citations of their past briefings. A new briefing never repeats them.
_Avoid_: seen list, read history, impressions

## Sources

**Source**:
One thing shows can draw facts from, such as a web page or a Wikipedia article, known by a stable id from its source connector (for web pages, the web address). A newer copy of the same source replaces the older one.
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
A source whose published date can't be found. It is never used in a recent show. Timeless shows may use it.
_Avoid_: unknown-date source, missing date

**Region**:
A country, or a group of countries such as the EU, that a source is about. A source can have several. A user's location is matched to the same regions.
_Avoid_: location (for sources), geography, market

## Indexing

**Index**:
Every source and chunk that shows can currently draw on. Sources for recent shows are kept for the last month only.
_Avoid_: database, corpus, store, library

**As-of date**:
The date a run treats as today. Every freshness rule is measured from it.
_Avoid_: now, today, run date, current date

**Window**:
The period a recent show may draw sources from, ending on the as-of date, as long as the cadence and never more than one month long. Timeless shows have no window.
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

## morning-radio

**Listener**:
The user a show is for. Use it in show-facing code and text. Code that is not renamed yet still says user.
_Avoid_: subscriber, audience

**Show**:
What one user gets one morning, in their format, with the sources behind each segment. A briefing is one format of a show.
_Avoid_: episode, broadcast

**Format**:
How a show is written: `radio_script` (spoken, the default) or `written_briefing` (Markdown with citations).
_Avoid_: style, output type

**Freshness**:
Which sources a show may use: `recent` (published inside the window) or `timeless` (any age, undated allowed).
_Avoid_: mode, recency

**Source connector**:
The component that fetches sources of one kind and turns them into source documents. The only code that knows a kind of source's API, markup or licence. Today the loaders are the connectors, and Wikipedia is the first new one.
_Avoid_: scraper, crawler

**Source document**:
What a connector hands to Index: stable id, connector name, title, URL, text, licence and attribution, retrieved time, and published date when there is one.
_Avoid_: raw source, payload

**Fact**:
One self-contained statement taken from a source, short enough to say in a sentence or two, with the source it came from. The unit a show is built from and the unit the no-repeat rule tracks.
_Avoid_: snippet, tidbit, claim

**Segment**:
One part of a show that tells a short story, like a podcast does, built from a few related facts, with the host's lines around it. Not a story in the news sense above.
_Avoid_: section, item

**Script**:
The text of a radio-script show, written to be read aloud: intro, segments, transitions and sign-off.
_Avoid_: transcript, copy
