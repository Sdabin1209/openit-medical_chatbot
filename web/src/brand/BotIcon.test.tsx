import { render, screen } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import indexHtml from "../../index.html?raw";
import tokensCss from "../styles/tokens.css?raw";
import favicon from "../assets/brand/favicon.svg?raw";
import { BotIcon } from "./BotIcon";

const token = (name: string): string =>
  new RegExp(`${name}:\\s*(#[0-9a-f]+);`, "i").exec(tokensCss)?.[1]?.toLowerCase() ?? "missing";

describe("BotIcon", () => {
  it("is decoration: hidden from assistive technology and never a tab stop", async () => {
    const { container } = render(
      <button type="button">
        <BotIcon /> 문진 시작
      </button>,
    );
    const svg = container.querySelector("svg")!;
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("focusable", "false");
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByRole("button")).toHaveAccessibleName("문진 시작");
    expect((await axe.run(container)).violations.map((v) => v.id)).toEqual([]);
  });

  // The size is the caller's class's (--avatar-size, --start-icon-size): no number here repeats it.
  it("takes the caller's class, and no size of its own", () => {
    const { container } = render(<BotIcon className="hero-icon" />);
    const svg = container.querySelector("svg")!;
    expect(svg).not.toHaveAttribute("width");
    expect(svg).not.toHaveAttribute("height");
    expect(svg).toHaveClass("bot-icon", "hero-icon");
  });

  it("writes no colour of its own: the tokens colour it", () => {
    const { container } = render(<BotIcon />);
    expect(container.innerHTML).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|white|black/i);
  });
});

describe("favicon", () => {
  it("is the bot icon, linked from the page", () => {
    expect(indexHtml).toMatch(/<link rel="icon" type="image\/svg\+xml" href="\/src\/assets\/brand\/favicon\.svg" \/>/);
  });

  // A browser draws nothing for an SVG file that is not well-formed XML (for one, "--" inside a comment).
  it("is well-formed XML, so a browser can draw it", () => {
    const doc = new DOMParser().parseFromString(favicon, "image/svg+xml");
    expect(doc.getElementsByTagName("parsererror")).toHaveLength(0);
    expect(doc.documentElement.localName).toBe("svg");
  });

  // A file the browser fetches on its own cannot read the CSS variables: it repeats their values.
  it("draws in the accent colours of the tokens", () => {
    const colours = new Set([...favicon.matchAll(/#[0-9a-f]{3,8}\b/gi)].map((m) => m[0].toLowerCase()));
    expect(colours).toEqual(new Set([token("--color-accent"), token("--color-accent-text")]));
  });
});
