import { type FormEvent, useState } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"

import type { BriefingSummary, Profile, UserSummary } from "./api"

// Must match MAX_INTERESTS and the Interest length cap in backend/app/models.py.
export const MAX_INTERESTS = 20
export const MAX_INTEREST_LENGTH = 80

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
      <a href="#/profile">Edit interests</a>
    </section>
  )
}

export function ProfilePage({
  profile,
  onSave,
}: {
  profile: Profile
  onSave: (interests: string[]) => Promise<void>
}) {
  const [interests, setInterests] = useState(profile.interests)
  const [draft, setDraft] = useState("")
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "error">(
    "idle",
  )

  const changed =
    interests.length !== profile.interests.length ||
    interests.some((interest, i) => interest !== profile.interests[i])
  const full = interests.length >= MAX_INTERESTS

  function add(event: FormEvent) {
    event.preventDefault()
    const interest = draft.trim()
    if (!interest || full) return
    const exists = interests.some(
      (i) => i.toLowerCase() === interest.toLowerCase(),
    )
    if (!exists) setInterests([...interests, interest])
    setDraft("")
    setStatus("idle")
  }

  function remove(interest: string) {
    setInterests(interests.filter((i) => i !== interest))
    setStatus("idle")
  }

  async function save() {
    setStatus("saving")
    try {
      await onSave(interests)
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
        {profile.position} · {profile.location}
      </p>

      <h3>Interests</h3>
      <p className="muted">
        Your briefings are built around these topics. Changes apply from your
        next briefing.
      </p>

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
                onClick={() => remove(interest)}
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
          maxLength={MAX_INTEREST_LENGTH}
          disabled={full}
          placeholder={full ? `Up to ${MAX_INTERESTS} interests` : "e.g. Drug pricing"}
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
          disabled={!changed || status === "saving"}
          onClick={save}
        >
          {status === "saving" ? "Saving…" : "Save changes"}
        </button>
        <button
          type="button"
          disabled={!changed || status === "saving"}
          onClick={() => setInterests(profile.interests)}
        >
          Discard
        </button>
        <span role="status">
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
