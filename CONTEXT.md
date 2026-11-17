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
