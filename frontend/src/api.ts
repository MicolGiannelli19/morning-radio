// Thin client for the FastAPI backend. Types mirror backend/app/models.py.

export type UserSummary = { id: string; name: string }
export type Profile = { position: string; interests: string[]; location: string }
export type User = UserSummary & { profile: Profile }
export type BriefingSummary = { id: string; date: string; headline: string }
export type Briefing = BriefingSummary & { markdown: string }

const BASE = "/api/v1"

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function get<T>(path: string, userId?: string): Promise<T> {
  // Stub login: the backend's current_user dependency reads this header.
  const headers: Record<string, string> = userId ? { "X-User-Id": userId } : {}
  const response = await fetch(`${BASE}${path}`, { headers })
  if (!response.ok) {
    throw new ApiError(response.status, `Request failed: ${response.status}`)
  }
  return (await response.json()) as T
}

export const api = {
  listUsers: () => get<UserSummary[]>("/login/users"),
  getMe: (userId: string) => get<User>("/me", userId),
  listBriefings: (userId: string) =>
    get<BriefingSummary[]>("/me/briefings", userId),
  getBriefing: (userId: string, briefingId: string) =>
    get<Briefing>(`/me/briefings/${encodeURIComponent(briefingId)}`, userId),
}
