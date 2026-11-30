import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { QuestionnairePage } from "../api/types";
import madeUp from "./fixtures/made-up.json";
import { QuestionnaireForm, type Revisits } from "./QuestionnaireForm";

const page = madeUp as unknown as QuestionnairePage;

function show(
  overrides: Partial<{
    page: QuestionnairePage;
    highlight: Set<string>;
    showCurrent: boolean;
    revisits: Revisits;
  }> = {},
) {
  return render(
    <QuestionnaireForm
      page={overrides.page ?? page}
      highlight={overrides.highlight ?? new Set()}
      showCurrent={overrides.showCurrent ?? false}
      {...(overrides.revisits === undefined ? {} : { revisits: overrides.revisits })}
    />,
  );
}

/** The made-up page with these items open to a revisit, as the server marks them. */
function revisitable(...ids: string[]): QuestionnairePage {
  const copy = structuredClone(page);
  for (const item of copy.items) {
    if (!ids.includes(item.id)) continue;
    item.revisitable = true;
    item.revisit_utterance = `${item.text} 다시 답할게요`;
  }
  return copy;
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
    // Not even for an item open to a revisit, where nobody asked for revisits (the result screen).
    const { container } = show({ page: revisitable("a1", "c1") });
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

describe("QuestionnaireForm: revisiting a finished item", () => {
  function offer(enabled = true, ids: string[] = ["a1", "c1", "g1"]) {
    const onRevisit = vi.fn(() => true);
    const view = show({ page: revisitable(...ids), revisits: { enabled, onRevisit } });
    return { onRevisit, ...view };
  }

  const form = (shown: QuestionnairePage, enabled: boolean, onRevisit: () => boolean) => (
    <QuestionnaireForm page={shown} highlight={new Set()} showCurrent={false} revisits={{ enabled, onRevisit }} />
  );
  const toggle = (name: string) => screen.getByRole("button", { name: `${name} 다시 답하기` });
  const confirmation = () => screen.queryByRole("group", { name: /이 문항을 다시 답할까요/ });
  const confirmButton = () => screen.getByRole("button", { name: "이 문항 다시 답하기" });

  it("offers a button only on the rows of revisitable items, named with the item", () => {
    offer();
    expect(toggle("1번 Apple")).toBeVisible();
    expect(toggle("3번 Length")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Banana/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pick one/ })).not.toBeInTheDocument();
    // One button for an item drawn in several rows, on its first row.
    expect(screen.getAllByRole("button", { name: /Mixed rows/ })).toHaveLength(1);
    const first = screen.getByRole("rowheader", { name: "Apple" }).closest("tr")!;
    expect(within(first).getByRole("button")).toBe(toggle("1번 Apple"));
    expect(toggle("1번 Apple")).toHaveAttribute("aria-expanded", "false");
  });

  it("keeps the row headers' names and the table's columns", () => {
    offer();
    expect(screen.getByRole("rowheader", { name: "Apple" })).toBeVisible();
    const table = screen.getAllByRole("table")[0]!;
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Seen", "Taken"]);
    // Every row of the table has the same cells.
    const counts = within(table)
      .getAllByRole("row")
      .map((row) => [...row.children].reduce((n, cell) => n + Number(cell.getAttribute("colspan") ?? 1), 0));
    expect(new Set(counts).size).toBe(1);
  });

  it("opens a confirmation beside the row with the current answer, and sends nothing", async () => {
    const { onRevisit } = offer();
    expect(confirmation()).toBeNull();
    await userEvent.click(toggle("1번 Apple"));
    const box = confirmation()!;
    expect(box).toBeVisible();
    expect(toggle("1번 Apple")).toHaveAttribute("aria-expanded", "true");
    expect(box).toHaveTextContent("1번 Apple");
    expect(box).toHaveTextContent("지금 답");
    expect(box).toHaveTextContent("Seen☑Yes");
    expect(box).toHaveTextContent("Taken☐Yes☑No");
    expect(within(box).getByRole("button", { name: "이 문항 다시 답하기" })).toBeVisible();
    expect(within(box).getByRole("button", { name: "닫기" })).toBeVisible();
    // It is the row right after the item's own.
    const row = screen.getByRole("rowheader", { name: "Apple" }).closest("tr")!;
    expect(row.nextElementSibling).toContainElement(box);
    expect(box).toHaveFocus();
    expect(onRevisit).not.toHaveBeenCalled();
  });

  it("shows the blank reason of an item answered without a value", async () => {
    offer(true, ["e1"]);
    await userEvent.click(toggle("5번 Unsure row"));
    expect(confirmation()).toHaveTextContent("Unsure noted");
  });

  it("closes with 닫기 and with Escape, sends nothing, and gives the focus back", async () => {
    const { onRevisit } = offer();
    await userEvent.click(toggle("1번 Apple"));
    await userEvent.click(screen.getByRole("button", { name: "닫기" }));
    expect(confirmation()).toBeNull();
    expect(toggle("1번 Apple")).toHaveFocus();
    expect(toggle("1번 Apple")).toHaveAttribute("aria-expanded", "false");

    await userEvent.keyboard("{Enter}");
    expect(confirmation()).not.toBeNull();
    await userEvent.keyboard("{Escape}");
    expect(confirmation()).toBeNull();
    expect(toggle("1번 Apple")).toHaveFocus();

    // The button closes what it opened.
    await userEvent.click(toggle("1번 Apple"));
    await userEvent.click(toggle("1번 Apple"));
    expect(confirmation()).toBeNull();
    expect(onRevisit).not.toHaveBeenCalled();
  });

  it("keeps one confirmation open at a time", async () => {
    offer();
    await userEvent.click(toggle("1번 Apple"));
    await userEvent.click(toggle("3번 Length"));
    expect(screen.getAllByRole("group", { name: /이 문항을 다시 답할까요/ })).toHaveLength(1);
    expect(confirmation()).toHaveTextContent("3번 Length");
  });

  it("asks for the revisit once, on the confirmation button only, and closes", async () => {
    const { onRevisit } = offer();
    await userEvent.click(toggle("3번 Length"));
    expect(onRevisit).not.toHaveBeenCalled();
    await userEvent.click(confirmButton());
    expect(onRevisit).toHaveBeenCalledTimes(1);
    expect(onRevisit).toHaveBeenCalledWith("c1");
    expect(confirmation()).toBeNull();
  });

  it("gives the focus back to the row's button when the revisit does not start", async () => {
    const onRevisit = vi.fn(() => false);
    show({ page: revisitable("a1"), revisits: { enabled: true, onRevisit } });
    await userEvent.click(toggle("1번 Apple"));
    await userEvent.click(confirmButton());
    expect(onRevisit).toHaveBeenCalledTimes(1);
    expect(toggle("1번 Apple")).toHaveFocus();
  });

  it("works with the keyboard alone, and a held Enter on the row's button sends nothing", async () => {
    const { onRevisit } = offer(true, ["a1"]);
    await userEvent.tab();
    expect(toggle("1번 Apple")).toHaveFocus();
    await userEvent.keyboard("{Enter}{Enter}{Enter}");
    expect(onRevisit).not.toHaveBeenCalled();
    await userEvent.keyboard("{Escape}");
    await userEvent.keyboard(" ");
    expect(confirmation()).toHaveFocus();
    await userEvent.tab();
    expect(confirmButton()).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "닫기" })).toHaveFocus();
    await userEvent.tab({ shift: true });
    await userEvent.keyboard("{Enter}");
    expect(onRevisit).toHaveBeenCalledWith("a1");
  });

  it("waits while it may not revisit: neither button sends", async () => {
    const onRevisit = vi.fn(() => true);
    const { rerender } = render(form(revisitable("a1"), true, onRevisit));
    await userEvent.click(toggle("1번 Apple"));
    rerender(form(revisitable("a1"), false, onRevisit));
    expect(toggle("1번 Apple")).toHaveAttribute("aria-disabled", "true");
    expect(confirmButton()).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(confirmButton());
    expect(onRevisit).not.toHaveBeenCalled();
    // Closing still works, and the focus has somewhere to go.
    await userEvent.click(screen.getByRole("button", { name: "닫기" }));
    expect(toggle("1번 Apple")).toHaveFocus();
    await userEvent.click(toggle("1번 Apple"));
    expect(confirmation()).toBeNull();
  });

  it("says why the buttons wait, and nothing once they work again", async () => {
    // Neutral: the buttons also wait after an abort and while the outcome is read, not only during a turn.
    const reason = "지금은 누를 수 없습니다.";
    const onRevisit = vi.fn(() => true);
    const { rerender } = render(form(revisitable("a1", "c1"), true, onRevisit));
    await userEvent.click(toggle("1번 Apple"));
    expect(toggle("1번 Apple")).not.toHaveAccessibleDescription();
    expect(confirmButton()).not.toHaveAccessibleDescription();
    expect(screen.queryByText(reason)).not.toBeInTheDocument();

    rerender(form(revisitable("a1", "c1"), false, onRevisit));
    expect(toggle("1번 Apple")).toHaveAccessibleDescription(reason);
    expect(toggle("3번 Length")).toHaveAccessibleDescription(reason);
    expect(confirmButton()).toHaveAccessibleDescription(reason);
    // The confirmation shows it too; on the rows it is only for screen readers (no room).
    expect(within(confirmation()!).getByText(reason)).toBeVisible();

    rerender(form(revisitable("a1", "c1"), true, onRevisit));
    expect(toggle("3번 Length")).not.toHaveAccessibleDescription();
    expect(confirmButton()).not.toHaveAccessibleDescription();
  });

  it("brings the focus to the form when a new reading takes away the confirmation that held it", async () => {
    const onRevisit = vi.fn(() => true);
    const { rerender } = render(form(revisitable("a1", "c1"), true, onRevisit));
    await userEvent.click(toggle("1번 Apple"));
    await userEvent.tab();
    expect(confirmButton()).toHaveFocus();
    rerender(form(revisitable("c1"), true, onRevisit));
    expect(confirmation()).toBeNull();
    expect(screen.getByRole("article", { name: "Made-up form" })).toHaveFocus();
    // The form is no tab stop of its own: the focus only lands there.
    expect(screen.getByRole("article", { name: "Made-up form" })).toHaveAttribute("tabindex", "-1");
  });

  it("leaves the focus where it is when the confirmation that goes away did not hold it", async () => {
    const onRevisit = vi.fn(() => true);
    const { rerender } = render(form(revisitable("a1", "c1"), true, onRevisit));
    await userEvent.click(toggle("1번 Apple"));
    toggle("3번 Length").focus();
    rerender(form(revisitable("c1"), true, onRevisit));
    expect(confirmation()).toBeNull();
    expect(toggle("3번 Length")).toHaveFocus();
  });

  it("closes a confirmation whose item is no longer revisitable", async () => {
    const onRevisit = vi.fn(() => true);
    const { rerender } = render(form(revisitable("a1"), true, onRevisit));
    await userEvent.click(toggle("1번 Apple"));
    rerender(form(revisitable(), true, onRevisit));
    expect(confirmation()).toBeNull();
    rerender(form(revisitable("a1"), true, onRevisit));
    expect(confirmation()).toBeNull();
  });

  it.each([
    ["a column table", "1번 Apple"],
    ["plain rows", "3번 Length"],
    ["an item of several rows", "7번 Mixed rows"],
  ])("has no accessibility violations with a confirmation open in %s", async (_, name) => {
    const { container } = offer();
    expect((await axe.run(container, { rules: { "color-contrast": { enabled: false } } })).violations).toEqual([]);
    await userEvent.click(toggle(name));
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
