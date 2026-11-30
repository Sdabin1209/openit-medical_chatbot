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
});
