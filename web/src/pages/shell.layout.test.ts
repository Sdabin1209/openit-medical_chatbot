/**
 * jsdom does no layout, so this pins the rules that keep the brand bar, the menu, the progress strip
 * and the start screen inside a 320 px wide window (WCAG 1.4.10). The browser tests measure it.
 */
import { describe, expect, it } from "vitest";
import brandCss from "../brand/brand.css?raw";
import stripCss from "../session/sessionStrip.css?raw";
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

  // At 320 px the three links and the logout share one row under the brand: the header takes two
  // rows, not three. The logout reads like the links there (no frame), still the target size.
  it("keeps the menu and the logout on one row on a phone", () => {
    const phone = block(strip(baseCss), PHONE);
    expect(declarations(phone, ".shell-nav")).toMatch(/gap:\s*var\(--space-2\)/);
    const logout = declarations(phone, ".shell-nav .button");
    expect(logout).toMatch(/margin-left:\s*0/);
    expect(logout).toMatch(/padding:\s*0 var\(--space-2\)/);
    expect(logout).toMatch(/border:\s*0/);
    expect(logout).toMatch(/min-height:\s*var\(--target-size\)/);
    // Very large text may still need a second row.
    expect(declarations(baseCss, ".shell-nav")).toMatch(/flex-wrap:\s*wrap/);
  });

  it("makes the logos smaller on a phone", () => {
    const phone = block(strip(brandCss), PHONE);
    expect(declarations(phone, ".brand-seal")).toMatch(/var\(--brand-seal-size-narrow\)/);
    expect(declarations(phone, ".brand-logo")).toMatch(/var\(--brand-logo-height-narrow\)/);
  });

  // The logos are links (Q99). The narrow OpenIt logo is 21 px tall: its link keeps WCAG 2.5.8's
  // 24 px minimum without the 44 px of the menu, so the brand row does not grow on a phone.
  it("gives each logo link at least the minimum target height", () => {
    expect(declarations(brandCss, ".brand-link")).toMatch(/min-height:\s*var\(--target-size-minimum\)/);
  });

  it("wraps the strip and, on a phone, gives the bar the rest of its own row", () => {
    expect(declarations(stripCss, ".session-strip")).toMatch(/flex-wrap:\s*wrap/);
    const phone = block(strip(stripCss), PHONE);
    expect(declarations(phone, ".progress")).toMatch(/flex:\s*1 1 100%/);
    expect(declarations(phone, ".progress-bar")).toMatch(/flex:\s*1/);
    expect(declarations(phone, ".progress-bar")).toMatch(/min-width:\s*0/);
  });

  // Windows high contrast replaces the page's colours: the bar draws its fill in the user's own
  // colours there, or the fill (a background) would vanish into the track.
  it("keeps the bar's fill visible in forced colours", () => {
    const forced = block(strip(stripCss), "@media (forced-colors: active)");
    expect(declarations(forced, ".progress-bar")).toMatch(/forced-color-adjust:\s*none/);
    expect(declarations(forced, ".progress-bar")).toMatch(/border:[^;]*CanvasText/);
    expect(declarations(forced, ".progress-bar::-webkit-progress-value")).toMatch(/background:\s*CanvasText/);
    expect(declarations(forced, ".progress-bar::-moz-progress-bar")).toMatch(/background:\s*CanvasText/);
  });

  it("sizes the status dot and rounds the start button with tokens named for them", () => {
    expect(declarations(stripCss, ".strip-dot")).toMatch(/width:\s*var\(--status-dot-size\)/);
    expect(declarations(stripCss, ".strip-dot")).toMatch(/height:\s*var\(--status-dot-size\)/);
    expect(declarations(pagesCss, ".button--start")).toMatch(/border-radius:\s*var\(--radius-button-large\)/);
  });

  it("lets the start button take the width of a phone, not more", () => {
    const phone = block(strip(pagesCss), PHONE);
    expect(declarations(phone, ".button--start")).toMatch(/width:\s*100%/);
    expect(declarations(pagesCss, ".button--start")).toMatch(/max-width:\s*100%/);
  });
});

describe("focus and warning", () => {
  it("rings the focus in the focus colour, kept 2px off the control so it stands apart from a navy button", () => {
    const ring = declarations(baseCss, ":focus-visible");
    expect(ring).toMatch(/outline:\s*3px solid var\(--color-focus\)/);
    expect(ring).toMatch(/outline-offset:\s*2px/);
  });

  it("edges the login warning in the warning colour, not the focus colour", () => {
    expect(declarations(baseCss, ".session-warning")).toMatch(/border-bottom:\s*3px solid var\(--color-warning\)/);
  });
});
