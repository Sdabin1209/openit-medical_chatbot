/** jsdom does no layout, so this pins the style rules the screen's layout rests on. */
import { describe, expect, it } from "vitest";
import css from "./chat.css?raw";

const rules = css.replace(/\/\*[\s\S]*?\*\//g, "");
const declarations = (selector: string): string =>
  new RegExp(`(?:^|\\})\\s*${selector.replace(/[.[\]]/g, "\\$&")}\\s*\\{([^}]*)\\}`).exec(rules)?.[1] ?? "";

describe("chat layout", () => {
  // The hidden words for screen readers are positioned absolutely: without a positioned scroll box
  // they lie outside it and make the whole page scroll.
  it.each([".chat-log", ".session-column--form"])("keeps what %s scrolls inside it", (selector) => {
    expect(declarations(selector)).toMatch(/position:\s*relative/);
    expect(declarations(selector)).toMatch(/overflow-y:\s*auto/);
  });

  // The form opens scrolled to the current item; the way back to the conversation must stay in sight.
  it("keeps the tabs in sight while the form scrolls", () => {
    expect(declarations(".tab-list")).toMatch(/position:\s*sticky/);
    expect(declarations(".tab-list")).toMatch(/background:/);
    expect(declarations(".session-panel--form [data-current]")).toMatch(/scroll-margin-block:/);
  });

  // WCAG 2.3.3: the dots blink only for those who have not asked the system for less motion.
  it("stops the waiting dots for reduced motion", () => {
    expect(declarations(".typing-dot")).toMatch(/animation:/);
    const reduced = /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{([\s\S]*?\})\s*\}/.exec(rules)?.[1] ?? "";
    expect(reduced).toMatch(/\.typing-dot\s*\{[^}]*animation:\s*none/);
  });

  // The words under the waiting dots: small and muted, but shown.
  it("shows the waiting words in small muted text", () => {
    expect(declarations(".typing-words")).toMatch(/color:\s*var\(--color-text-muted\)/);
    expect(declarations(".typing-words")).toMatch(/font-size:\s*var\(--font-size-small\)/);
    // The dots' bubble keeps its own width above the wider words.
    expect(declarations(".typing")).toMatch(/align-self:\s*flex-start/);
  });

  // One focus indicator: the ring from base.css. A too-long box shows the warning colour instead.
  it("draws one focus ring on the box, and a too-long box in the warning colour", () => {
    expect(rules).not.toMatch(/\.composer-box:focus/);
    expect(declarations('.composer-box[aria-invalid="true"]')).toMatch(/var\(--color-warning\)/);
    expect(declarations('.composer-box[aria-invalid="true"]')).not.toMatch(/--color-focus/);
  });

  // The send button stands beside the box (mockup), the count under them.
  it("puts the send button beside the box", () => {
    expect(declarations(".composer")).toMatch(/grid-template-columns:\s*minmax\(0,\s*1fr\)\s+auto/);
    expect(declarations(".composer-box")).toMatch(/grid-area:\s*box/);
    expect(declarations(".composer-send")).toMatch(/grid-area:\s*send/);
    expect(declarations(".composer-count")).toMatch(/grid-area:\s*count/);
  });
});
