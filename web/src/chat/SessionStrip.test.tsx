import { render, screen } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import type { SessionStatus } from "../sessionStatus";
import { SessionStrip } from "./SessionStrip";

const bar = () => screen.getByRole("progressbar", { name: "문진 진행" });

describe("SessionStrip", () => {
  it("shows the finished items out of those that apply, as words and as a bar", () => {
    render(<SessionStrip status="active" progress={{ done: 12, total: 31 }} />);
    expect(screen.getByText("12 / 31 항목")).toBeVisible();
    expect(bar()).toHaveAttribute("value", "12");
    expect(bar()).toHaveAttribute("max", "31");
    expect(bar()).toHaveAttribute("aria-valuetext", "12 / 31 항목");
    expect(screen.getByText("생활 습관을 함께 확인하고 있어요")).toBeVisible();
  });

  it("says 완료 with a full bar for a session that ended", () => {
    render(<SessionStrip status="ended" progress={{ done: 30, total: 31 }} />);
    expect(screen.getByText("완료")).toBeVisible();
    expect(screen.queryByText(/항목/)).not.toBeInTheDocument();
    expect(bar()).toHaveAttribute("value", "31");
    expect(bar()).toHaveAttribute("max", "31");
    expect(bar()).toHaveAttribute("aria-valuetext", "완료");
    expect(screen.getByText("답변 정리를 마쳤어요")).toBeVisible();
  });

  it.each([
    ["aborted", "문진이 중단되었어요"],
    ["closed", "문진이 닫혔어요"],
  ] as const)("shows only the count for a session that is %s, never 완료", (status, line) => {
    render(<SessionStrip status={status} progress={{ done: 12, total: 31 }} />);
    expect(screen.getByText("12 / 31 항목")).toBeVisible();
    expect(screen.queryByText("완료")).not.toBeInTheDocument();
    expect(bar()).toHaveAttribute("value", "12");
    expect(screen.getByText(line)).toBeVisible();
  });

  it("shows an empty bar when no item applies, and a full one if such a session ended", () => {
    const { rerender } = render(<SessionStrip status="active" progress={{ done: 0, total: 0 }} />);
    expect(screen.getByText("0 / 0 항목")).toBeVisible();
    // A <progress> with max 0 falls back to max 1; the value has to say empty itself.
    expect(bar()).toHaveAttribute("value", "0");
    expect(Number(bar().getAttribute("max"))).toBeGreaterThan(0);
    rerender(<SessionStrip status="ended" progress={{ done: 0, total: 0 }} />);
    expect(bar().getAttribute("value")).toBe(bar().getAttribute("max"));
  });

  it("always has a value, so the bar never shows as indeterminate", () => {
    render(<SessionStrip status="active" progress={{ done: 0, total: 5 }} />);
    expect(bar()).toHaveAttribute("value", "0");
  });

  it("says the screen is ready before a session, without a bar", () => {
    render(<SessionStrip status={null} />);
    expect(screen.getByText("문진을 시작할 준비가 되었어요")).toBeVisible();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("leaves the bar out while the form has not been read", () => {
    render(<SessionStrip status="active" progress={null} />);
    expect(screen.getByText("생활 습관을 함께 확인하고 있어요")).toBeVisible();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("announces nothing by itself: no live region, so a turn does not read the count out", () => {
    const { container } = render(<SessionStrip status="active" progress={{ done: 1, total: 2 }} />);
    expect(container.querySelector("[aria-live], [role=status], [role=alert], [role=log]")).toBeNull();
  });

  it.each<SessionStatus | null>([null, "active", "ended", "aborted", "closed"])(
    "has no axe violations (%s)",
    async (status) => {
      const { container } = render(<SessionStrip status={status} progress={{ done: 3, total: 9 }} />);
      expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
    },
  );
});
