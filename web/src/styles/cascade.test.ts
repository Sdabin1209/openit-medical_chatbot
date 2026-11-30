/** The order the stylesheets reach the page: shared rules first, then each component's own. */
import { describe, expect, it } from "vitest";
import main from "../main.tsx?raw";

/** The paths of `main.tsx`'s own imports, in order. */
const imports = [...main.matchAll(/^import\s+(?:[^"]*\s+from\s+)?"([^"]+)";/gm)].map((m) => m[1]!);

describe("the cascade", () => {
  it("loads the tokens and the shared rules before any screen, so a component's class can change a shared one", () => {
    // Vite emits the CSS in import order. A screen's sheet (pages.css: .button--start, chat.css:
    // .composer-send) sets what .button in base.css also sets, with the same weight: the later
    // sheet wins, so base.css must come first.
    const firstLocal = imports.findIndex((path) => path.startsWith("./") && !path.endsWith(".css"));
    expect(firstLocal).toBeGreaterThan(-1);
    expect(imports.indexOf("./styles/tokens.css")).toBeGreaterThan(-1);
    expect(imports.indexOf("./styles/tokens.css")).toBeLessThan(firstLocal);
    expect(imports.indexOf("./styles/base.css")).toBeGreaterThan(imports.indexOf("./styles/tokens.css"));
    expect(imports.indexOf("./styles/base.css")).toBeLessThan(firstLocal);
  });
});
