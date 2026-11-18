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

async function request<T>(
  path: string,
  userId?: string,
  body?: unknown,
): Promise<T> {
  // Stub login: the backend's current_user dependency reads this header.
  const headers: Record<string, string> = userId ? { "X-User-Id": userId } : {}
  const init: RequestInit = { headers }
  if (body !== undefined) {
    headers["Content-Type"] = "application/json"
    init.method = "PUT"
    init.body = JSON.stringify(body)
  }
  const response = await fetch(`${BASE}${path}`, init)
  if (!response.ok) {
    throw new ApiError(response.status, `Request failed: ${response.status}`)
  }
  return (await response.json()) as T
}

const get = <T>(path: string, userId?: string) => request<T>(path, userId)

export const api = {
  listUsers: () => get<UserSummary[]>("/login/users"),
  getMe: (userId: string) => get<User>("/me", userId),
  listBriefings: (userId: string) =>
    get<BriefingSummary[]>("/me/briefings", userId),
  getBriefing: (userId: string, briefingId: string) =>
    get<Briefing>(`/me/briefings/${encodeURIComponent(briefingId)}`, userId),
  updateInterests: (userId: string, interests: string[]) =>
    request<User>("/me/profile/interests", userId, { interests }),
}
