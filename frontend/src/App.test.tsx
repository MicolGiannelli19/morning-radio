import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import App from "./App"
import { api } from "./api"

vi.mock("./api", () => ({
  api: {
    listUsers: vi.fn(),
    getMe: vi.fn(),
    listBriefings: vi.fn(),
    getBriefing: vi.fn(),
    updateInterests: vi.fn(),
  },
}))

const mocked = vi.mocked(api)

const markdownById: Record<string, string> = {
  "2025-05-06": "# Newest briefing\n\nFresh news.",
  "2025-05-05": "# Older briefing\n\nOld news.",
}

beforeEach(() => {
  vi.resetAllMocks()
  window.location.hash = ""
  mocked.listUsers.mockResolvedValue([{ id: "alice", name: "Alice" }])
  mocked.getMe.mockResolvedValue({
    id: "alice",
    name: "Alice",
    profile: { position: "Analyst", interests: ["Health"], location: "USA" },
  })
  mocked.listBriefings.mockResolvedValue([
    { id: "2025-05-06", date: "2025-05-06", headline: "Newest briefing" },
    { id: "2025-05-05", date: "2025-05-05", headline: "Older briefing" },
  ])
  mocked.getBriefing.mockImplementation(async (_user, id) => ({
    id,
    date: id,
    headline: "",
    markdown: markdownById[id],
  }))
})

async function signInAsAlice() {
  render(<App />)
  await userEvent.click(await screen.findByRole("button", { name: "Alice" }))
}

describe("App", () => {
  it("opens the newest briefing after sign-in", async () => {
    await signInAsAlice()
    expect(
      await screen.findByRole("heading", { name: "Newest briefing" }),
    ).toBeInTheDocument()
    expect(mocked.getBriefing).toHaveBeenCalledWith("alice", "2025-05-06")
    expect(screen.getByText("Analyst")).toBeInTheDocument()
    expect(screen.getByText("Health")).toBeInTheDocument()
  })

  it("opens a past briefing from the list", async () => {
    await signInAsAlice()
    await screen.findByRole("heading", { name: "Newest briefing" })
    await userEvent.click(screen.getByRole("button", { name: /Older briefing/ }))
    expect(
      await screen.findByRole("heading", { name: "Older briefing" }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole("button", { name: /Older briefing/ }),
    ).toHaveAttribute("aria-current", "page")
  })

  it("says so when there are no briefings yet", async () => {
    mocked.listBriefings.mockResolvedValue([])
    await signInAsAlice()
    expect(await screen.findByText("No briefings yet.")).toBeInTheDocument()
    expect(mocked.getBriefing).not.toHaveBeenCalled()
  })

  it("signs out back to the login screen", async () => {
    await signInAsAlice()
    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }))
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument()
  })

  it("shows an error when the backend is down", async () => {
    mocked.listUsers.mockRejectedValue(new Error("offline"))
    render(<App />)
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load users.",
    )
  })

  it("edits interests on a separate profile page", async () => {
    mocked.updateInterests.mockImplementation(async (_user, interests) => ({
      id: "alice",
      name: "Alice",
      profile: { position: "Analyst", interests, location: "USA" },
    }))
    await signInAsAlice()
    await userEvent.click(await screen.findByRole("link", { name: "Profile" }))

    expect(
      await screen.findByRole("heading", { name: "Your profile" }),
    ).toBeInTheDocument()
    expect(screen.queryByRole("article")).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole("button", { name: "Remove Health" }))
    await userEvent.type(screen.getByLabelText("New interest"), "Vaccines{Enter}")
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }))

    expect(mocked.updateInterests).toHaveBeenCalledWith("alice", ["Vaccines"])
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.")

    await userEvent.click(screen.getByRole("link", { name: "Briefings" }))
    expect(await screen.findByText("Vaccines")).toBeInTheDocument()
    expect(screen.queryByText("Health")).not.toBeInTheDocument()
  })
})
