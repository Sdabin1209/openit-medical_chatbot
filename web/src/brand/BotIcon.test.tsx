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

  it("takes its size and the caller's class", () => {
    const { container } = render(<BotIcon size={88} className="hero-icon" />);
    const svg = container.querySelector("svg")!;
    expect(svg).toHaveAttribute("width", "88");
    expect(svg).toHaveAttribute("height", "88");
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

  // A file the browser fetches on its own cannot read the CSS variables: it repeats their values.
  it("draws in the accent colours of the tokens", () => {
    const colours = new Set([...favicon.matchAll(/#[0-9a-f]{3,8}\b/gi)].map((m) => m[0].toLowerCase()));
    expect(colours).toEqual(new Set([token("--color-accent"), token("--color-accent-text")]));
  });
});
