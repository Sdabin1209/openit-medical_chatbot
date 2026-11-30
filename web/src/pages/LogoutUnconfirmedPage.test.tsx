import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LogoutUnconfirmedPage } from "./LogoutUnconfirmedPage";

const ending = vi.hoisted(() => ({ finish: (): void => undefined }));
vi.mock("../logout", () => ({
  endLogin: () => new Promise<void>((_, reject) => (ending.finish = () => reject(new Error("offline")))),
  isStaleToken: () => false,
}));

afterEach(() => vi.clearAllMocks());

describe("LogoutUnconfirmedPage", () => {
  it("says why the retry button waits while it tries, and nothing after", async () => {
    render(<LogoutUnconfirmedPage csrf="tok" stale={false} />);
    const button = screen.getByRole("button", { name: "다시 로그아웃" });
    expect(button).not.toHaveAccessibleDescription();
    await userEvent.click(button);
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAccessibleDescription("로그아웃하는 중입니다.");
    ending.finish();
    await waitFor(() => expect(button).toHaveAttribute("aria-disabled", "false"));
    expect(button).not.toHaveAccessibleDescription();
  });
});
