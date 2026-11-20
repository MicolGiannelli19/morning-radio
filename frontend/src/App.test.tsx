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
    updateProfile: vi.fn(),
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

  it("clears a failed load's error once another briefing loads", async () => {
    mocked.getBriefing.mockRejectedValueOnce(new Error("offline"))
    await signInAsAlice()
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load this briefing.",
    )
    await userEvent.click(screen.getByRole("button", { name: /Older briefing/ }))
    await screen.findByRole("heading", { name: "Older briefing" })
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  })

  it("never shows the previous briefing under the one being opened", async () => {
    await signInAsAlice()
    await screen.findByRole("heading", { name: "Newest briefing" })
    mocked.getBriefing.mockRejectedValueOnce(new Error("offline"))
    await userEvent.click(screen.getByRole("button", { name: /Older briefing/ }))
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not load this briefing.",
    )
    expect(
      screen.queryByRole("heading", { name: "Newest briefing" }),
    ).not.toBeInTheDocument()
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

  it("edits the profile on a separate page", async () => {
    mocked.updateProfile.mockImplementation(async (_user, profile) => ({
      id: "alice",
      name: "Alice",
      profile,
    }))
    await signInAsAlice()
    await userEvent.click(await screen.findByRole("link", { name: "Profile" }))

    expect(
      await screen.findByRole("heading", { name: "Your profile" }),
    ).toBeInTheDocument()
    expect(screen.queryByRole("article")).not.toBeInTheDocument()

    const location = screen.getByLabelText("Location")
    await userEvent.clear(location)
    await userEvent.type(location, "Canada")
    await userEvent.click(screen.getByRole("button", { name: "Remove Health" }))
    await userEvent.type(screen.getByLabelText("New interest"), "Vaccines{Enter}")
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }))

    expect(mocked.updateProfile).toHaveBeenCalledWith("alice", {
      position: "Analyst",
      location: "Canada",
      interests: ["Vaccines"],
    })
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.")

    await userEvent.click(screen.getByRole("link", { name: "Briefings" }))
    expect(await screen.findByText("Vaccines")).toBeInTheDocument()
    expect(screen.getByText(/Canada/)).toBeInTheDocument()
    expect(screen.queryByText("Health")).not.toBeInTheDocument()
  })

  it("shows the signed-in name next to the title", async () => {
    await signInAsAlice()
    const title = (await screen.findByRole("heading", { name: "Morning brief" }))
      .parentElement as HTMLElement
    expect(title).toHaveTextContent("Alice")
  })
})
