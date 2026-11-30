/**
 * jsdom does no layout, so this pins the rules that keep the brand bar, the menu, the progress strip
 * and the start screen inside a 320 px wide window (WCAG 1.4.10). The browser tests measure it.
 */
import { describe, expect, it } from "vitest";
import brandCss from "../brand/brand.css?raw";
import stripCss from "../chat/sessionStrip.css?raw";
import baseCss from "../styles/base.css?raw";
import pagesCss from "./pages.css?raw";

const strip = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "");

/** The text inside the block that starts with `opening`, braces balanced. */
function block(css: string, opening: string): string {
  const start = css.indexOf(opening);
  if (start < 0) return "";
  let depth = 0;
  for (let at = css.indexOf("{", start); at < css.length; at += 1) {
    if (css[at] === "{") depth += 1;
    if (css[at] === "}" && --depth === 0) return css.slice(css.indexOf("{", start) + 1, at);
  }
  return "";
}

/** The declarations of the top-level rule for `selector` (outside any media query when `css` is a whole sheet). */
function declarations(css: string, selector: string): string {
  const escaped = selector.replace(/[.[\]()*+?^$|\\]/g, "\\$&");
  return new RegExp(`(?:^|\\})\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(strip(css))?.[1] ?? "";
}

const PHONE = "@media (width < 560px)";

describe("the frame at 320 px", () => {
  it("lets the bar's parts and the menu's items wrap instead of running off the side", () => {
    expect(declarations(baseCss, ".shell-bar")).toMatch(/flex-wrap:\s*wrap/);
    expect(declarations(baseCss, ".shell-nav")).toMatch(/flex-wrap:\s*wrap/);
    expect(declarations(brandCss, ".brand-bar")).toMatch(/min-width:\s*0/);
  });

  it("gives the menu its own full row on a phone, its items still the target size", () => {
    expect(declarations(block(strip(baseCss), PHONE), ".shell-nav")).toMatch(/flex-basis:\s*100%/);
    expect(declarations(baseCss, ".shell-nav a")).toMatch(/min-height:\s*var\(--target-size\)/);
  });

  it("makes the logos smaller on a phone", () => {
    const phone = block(strip(brandCss), PHONE);
    expect(declarations(phone, ".brand-seal")).toMatch(/var\(--brand-seal-size-narrow\)/);
    expect(declarations(phone, ".brand-logo")).toMatch(/var\(--brand-logo-height-narrow\)/);
  });

  it("wraps the strip and, on a phone, gives the bar the rest of its own row", () => {
    expect(declarations(stripCss, ".session-strip")).toMatch(/flex-wrap:\s*wrap/);
    const phone = block(strip(stripCss), PHONE);
    expect(declarations(phone, ".progress")).toMatch(/flex:\s*1 1 100%/);
    expect(declarations(phone, ".progress-bar")).toMatch(/flex:\s*1/);
    expect(declarations(phone, ".progress-bar")).toMatch(/min-width:\s*0/);
  });

  it("lets the start button take the width of a phone, not more", () => {
    const phone = block(strip(pagesCss), PHONE);
    expect(declarations(phone, ".button--start")).toMatch(/width:\s*100%/);
    expect(declarations(pagesCss, ".button--start")).toMatch(/max-width:\s*100%/);
  });
});
