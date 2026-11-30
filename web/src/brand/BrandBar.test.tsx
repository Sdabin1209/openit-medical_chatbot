import { render, screen } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { BrandBar } from "./BrandBar";

describe("BrandBar", () => {
  it("shows the two logos by name and the product's title", () => {
    render(<BrandBar />);
    const seal = screen.getByRole("img", { name: "연세대학교" });
    const logo = screen.getByRole("img", { name: "오픈잇" });
    expect(seal.getAttribute("src")).toMatch(/yonsei-seal.*\.png$/);
    expect(logo.getAttribute("src")).toMatch(/openit-logo.*\.png$/);
    expect(screen.getByText("건강 문진 도우미")).toBeVisible();
  });

  it("gives each logo its own size, so the bar does not jump while they load", () => {
    render(<BrandBar />);
    for (const name of ["연세대학교", "오픈잇"]) {
      const image = screen.getByRole("img", { name });
      expect(Number(image.getAttribute("width"))).toBeGreaterThan(0);
      expect(Number(image.getAttribute("height"))).toBeGreaterThan(0);
    }
  });

  it("is no link and no heading: the menu beside it leads home, the page names itself", () => {
    render(<BrandBar />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });

  it("hides the line between the logos from assistive technology", () => {
    const { container } = render(<BrandBar />);
    // Only the two images and the title text are there to read.
    const readable = [...container.querySelectorAll("*")].filter(
      (element) => element.closest("[aria-hidden=true]") === null && element.children.length === 0,
    );
    expect(readable.map((element) => element.getAttribute("alt") ?? element.textContent)).toEqual([
      "연세대학교",
      "오픈잇",
      "건강 문진 도우미",
    ]);
  });

  it("has no axe violations", async () => {
    const { container } = render(<BrandBar />);
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
