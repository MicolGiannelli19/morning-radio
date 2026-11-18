import { useEffect, useState } from "react"

import {
  api,
  type Briefing,
  type BriefingSummary,
  type User,
  type UserSummary,
} from "./api"
import { BriefingList, Login, Markdown, ProfileCard } from "./components"

export default function App() {
  const [users, setUsers] = useState<UserSummary[]>([])
  const [userId, setUserId] = useState<string | null>(null)
  const [me, setMe] = useState<User | null>(null)
  const [briefings, setBriefings] = useState<BriefingSummary[] | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [briefing, setBriefing] = useState<Briefing | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.listUsers().then(setUsers, () => setError("Could not load users."))
  }, [])

  // On sign-in: load the profile and briefing list, and open the newest one.
  useEffect(() => {
    if (!userId) return
    let stale = false
    Promise.all([api.getMe(userId), api.listBriefings(userId)]).then(
      ([user, list]) => {
        if (stale) return
        setMe(user)
        setBriefings(list)
        setSelectedId(list[0]?.id ?? null)
      },
      () => !stale && setError("Could not load your briefings."),
    )
    return () => {
      stale = true
    }
  }, [userId])

  useEffect(() => {
    if (!userId || !selectedId) return
    let stale = false
    api.getBriefing(userId, selectedId).then(
      (b) => !stale && setBriefing(b),
      () => !stale && setError("Could not load this briefing."),
    )
    return () => {
      stale = true
    }
  }, [userId, selectedId])

  function signOut() {
    setUserId(null)
    setMe(null)
    setBriefings(null)
    setSelectedId(null)
    setBriefing(null)
    setError(null)
  }

  return (
    <div className="app">
      <header>
        <h1 className="brand">Morning brief</h1>
        {me && (
          <div className="whoami">
            <span>{me.name}</span>
            <button type="button" onClick={signOut}>
              Sign out
            </button>
          </div>
        )}
      </header>

      {error && <p role="alert">{error}</p>}

      {!userId ? (
        <Login users={users} onPick={setUserId} />
      ) : (
        <main>
          <aside>
            {me && <ProfileCard profile={me.profile} />}
            {briefings && (
              <BriefingList
                briefings={briefings}
                selectedId={selectedId}
                onSelect={setSelectedId}
              />
            )}
          </aside>
          {briefings?.length === 0 && <p>No briefings yet.</p>}
          {briefing && <Markdown>{briefing.markdown}</Markdown>}
        </main>
      )}
    </div>
  )
}
