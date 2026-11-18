import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { Markdown } from "./components"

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
