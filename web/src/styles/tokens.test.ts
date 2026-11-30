/** The colours live in tokens.css alone, and every pair the screens draw meets WCAG 2.2 AA. */
import { describe, expect, it } from "vitest";
import tokensCss from "./tokens.css?raw";

const sheets = import.meta.glob<string>("../**/*.css", { query: "?raw", import: "default", eager: true });
const others = Object.entries(sheets).filter(([path]) => !/(?:^|\/)tokens\.css$/.test(path));

const withoutComments = (css: string): string => css.replace(/\/\*[\s\S]*?\*\//g, "");

/** The custom properties set in `:root`. */
function readTokens(css: string): Map<string, string> {
  const root = /:root\s*\{([^}]*)\}/.exec(withoutComments(css))?.[1] ?? "";
  return new Map([...root.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1]!, m[2]!.trim()]));
}

const tokens = readTokens(tokensCss);
const colourNames = [...tokens.keys()].filter((name) => name.startsWith("--color-"));

/** WCAG 2.2 relative luminance of a `#rgb` or `#rrggbb` colour. */
function luminance(hex: string): number {
  const digits = hex.length === 4 ? [...hex.slice(1)].map((d) => d + d).join("") : hex.slice(1);
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(digits.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light! + 0.05) / (dark! + 0.05);
}

function hexOf(name: string): string {
  const value = tokens.get(name);
  if (value === undefined || !/^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i.test(value)) {
    throw new Error(`${name} is not a #hex colour in tokens.css: ${value}`);
  }
  return value;
}

const TEXT = 4.5; // WCAG 1.4.3, normal-size text
const NON_TEXT = 3; // WCAG 1.4.11 control boundaries and states, 2.4.13-style focus rings under 1.4.11

/** Every foreground the CSS draws on a background, with what it is. */
const PAIRS: [fg: string, bg: string, minimum: number, use: string][] = [
  ["--color-text", "--color-background", TEXT, "body text"],
  ["--color-text", "--color-surface", TEXT, "text in the header, rows, counselor bubbles, table headings"],
  ["--color-text-muted", "--color-background", TEXT, "status lines, notes, field labels, counts"],
  ["--color-text-muted", "--color-surface", TEXT, "row dates, field labels in headings, disabled button words"],
  ["--color-accent", "--color-background", TEXT, "links, quiet buttons, the form's title"],
  ["--color-accent", "--color-surface", TEXT, "links and quiet buttons in the rows, the form's section names"],
  ["--color-accent-text", "--color-accent", TEXT, "buttons, patient bubbles, the new-reply tag"],
  ["--color-border", "--color-background", NON_TEXT, "edges of text boxes, table lines, tags"],
  ["--color-border", "--color-surface", NON_TEXT, "table lines beside headings, disabled button edges"],
  ["--color-accent", "--color-background", NON_TEXT, "the chosen tab, the current row's outline, the status dot"],
  ["--color-accent", "--color-line", NON_TEXT, "the progress bar's fill on its track"],
  ["--color-focus", "--color-background", NON_TEXT, "the focus ring"],
  ["--color-focus", "--color-surface", NON_TEXT, "the focus ring in the header and the rows"],
  ["--color-warning", "--color-background", NON_TEXT, "an invalid text box's edge, the login warning's edge"],
  ["--color-warning", "--color-surface", NON_TEXT, "the login warning's edge on its gray ground"],
  ["--color-error-text", "--color-error-surface", TEXT, "the words of the error strip"],
  ["--color-accent", "--color-error-surface", TEXT, "the quiet button in the error strip, its words and edge"],
  ["--color-border", "--color-error-surface", NON_TEXT, "the edge of that button while it waits"],
  ["--color-focus", "--color-error-surface", NON_TEXT, "the focus ring in the error strip"],
];

/** Colours that carry no information, so no contrast minimum applies (WCAG 1.4.11 "not required"). */
const DECORATIVE: Record<string, string> = {
  "--color-line": "separators and frames around content; never the edge of a control",
  "--color-backdrop": "the veil behind a modal dialog",
  "--color-error-line": "the frame of the error strip, whose words and colour carry the message",
};

/** The rules that may draw with --color-line: each one a separator or a frame, none a control. */
const LINE_SELECTORS = [
  ".shell-header",
  ".brand-divider",
  ".brand-title",
  ".tab-list",
  ".chat-log",
  ".bubble",
  ".typing",
  ".row",
  ".confirm",
  ".progress-bar",
  ".progress-bar::-webkit-progress-bar",
  ".signed-out-card",
];

describe("colour tokens", () => {
  it.each(PAIRS)("%s on %s reaches %s:1 (%s)", (fg, bg, minimum) => {
    expect(contrast(hexOf(fg), hexOf(bg))).toBeGreaterThanOrEqual(minimum);
  });

  it("checks every colour token, or says why it needs no contrast", () => {
    const checked = new Set([...PAIRS.flatMap(([fg, bg]) => [fg, bg]), ...Object.keys(DECORATIVE)]);
    expect(colourNames.filter((name) => !checked.has(name))).toEqual([]);
    expect([...checked].filter((name) => !tokens.has(name))).toEqual([]);
  });

  it("has no colour that no stylesheet uses, and no stylesheet uses a colour it does not have", () => {
    const used = new Set(others.flatMap(([, css]) => [...css.matchAll(/var\((--color-[\w-]+)/g)].map((m) => m[1]!)));
    expect(colourNames.filter((name) => !used.has(name))).toEqual([]);
    expect([...used].filter((name) => !tokens.has(name))).toEqual([]);
  });

  it("draws with the decorative line only around content, never around a control", () => {
    const drawing = others.flatMap(([, css]) =>
      [...withoutComments(css).matchAll(/([^{}]+)\{([^{}]*)\}/g)]
        .filter((m) => m[2]!.includes("var(--color-line)"))
        .map((m) => m[1]!.trim()),
    );
    expect(drawing.length).toBeGreaterThan(0);
    expect(drawing.filter((selector) => !LINE_SELECTORS.includes(selector))).toEqual([]);
  });
});

/** Named colours a stylesheet might write by hand. `transparent` and `currentColor` are not colours of their own. */
const NAMED =
  /(?<![\w-])(?:black|white|gr[ae]y|silver|red|maroon|green|lime|olive|yellow|orange|blue|navy|teal|aqua|cyan|purple|fuchsia|magenta|pink|brown)(?![\w-])/i;
const COLOUR_PROPERTY = /(?:^|[;{\s])((?:background|border|outline|color|fill|stroke|box-shadow|text-decoration|caret|accent|column-rule)[\w-]*)\s*:\s*([^;}]+)/g;

describe("the focus ring", () => {
  // The mockup's navy (Q98): one ring, the same navy as the buttons, kept apart from them by its
  // offset (base.css). A text box that is too long shows the warning colour, never the ring's.
  it("is the accent's navy, and the warning is a colour of its own", () => {
    expect(hexOf("--color-focus").toLowerCase()).toBe(hexOf("--color-accent").toLowerCase());
    expect(hexOf("--color-warning").toLowerCase()).not.toBe(hexOf("--color-focus").toLowerCase());
  });
});

describe("where colours are set", () => {
  it.each(others.map(([path]) => path))("%s sets no colour of its own", (path) => {
    const css = withoutComments(sheets[path]!);
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(css).not.toMatch(/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i);
    const named = [...css.matchAll(COLOUR_PROPERTY)].filter((m) => NAMED.test(m[2]!)).map((m) => m[0].trim());
    expect(named).toEqual([]);
  });
});

describe("fonts", () => {
  it("uses the designer's Korean system fonts, in order, and downloads none", () => {
    expect(tokens.get("--font-body")).toBe('"Malgun Gothic", "Noto Sans KR", "Noto Sans CJK KR", sans-serif');
    for (const css of Object.values(sheets)) {
      expect(css).not.toMatch(/@font-face|@import/);
    }
  });
});
