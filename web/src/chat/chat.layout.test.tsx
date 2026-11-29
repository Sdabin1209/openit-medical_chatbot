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
});
