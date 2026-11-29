import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";
import { SessionWarningContext } from "./sessionWarningContext";
import base from "./styles/base.css?raw";

function ask(warning: boolean, busy: boolean, onCancel: () => void) {
  return (
    <SessionWarningContext.Provider value={warning}>
      <ConfirmDialog title="삭제할까요" confirmLabel="삭제" busy={busy} onConfirm={() => undefined} onCancel={onCancel}>
        내용
      </ConfirmDialog>
    </SessionWarningContext.Provider>
  );
}

describe("a question and the expiry warning", () => {
  it("an open question is closed when the warning appears", () => {
    const onCancel = vi.fn();
    const { rerender } = render(ask(false, false, onCancel));
    expect(onCancel).not.toHaveBeenCalled();
    rerender(ask(true, false, onCancel));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("a busy question stays", () => {
    const onCancel = vi.fn();
    const { rerender } = render(ask(false, true, onCancel));
    rerender(ask(true, true, onCancel));
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { hidden: true })).toHaveAttribute("open");
  });

  it("a question asked while the warning shows is closed at once", () => {
    const onCancel = vi.fn();
    render(ask(true, false, onCancel));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});

describe("the warning and the tab row", () => {
  // jsdom does no layout: pin the rule that keeps the sticky tabs from covering the warning (WCAG 2.4.11).
  it("takes the tab row out of sticky while the warning shows", () => {
    const rules = base.replace(/\/\*[\s\S]*?\*\//g, "");
    const body = /body:has\(\.session-warning\)\s+\.tab-list\s*\{([^}]*)\}/.exec(rules)?.[1] ?? "";
    expect(body).toMatch(/position:\s*static/);
  });
});
