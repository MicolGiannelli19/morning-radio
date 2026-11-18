import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"

import type { BriefingSummary, Profile, UserSummary } from "./api"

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
