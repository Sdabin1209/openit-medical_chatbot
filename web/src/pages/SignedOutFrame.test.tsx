import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import type { ReactElement } from "react";
import { describe, expect, it } from "vitest";
import { ExpiredPage } from "./ExpiredPage";
import { LoggingOutPage } from "./LoggingOutPage";
import { LoginErrorPage } from "./LoginErrorPage";
import { LogoutUnconfirmedPage } from "./LogoutUnconfirmedPage";
import { NotApprovedPage } from "./NotApprovedPage";
import { ReplacedPage } from "./ReplacedPage";
import { SignedOutFrame } from "./SignedOutFrame";

describe("SignedOutFrame", () => {
  it("puts the brand in the banner and the content in the one main region, on a card", () => {
    render(
      <SignedOutFrame>
        <h1>안내</h1>
      </SignedOutFrame>,
    );
    const banner = screen.getByRole("banner");
    expect(within(banner).getByRole("link", { name: "연세대학교 미래캠퍼스 누리집 (새 창)" })).toBeVisible();
    expect(within(banner).getByText("건강 문진 도우미")).toBeVisible();
    // No menu: nothing to reach before the login.
    expect(within(banner).queryByRole("navigation")).not.toBeInTheDocument();
    const main = screen.getByRole("main");
    expect(within(main).getByRole("heading", { name: "안내" }).closest(".signed-out-card")).not.toBeNull();
  });
});

// Every screen outside the login wears the same frame.
const PAGES: [string, ReactElement][] = [
  ["ExpiredPage", <ExpiredPage next="/" />],
  ["LoginErrorPage", <LoginErrorPage />],
  ["ReplacedPage", <ReplacedPage next="/" />],
  ["NotApprovedPage", <NotApprovedPage />],
  ["LoggingOutPage", <LoggingOutPage />],
  ["LogoutUnconfirmedPage", <LogoutUnconfirmedPage csrf="tok" stale={false} />],
];

describe.each(PAGES)("%s", (_name, page) => {
  it("sits in the signed-out frame, with one main and no axe violations", async () => {
    const { container } = render(page);
    expect(within(screen.getByRole("banner")).getByText("건강 문진 도우미")).toBeVisible();
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(container.querySelector(".signed-out-card h1")).not.toBeNull();
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
