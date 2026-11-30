import { render, screen } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { BrandBar } from "./BrandBar";

describe("BrandBar", () => {
  it("shows the two logos by name and the product's title", () => {
    render(<BrandBar />);
    const seal = screen.getByRole("img", { name: "연세대학교 미래캠퍼스 누리집" });
    const logo = screen.getByRole("img", { name: "오픈잇 누리집" });
    expect(seal.getAttribute("src")).toMatch(/yonsei-seal.*\.png$/);
    expect(logo.getAttribute("src")).toMatch(/openit-logo.*\.png$/);
    expect(screen.getByText("건강 문진 도우미")).toBeVisible();
  });

  it("gives each logo its own size, so the bar does not jump while they load", () => {
    render(<BrandBar />);
    for (const name of ["연세대학교 미래캠퍼스 누리집", "오픈잇 누리집"]) {
      const image = screen.getByRole("img", { name });
      expect(Number(image.getAttribute("width"))).toBeGreaterThan(0);
      expect(Number(image.getAttribute("height"))).toBeGreaterThan(0);
    }
  });

  // Q99: each logo leads to its own site. A new tab, so a patient does not leave a conversation by
  // accident; said in the link's name (WCAG G201). No referrer: the page's address names the session.
  it("links each logo to its site in a new tab, and says so", () => {
    render(<BrandBar />);
    const sites = [
      ["연세대학교 미래캠퍼스 누리집 (새 창)", "https://mirae.yonsei.ac.kr/"],
      ["오픈잇 누리집 (새 창)", "https://www.openit.co.kr/"],
    ];
    expect(screen.getAllByRole("link")).toHaveLength(2);
    for (const [name, href] of sites) {
      const link = screen.getByRole("link", { name });
      expect(link).toHaveAttribute("href", href);
      expect(link).toHaveAttribute("target", "_blank");
      expect(link.getAttribute("rel")?.split(" ").sort()).toEqual(["noopener", "noreferrer"]);
    }
  });

  it("is no heading: the page names itself", () => {
    render(<BrandBar />);
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });

  it("hides the line between the logos from assistive technology", () => {
    const { container } = render(<BrandBar />);
    // Only the two images and the title text are there to read.
    const readable = [...container.querySelectorAll("*")].filter(
      (element) => element.closest("[aria-hidden=true]") === null && element.children.length === 0,
    );
    expect(readable.map((element) => element.getAttribute("alt") ?? element.textContent)).toEqual([
      "연세대학교 미래캠퍼스 누리집",
      "(새 창)",
      "오픈잇 누리집",
      "(새 창)",
      "건강 문진 도우미",
    ]);
  });

  it("has no axe violations", async () => {
    const { container } = render(<BrandBar />);
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
