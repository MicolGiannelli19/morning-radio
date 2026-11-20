import { useEffect, useState } from "react"

import {
  api,
  type Briefing,
  type BriefingSummary,
  type Profile,
  type User,
  type UserSummary,
} from "./api"
import {
  BriefingList,
  Login,
  Markdown,
  ProfileCard,
  ProfilePage,
} from "./components"

type Page = "briefings" | "profile"

// The page lives in the URL hash, so the back button and reloads keep it.
function pageFromHash(): Page {
  return window.location.hash === "#/profile" ? "profile" : "briefings"
}

export default function App() {
  const [users, setUsers] = useState<UserSummary[]>([])
  const [userId, setUserId] = useState<string | null>(null)
  const [me, setMe] = useState<User | null>(null)
  const [briefings, setBriefings] = useState<BriefingSummary[] | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [briefing, setBriefing] = useState<Briefing | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [page, setPage] = useState<Page>(pageFromHash)

  useEffect(() => {
    const onHashChange = () => setPage(pageFromHash())
    window.addEventListener("hashchange", onHashChange)
    return () => window.removeEventListener("hashchange", onHashChange)
  }, [])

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
    setError(null) // a new load, so the last one's error no longer applies
    api.getBriefing(userId, selectedId).then(
      (b) => !stale && setBriefing(b),
      () => !stale && setError("Could not load this briefing."),
    )
    return () => {
      stale = true
    }
  }, [userId, selectedId])

  async function saveProfile(profile: Profile) {
    if (!userId) return
    setMe(await api.updateProfile(userId, profile))
  }

  function signOut() {
    window.location.hash = ""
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
        <div className="title">
          <h1 className="brand">Morning brief</h1>
          {me && <span className="user-name">{me.name}</span>}
        </div>
        {me && (
          <div className="whoami">
            <nav aria-label="Pages" className="pages">
              <a
                href="#/"
                aria-current={page === "briefings" ? "page" : undefined}
              >
                Briefings
              </a>
              <a
                href="#/profile"
                aria-current={page === "profile" ? "page" : undefined}
              >
                Profile
              </a>
            </nav>
            <button type="button" onClick={signOut}>
              Sign out
            </button>
          </div>
        )}
      </header>

      {error && <p role="alert">{error}</p>}

      {!userId ? (
        <Login users={users} onPick={setUserId} />
      ) : page === "profile" ? (
        me && (
          <ProfilePage
            profile={me.profile}
            onSave={saveProfile}
          />
        )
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
          {/* Only the selected briefing: never the last one while the next
              loads, or under the error if it fails. */}
          {briefing?.id === selectedId && (
            <Markdown>{briefing.markdown}</Markdown>
          )}
        </main>
      )}
    </div>
  )
}
