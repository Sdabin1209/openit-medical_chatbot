/** jsdom does no layout, so these pin the markup and the style rules the layout rests on. */
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { QuestionnairePage } from "../api/types";
import base from "../styles/base.css?raw";
import madeUp from "./fixtures/made-up.json";
import { QuestionnaireForm } from "./QuestionnaireForm";
import css from "./questionnaire.css?raw";

const page = madeUp as unknown as QuestionnairePage;
const show = () => render(<QuestionnaireForm page={page} highlight={new Set()} showCurrent={false} />);

/** The declarations of the first rule written for exactly `selector`. */
function declarations(sheet: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rules = sheet.replace(/\/\*[\s\S]*?\*\//g, "");
  const match = new RegExp(`(?:^|\\}|\\{)\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(rules);
  return match?.[1] ?? "";
}

/** Everything inside the narrow-form container query. */
const narrow = (): string => css.slice(css.indexOf("@container"));

describe("form layout", () => {
  it("keeps a blank reason on the line of its own field", () => {
    show();
    const reason = screen.getByText("Unsure noted");
    expect(reason.closest(".field")).not.toBeNull();
    expect(declarations(css, ".reason")).toMatch(/display:\s*inline-block/);
  });

  it("breaks Korean lines between words, and still breaks a word too long for its box", () => {
    expect(declarations(base, "body")).toMatch(/word-break:\s*keep-all/);
    expect(declarations(base, "body")).toMatch(/overflow-wrap:\s*break-word/);
  });

  it("marks the question and answer tables apart from the column tables", () => {
    show();
    const rows = screen.getByRole("rowheader", { name: "Count it" }).closest("table")!;
    expect(rows).toHaveClass("grid--rows");
    const columns = screen.getByRole("rowheader", { name: "Apple" }).closest("table")!;
    expect(columns).not.toHaveClass("grid--rows");
  });

  it("names the table roles of the rows that stack, so a block display keeps them", () => {
    show();
    const header = screen.getByRole("rowheader", { name: "Count it" });
    expect(header).toHaveAttribute("role", "rowheader");
    expect(header.closest("tr")).toHaveAttribute("role", "row");
    expect(header.nextElementSibling).toHaveAttribute("role", "cell");
    expect(header.closest("table")).toHaveAttribute("role", "table");
  });

  it("stacks the question above its answer when the paper is narrow, and only there", () => {
    expect(declarations(css, ".paper")).toMatch(/container-type:\s*inline-size/);
    expect(narrow()).toMatch(/\.grid--rows th,\s*\.grid--rows td\s*\{[^}]*display:\s*block/);
    expect(narrow()).not.toMatch(/\.grid (th|td|tr)\b[^{]*\{[^}]*display:\s*block/);
  });

  it("lets a column table scroll inside its own box", () => {
    expect(declarations(css, ".block-parts")).toMatch(/overflow-x:\s*auto/);
    expect(declarations(css, ".block-parts")).toMatch(/min-width:\s*0/);
  });
});

describe("the paper in the designer's colours (Q98)", () => {
  it("writes the title and the section headings in the accent, as the mockup's form does", () => {
    expect(declarations(css, ".paper-title")).toMatch(/color:\s*var\(--color-accent\)/);
    expect(declarations(css, ".paper-section h3")).toMatch(/(?:^|;|\s)color:\s*var\(--color-accent\)/);
    expect(declarations(css, ".paper-section h3")).toMatch(/border-top:\s*2px solid var\(--color-accent\)/);
  });

  it("keeps the paper's edge and its table lines at 3:1, not the mockup's light line", () => {
    expect(declarations(css, ".paper")).toMatch(/border:\s*1px solid var\(--color-border\)/);
    expect(declarations(css, ".grid th,\n.grid td")).toMatch(/border:\s*1px solid var\(--color-border\)/);
    expect(css).not.toMatch(/var\(--color-line\)/);
  });
});

/** jsdom measures nothing: give each table box the widths the test wants it to report. */
function measured(content: number, box: number): void {
  for (const [name, width] of [["scrollWidth", content], ["clientWidth", box]] as const) {
    Object.defineProperty(HTMLElement.prototype, name, { configurable: true, get: () => width });
  }
}

describe("a table too wide for its box", () => {
  afterEach(() => {
    Reflect.deleteProperty(HTMLElement.prototype, "scrollWidth");
    Reflect.deleteProperty(HTMLElement.prototype, "clientWidth");
  });

  it("can be reached and scrolled with the keyboard, and says what it is", () => {
    measured(500, 300);
    const { container } = show();
    const boxes = [...container.querySelectorAll(".block-parts")];
    expect(boxes.length).toBeGreaterThan(0);
    for (const box of boxes) {
      expect(box).toHaveAttribute("tabindex", "0");
      expect(box).toHaveAttribute("role", "group");
      expect(box).toHaveAccessibleName(/좌우로 넘겨 보는 표$/);
    }
  });

  it("adds no tab stop where the table fits", () => {
    measured(300, 300);
    const { container } = show();
    for (const box of container.querySelectorAll(".block-parts")) {
      expect(box).not.toHaveAttribute("tabindex");
      expect(box).not.toHaveAttribute("role");
    }
  });
});
