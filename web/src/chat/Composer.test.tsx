import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Composer } from "./Composer";

function Box({ onSend, canSend = true }: { onSend: () => void; canSend?: boolean }) {
  const [draft, setDraft] = useState("");
  return <Composer draft={draft} canSend={canSend} onChange={setDraft} onSend={onSend} />;
}

const box = () => screen.getByRole("textbox", { name: "보낼 말" });

describe("Composer", () => {
  it("sends on Enter and on the button", async () => {
    const onSend = vi.fn();
    render(<Box onSend={onSend} />);
    await userEvent.type(box(), "말{Enter}");
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(box()).toHaveValue("말");
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(onSend).toHaveBeenCalledTimes(2);
  });

  it("breaks the line on Shift+Enter", async () => {
    const onSend = vi.fn();
    render(<Box onSend={onSend} />);
    await userEvent.type(box(), "가{Shift>}{Enter}{/Shift}나");
    expect(box()).toHaveValue("가\n나");
    expect(onSend).not.toHaveBeenCalled();
  });

  it("test_composing_enter_does_not_send", () => {
    const onSend = vi.fn();
    render(<Box onSend={onSend} />);
    fireEvent.change(box(), { target: { value: "한" } });
    // While composing; and Safari, which ends composition before the Enter it reports as 229.
    const composing = fireEvent.keyDown(box(), { key: "Enter", isComposing: true });
    const safari = fireEvent.keyDown(box(), { key: "Enter", keyCode: 229 });
    expect(onSend).not.toHaveBeenCalled();
    // Nothing is cancelled either: the input method gets its Enter.
    expect([composing, safari]).toEqual([true, true]);
  });

  it("counts code points against 1,000", () => {
    render(<Box onSend={vi.fn()} />);
    fireEvent.change(box(), { target: { value: "가😀" } });
    expect(screen.getByText("2 / 1,000자")).toBeVisible();
    expect(box()).toHaveAccessibleDescription("2 / 1,000자");
    fireEvent.change(box(), { target: { value: "😀".repeat(1000) } });
    expect(screen.getByText("1,000 / 1,000자")).toBeVisible();
    expect(box()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("says when the words are too long", () => {
    render(<Box onSend={vi.fn()} />);
    fireEvent.change(box(), { target: { value: "가".repeat(1001) } });
    expect(screen.getByText("1,001 / 1,000자 (너무 깁니다)")).toBeVisible();
    expect(box()).toHaveAttribute("aria-invalid", "true");
  });

  it("disables the button when nothing can be sent, and keeps the box for typing", () => {
    render(<Box onSend={vi.fn()} canSend={false} />);
    expect(screen.getByRole("button", { name: "보내기" })).toBeDisabled();
    expect(box()).toBeEnabled();
  });
});
