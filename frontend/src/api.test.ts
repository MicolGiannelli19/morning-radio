import { afterEach, describe, expect, it, vi } from "vitest"

import { ApiError, api } from "./api"

function mockFetch(status: number, body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify(body), { status }),
  )
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("api", () => {
  it("lists users without identifying anyone", async () => {
    const fetchMock = mockFetch(200, [{ id: "a", name: "A" }])
    await expect(api.listUsers()).resolves.toEqual([{ id: "a", name: "A" }])
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/login/users", {
      headers: {},
    })
  })

  it("sends the current user on /me routes", async () => {
    const fetchMock = mockFetch(200, [])
    await api.listBriefings("alice")
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/me/briefings", {
      headers: { "X-User-Id": "alice" },
    })
  })

  it("encodes the briefing id into the path", async () => {
    const fetchMock = mockFetch(200, {})
    await api.getBriefing("alice", "a/b")
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/me/briefings/a%2Fb")
  })

  it("throws ApiError with the status on failure", async () => {
    mockFetch(404, { detail: "Briefing not found" })
    const error = await api.getBriefing("alice", "x").catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(404)
  })

  it("saves the profile with a PUT as the current user", async () => {
    const fetchMock = mockFetch(200, {})
    const profile = { position: "Analyst", location: "UK", interests: ["AI"] }
    await api.updateProfile("alice", profile)
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/me/profile", {
      method: "PUT",
      headers: { "X-User-Id": "alice", "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    })
  })
})
