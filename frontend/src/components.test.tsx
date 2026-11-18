import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"

import { MAX_INTERESTS, Markdown, ProfilePage } from "./components"

const profile = { position: "Analyst", interests: ["Health"], location: "USA" }

describe("Markdown", () => {
  it("renders headings, footnote citations and links", () => {
    render(
      <Markdown>
        {"# Today\n\nNews.[^1]\n\n[^1]: [Source](https://example.com/a)"}
      </Markdown>,
    )
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Today",
    )
    const link = screen.getByRole("link", { name: "Source" })
    expect(link).toHaveAttribute("href", "https://example.com/a")
    expect(link).toHaveAttribute("target", "_blank")
    expect(link).toHaveAttribute("rel", "noopener noreferrer")
  })

  it("does not render raw HTML", () => {
    const { container } = render(
      <Markdown>{'Hi <img src="x" onerror="alert(1)"> <b>bold</b>'}</Markdown>,
    )
    expect(container.querySelector("img")).toBeNull()
    expect(container.querySelector("b")).toBeNull()
  })
})

describe("ProfilePage", () => {
  it("ignores blank and repeated interests", async () => {
    render(<ProfilePage profile={profile} onSave={vi.fn()} />)
    const input = screen.getByLabelText("New interest")
    await userEvent.type(input, "   {Enter}")
    await userEvent.type(input, "health{Enter}")
    expect(screen.getAllByRole("listitem")).toHaveLength(1)
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled()
  })

  it("discards unsaved changes", async () => {
    render(<ProfilePage profile={profile} onSave={vi.fn()} />)
    await userEvent.type(screen.getByLabelText("Role"), " lead")
    await userEvent.click(screen.getByRole("button", { name: "Remove Health" }))
    expect(screen.getByText("No interests yet. Add one below.")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Discard" }))
    expect(screen.getByText("Health")).toBeInTheDocument()
    expect(screen.getByLabelText("Role")).toHaveValue("Analyst")
  })

  it("will not save an empty location", async () => {
    render(<ProfilePage profile={profile} onSave={vi.fn()} />)
    await userEvent.clear(screen.getByLabelText("Location"))
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled()
    expect(screen.getByRole("status")).toHaveTextContent(
      "Role and location can't be empty.",
    )
  })

  it("trims the role and location it saves", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined)
    render(<ProfilePage profile={profile} onSave={onSave} />)
    const location = screen.getByLabelText("Location")
    await userEvent.clear(location)
    await userEvent.type(location, "  UK ")
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }))
    expect(onSave).toHaveBeenCalledWith({ ...profile, location: "UK" })
  })

  it("says so when saving fails", async () => {
    const onSave = vi.fn().mockRejectedValue(new Error("offline"))
    render(<ProfilePage profile={profile} onSave={onSave} />)
    await userEvent.type(screen.getByLabelText("New interest"), "AI{Enter}")
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }))
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Could not save. Try again.",
    )
  })

  it("stops adding at the interest limit", () => {
    const interests = Array.from({ length: MAX_INTERESTS }, (_, i) => `t${i}`)
    render(<ProfilePage profile={{ ...profile, interests }} onSave={vi.fn()} />)
    expect(screen.getByLabelText("New interest")).toBeDisabled()
  })
})
