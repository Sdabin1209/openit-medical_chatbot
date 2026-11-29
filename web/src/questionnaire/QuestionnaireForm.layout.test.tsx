/** jsdom does no layout, so these pin the markup and the style rules the layout rests on. */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
