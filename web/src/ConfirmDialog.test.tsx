import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConfirmDialog } from "./ConfirmDialog";
import { SessionWarningContext, type WarningKind } from "./sessionWarningContext";
import base from "./styles/base.css?raw";

function ask(warning: WarningKind, busy: boolean, onCancel: () => void, onConfirm: () => void = () => undefined) {
  return (
    <SessionWarningContext.Provider value={warning}>
      <ConfirmDialog title="삭제할까요" confirmLabel="삭제" busy={busy} onConfirm={onConfirm} onCancel={onCancel}>
        내용
      </ConfirmDialog>
    </SessionWarningContext.Provider>
  );
}

describe("a question and the expiry warning", () => {
  it("an open question is closed when the warning appears", () => {
    const onCancel = vi.fn();
    const { rerender } = render(ask("none", false, onCancel));
    expect(onCancel).not.toHaveBeenCalled();
    rerender(ask("extendable", false, onCancel));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("a busy question stays", () => {
    const onCancel = vi.fn();
    const { rerender } = render(ask("none", true, onCancel));
    rerender(ask("extendable", true, onCancel));
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { hidden: true })).toHaveAttribute("open");
  });

  it("a question asked while the warning shows stays and can be answered", () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(ask("extendable", false, onCancel, onConfirm));
    expect(onCancel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "삭제", hidden: true }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("a question asked during the final warning stays and can be answered", () => {
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(ask("final", false, onCancel, onConfirm));
    expect(onCancel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "삭제", hidden: true }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("an open question stays when the final warning appears: it has no button to reach", () => {
    const onCancel = vi.fn();
    const { rerender } = render(ask("none", false, onCancel));
    rerender(ask("final", false, onCancel));
    expect(onCancel).not.toHaveBeenCalled();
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

describe("buttons that wait", () => {
  it("say why while the work runs, and nothing once it is done", () => {
    const { rerender } = render(ask("none", true, vi.fn()));
    for (const name of ["취소", "삭제"]) {
      const button = screen.getByRole("button", { name, hidden: true });
      expect(button).toHaveAttribute("aria-disabled", "true");
      expect(button).toHaveAccessibleDescription("처리하는 중입니다.");
    }
    expect(screen.getByText("처리하는 중입니다.")).toBeVisible();
    rerender(ask("none", false, vi.fn()));
    for (const name of ["취소", "삭제"]) {
      expect(screen.getByRole("button", { name, hidden: true })).not.toHaveAccessibleDescription();
    }
    expect(screen.queryByText("처리하는 중입니다.")).not.toBeInTheDocument();
  });
});
