import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "./routes";

afterEach(() => vi.unstubAllGlobals());

describe("routes", () => {
  it("answers an unknown path in Korean, inside the shell", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ csrf_token: "t", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/nope"] })} />);
    expect(await screen.findByRole("heading", { name: "찾을 수 없는 화면입니다" })).toBeVisible();
    // The shell's own main holds it: no main inside a main.
    expect(screen.getAllByRole("main")).toHaveLength(1);
  });

  it("shows a screen that breaks in the signed-out frame, with one banner and one main", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const broken = routes.map((route) => (route.path === "/login-error" ? { ...route, element: <Broken /> } : route));
    render(<RouterProvider router={createMemoryRouter(broken, { initialEntries: ["/login-error"] })} />);
    expect(await screen.findByRole("heading", { name: "문제가 생겼습니다" })).toBeVisible();
    expect(screen.getAllByRole("banner")).toHaveLength(1);
    expect(screen.getAllByRole("main")).toHaveLength(1);
  });
});

function Broken(): never {
  throw new Error("broken screen");
}
