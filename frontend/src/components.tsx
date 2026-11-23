import { type FormEvent, useState } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"

import type { BriefingSummary, Profile, UserSummary } from "./api"

// Copies of the caps in backend/app/models.py; backend/tests/test_openapi.py
// fails if they drift apart.
export const MAX_INTERESTS = 20
export const MAX_PROFILE_TEXT = 80

export function Login({
  users,
  onPick,
}: {
  users: UserSummary[]
  onPick: (userId: string) => void
}) {
  return (
    <section className="login">
      <h2>Sign in</h2>
      <p className="muted">Stub login: pick who you are.</p>
      {users.map((user) => (
        <button type="button" key={user.id} onClick={() => onPick(user.id)}>
          {user.name}
        </button>
      ))}
    </section>
  )
}

export function ProfileCard({ profile }: { profile: Profile }) {
  return (
    <section className="profile" aria-label="Profile">
      <p>
        <strong>{profile.position}</strong> · {profile.location}
      </p>
      <ul className="tags">
        {profile.interests.map((interest) => (
          <li key={interest}>{interest}</li>
        ))}
      </ul>
      <a href="#/profile">Edit profile</a>
    </section>
  )
}

export function ProfilePage({
  profile,
  onSave,
}: {
  profile: Profile
  onSave: (profile: Profile) => Promise<void>
}) {
  const [position, setPosition] = useState(profile.position)
  const [location, setLocation] = useState(profile.location)
  const [interests, setInterests] = useState(profile.interests)
  const [draft, setDraft] = useState("")
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">(
    "idle",
  )

  const changed =
    position !== profile.position ||
    location !== profile.location ||
    interests.length !== profile.interests.length ||
    interests.some((interest, i) => interest !== profile.interests[i])
  const valid = position.trim() !== "" && location.trim() !== ""
  const full = interests.length >= MAX_INTERESTS

  function edit<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value)
      setStatus("idle")
    }
  }

  function add(event: FormEvent) {
    event.preventDefault()
    const interest = draft.trim()
    if (!interest || full) return
    const exists = interests.some(
      (i) => i.toLowerCase() === interest.toLowerCase(),
    )
    if (!exists) edit(setInterests)([...interests, interest])
    setDraft("")
  }

  function discard() {
    setPosition(profile.position)
    setLocation(profile.location)
    setInterests(profile.interests)
    setStatus("idle")
  }

  async function save() {
    setStatus("saving")
    try {
      await onSave({
        position: position.trim(),
        location: location.trim(),
        interests,
      })
      setStatus("saved")
    } catch {
      setStatus("error")
    }
  }

  return (
    <section className="profile-page" aria-labelledby="profile-heading">
      <a href="#/" className="back">
        ← Back to briefings
      </a>
      <h2 id="profile-heading">Your profile</h2>
      <p className="muted">
        Your briefings are built from this profile. Changes apply from your
        next briefing.
      </p>

      <div className="profile-fields">
        <label>
          Role
          <input
            value={position}
            maxLength={MAX_PROFILE_TEXT}
            required
            onChange={(e) => edit(setPosition)(e.target.value)}
          />
        </label>
        <label>
          Location
          <input
            value={location}
            maxLength={MAX_PROFILE_TEXT}
            required
            placeholder="e.g. USA or London"
            onChange={(e) => edit(setLocation)(e.target.value)}
          />
        </label>
      </div>

      <h3>Interests</h3>
      {interests.length === 0 ? (
        <p className="muted">No interests yet. Add one below.</p>
      ) : (
        <ul className="tags editable" aria-label="Interests">
          {interests.map((interest) => (
            <li key={interest}>
              {interest}
              <button
                type="button"
                aria-label={`Remove ${interest}`}
                onClick={() =>
                  edit(setInterests)(interests.filter((i) => i !== interest))
                }
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}

      <form className="add-interest" onSubmit={add}>
        <label htmlFor="new-interest" className="visually-hidden">
          New interest
        </label>
        <input
          id="new-interest"
          value={draft}
          maxLength={MAX_PROFILE_TEXT}
          disabled={full}
          placeholder={
            full ? `Up to ${MAX_INTERESTS} interests` : "e.g. Drug pricing"
          }
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit" disabled={full || !draft.trim()}>
          Add
        </button>
      </form>

      <div className="profile-actions">
        <button
          type="button"
          className="primary"
          disabled={!changed || !valid || status === "saving"}
          onClick={save}
        >
          {status === "saving" ? "Saving…" : "Save changes"}
        </button>
        <button
          type="button"
          disabled={!changed || status === "saving"}
          onClick={discard}
        >
          Discard
        </button>
        <span role="status">
          {!valid && "Role and location can't be empty."}
          {status === "saved" && "Saved."}
          {status === "error" && "Could not save. Try again."}
        </span>
      </div>
    </section>
  )
}

export function BriefingList({
  briefings,
  selectedId,
  onSelect,
}: {
  briefings: BriefingSummary[]
  selectedId: string | null
  onSelect: (briefingId: string) => void
}) {
  return (
    <nav aria-label="Briefings">
      <ol className="briefing-list">
        {briefings.map((b) => (
          <li key={b.id}>
            <button
              type="button"
              aria-current={b.id === selectedId ? "page" : undefined}
              onClick={() => onSelect(b.id)}
            >
              <span>{b.headline}</span>
              <time dateTime={b.date}>{b.date}</time>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}

export function Markdown({ children }: { children: string }) {
  // Raw HTML in the Markdown is not rendered (react-markdown's default), so a
  // scraped source can't inject markup through a briefing.
  return (
    <article className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ node: _node, ...props }) => (
            <a {...props} target="_blank" rel="noopener noreferrer" />
          ),
        }}
      >
        {children}
      </ReactMarkdown>
    </article>
  )
}
