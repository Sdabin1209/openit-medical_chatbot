import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { LoginPage } from "./LoginPage";

describe("LoginPage (the welcome page)", () => {
  it("names the service and leads to the login, back to where the visitor was", () => {
    render(<LoginPage next="/sessions/7?x=1" />);
    expect(screen.getByRole("heading", { level: 1, name: "건강 문진 도우미" })).toBeVisible();
    expect(screen.getByRole("link", { name: "로그인" })).toHaveAttribute(
      "href",
      `/auth/login?next=${encodeURIComponent("/sessions/7?x=1")}`,
    );
  });

  it("tells a newcomer where to sign up and that an administrator approves", () => {
    render(<LoginPage next="/" />);
    expect(
      screen.getByText("처음이라면 로그인 화면에서 가입할 수 있어요. 가입한 뒤 관리자가 승인하면 이용할 수 있어요."),
    ).toBeVisible();
  });

  // Only what the service does: the chat (the counselor), the form (Q98), a revisit (Q97).
  it("shows the three steps in order", () => {
    render(<LoginPage next="/" />);
    const steps = screen.getByRole("list", { name: "이용 순서" });
    const items = within(steps).getAllByRole("listitem");
    expect(items.map((item) => within(item).getByRole("heading").textContent)).toEqual([
      "대화로 답해요",
      "문진표가 채워져요",
      "다시 답할 수 있어요",
    ]);
    expect(steps.tagName).toBe("OL");
  });

  it("sits in the signed-out frame: the brand in the banner, one main", () => {
    render(<LoginPage next="/" />);
    expect(within(screen.getByRole("banner")).getByRole("link", { name: "오픈잇 누리집 (새 창)" })).toBeVisible();
    expect(screen.getAllByRole("main")).toHaveLength(1);
  });

  it("has no axe violations", async () => {
    const { container } = render(<LoginPage next="/" />);
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
