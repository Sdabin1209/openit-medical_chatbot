import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { QuestionnairePage } from "../api/types";
import madeUp from "./fixtures/made-up.json";
import { QuestionnaireForm } from "./QuestionnaireForm";

const page = madeUp as unknown as QuestionnairePage;

function show(overrides: Partial<{ page: QuestionnairePage; highlight: Set<string>; showCurrent: boolean }> = {}) {
  return render(
    <QuestionnaireForm
      page={overrides.page ?? page}
      highlight={overrides.highlight ?? new Set()}
      showCurrent={overrides.showCurrent ?? false}
    />,
  );
}

const originalScroll = Element.prototype.scrollIntoView;
beforeEach(() => {
  Element.prototype.scrollIntoView = originalScroll;
});
afterEach(() => {
  vi.unstubAllGlobals();
  Element.prototype.scrollIntoView = originalScroll;
});

describe("QuestionnaireForm", () => {
  it("draws the title, the section titles and the notes", () => {
    show();
    expect(screen.getByRole("heading", { name: "Made-up form" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Sample part" })).toBeVisible();
    expect(screen.getByText("Mark each row.")).toBeVisible();
  });

  it("builds a table with column and row headers for units that share their fields", () => {
    show();
    const table = screen.getAllByRole("table")[0]!;
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Seen", "Taken"]);
    expect(within(table).getAllByRole("rowheader").map((h) => h.textContent)).toEqual([
      "Apple",
      "Banana",
      "Cherry",
    ]);
  });

  it("lists every option and marks the selected one with a check and bold", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Apple" }).closest("tr")!;
    const seen = within(row).getAllByRole("cell")[0]!;
    expect(seen).toHaveTextContent("☑Yes");
    expect(seen).toHaveTextContent("☐No");
    expect(within(seen).getByText("Yes").closest("[data-selected]")).toHaveAttribute("data-selected", "true");
    expect(within(seen).getByText("No").closest("[data-selected]")).toHaveAttribute("data-selected", "false");
    expect(within(seen).getAllByText("선택됨")).toHaveLength(1);
    // The glyphs are for the eye: a screen reader hears the words, not "ballot box".
    for (const glyph of document.querySelectorAll(".check")) expect(glyph).toHaveAttribute("aria-hidden", "true");
  });

  it("fills the blanks of a split field in order", () => {
    show();
    const cell = screen.getByRole("rowheader", { name: "Length" }).closest("tr")!;
    expect(cell).toHaveTextContent("1시간 30분");
    expect(within(cell).getByText("1")).toHaveClass("blank");
    expect(within(cell).getByText("30")).toHaveClass("blank");
  });

  it("puts the value after the label when the label has no blank", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Spell" }).closest("tr")!;
    expect(row).toHaveTextContent("Days of spell");
    expect(within(row).getByText("4")).toHaveClass("blank");
  });

  it("shows the applicability text and no value for a not-applicable item", () => {
    show();
    const row = screen.getByRole("rowheader", { name: /Skipped row/ }).closest("tr")!;
    expect(row).toHaveTextContent("Not for you");
    expect(row).toHaveClass("dimmed");
    expect(row.textContent).not.toContain("☑");
  });

  it("shows the blank reason text in the field", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Unsure row" }).closest("tr")!;
    expect(row).toHaveTextContent("Unsure noted");
  });

  it("shows display where there are no options or no blanks to fill", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Old data" }).closest("tr")!;
    expect(row).toHaveTextContent("12 units");
    expect(row).toHaveTextContent("flag set");
  });

  it("shows option text literally, never as markup", () => {
    const { container } = show();
    expect(screen.getAllByText("<b>x</b>").length).toBeGreaterThan(0);
    expect(container.querySelector("b")).toBeNull();
  });

  it("has no input element: the check boxes are marks, not controls", () => {
    const { container } = show();
    expect(container.querySelector("input, select, textarea, button")).toBeNull();
  });

  it("borders the current item", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Pick one" }).closest("tr")!;
    expect(row).toHaveAttribute("data-current", "true");
    expect(row).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("rowheader", { name: "Apple" }).closest("tr")).not.toHaveAttribute("data-current");
  });

  it("marks the changed fields, with a mark element as well as a style", () => {
    const { container } = show({ highlight: new Set(["a2.seen"]) });
    const marked = container.querySelectorAll("mark");
    expect(marked).toHaveLength(1);
    expect(marked[0]).toHaveTextContent("☐Yes");
  });

  it("scrolls the current item into view when asked, without animation if motion is reduced", () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("reduce"), media: query }));
    show({ showCurrent: true });
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll.mock.calls[0]![0]).toMatchObject({ behavior: "auto" });
  });

  it("scrolls smoothly when motion is not reduced, and not at all unless asked", () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: false, media: query }));
    show({ showCurrent: false });
    expect(scroll).not.toHaveBeenCalled();
    show({ showCurrent: true });
    expect(scroll.mock.calls[0]![0]).toMatchObject({ behavior: "smooth" });
  });

  it("keeps an unanswered numeric field in view, with its blank", () => {
    show();
    const row = screen.getByRole("rowheader", { name: "Count it" }).closest("tr")!;
    expect(row).toHaveTextContent("( )times");
    expect(within(row).getByText("( )", { selector: ".blank" })).toBeVisible();
  });

  it("shows the label of a numeric field that does not apply", () => {
    show();
    const row = screen.getByRole("rowheader", { name: /Count again/ }).closest("tr")!;
    expect(row).toHaveTextContent("( )times");
    expect(row).toHaveTextContent("Not for you either");
  });

  it("captions a table of subgroups with the item text, and does not merge items", () => {
    show();
    const tables = screen.getAllByRole("table");
    const names = tables.map((t) => t.querySelector("caption")?.textContent ?? "");
    expect(names).toContain("Which drinks");
    expect(names.filter((n) => n.startsWith("Most in a day"))).toHaveLength(1);
    const first = screen.getByRole("table", { name: /Which drinks/ });
    expect(within(first).getAllByRole("rowheader").map((h) => h.textContent)).toEqual(["Tea", "Milk"]);
  });

  it("says once, in the caption, that a whole item does not apply", () => {
    show();
    const table = screen.getByRole("table", { name: /Most in a day/ });
    expect(within(table).getAllByText("Skipped as a whole")).toHaveLength(1);
  });

  it("omits a cell label that repeats the column header", () => {
    show();
    const table = screen.getByRole("table", { name: /Which drinks/ });
    const cell = within(table).getAllByRole("rowheader")[0]!.closest("tr")!.querySelectorAll("td")[0]!;
    expect(cell).not.toHaveTextContent("Amount");
    expect(cell).toHaveTextContent("( )");
  });

  it("has no accessibility violations", async () => {
    const { container } = show();
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
