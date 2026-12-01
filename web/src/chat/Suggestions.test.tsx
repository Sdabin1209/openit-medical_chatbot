import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it, vi } from "vitest";
import { Suggestions, type SuggestionBlock } from "./Suggestions";

const TEXTS = ["아니요, 없어요", "네, 있어요"];

function show(texts: string[] = TEXTS, blocked: SuggestionBlock = null) {
  const onPick = vi.fn();
  return { onPick, ...render(<Suggestions texts={texts} blocked={blocked} onPick={onPick} />) };
}

const group = () => screen.getByRole("group", { name: "이렇게 답해 볼 수 있어요" });
const chips = () => within(group()).getAllByRole("button");

describe("Suggestions", () => {
  it("shows each text as a chip under its label, in order", () => {
    show();
    expect(screen.getByText("이렇게 답해 볼 수 있어요")).toBeVisible();
    expect(chips().map((chip) => chip.textContent)).toEqual(TEXTS);
  });

  it("draws nothing for an empty list", () => {
    const { container } = show([]);
    expect(container).toBeEmptyDOMElement();
  });

  it("hands the pressed chip's text on, by pointer and by keyboard", async () => {
    const { onPick } = show();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "아니요, 없어요" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(onPick).toHaveBeenLastCalledWith("아니요, 없어요");
    await userEvent.click(screen.getByRole("button", { name: "네, 있어요" }));
    expect(onPick).toHaveBeenLastCalledWith("네, 있어요");
    expect(onPick).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["waiting", "지금은 누를 수 없습니다."],
    ["typed", "입력칸을 비우면 누를 수 있습니다."],
  ] as const)("cannot be pressed while %s, and says why in one line", async (blocked, reason) => {
    const { onPick } = show(TEXTS, blocked);
    for (const chip of chips()) {
      expect(chip).toHaveAttribute("aria-disabled", "true");
      expect(chip).toHaveAccessibleDescription(reason);
      // Still focusable, so the reason can be heard on it.
      expect(chip).toBeEnabled();
    }
    await userEvent.click(chips()[0]!);
    expect(onPick).not.toHaveBeenCalled();
  });

  it("shows the reason about the box, which the patient can act on", () => {
    show(TEXTS, "typed");
    expect(screen.getByText("입력칸을 비우면 누를 수 있습니다.")).toBeVisible();
  });

  it.each([null, "waiting", "typed"] as const)("has no accessibility violations (blocked: %s)", async (blocked) => {
    const { container } = show(TEXTS, blocked);
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
