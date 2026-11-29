import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SessionContext } from "../auth";
import { Shell } from "./Shell";

const replaceLocation = vi.hoisted(() => vi.fn());
vi.mock("../navigate", () => ({ replaceLocation }));

function renderShell(accountUrl: string | null) {
  const router = createMemoryRouter(
    [{ element: <Shell />, children: [{ path: "/", element: <h1>본문</h1> }] }],
    { initialEntries: ["/"] },
  );
  return render(
    <SessionContext.Provider value={{ csrf: "tok", accountUrl }}>
      <RouterProvider router={router} />
    </SessionContext.Provider>,
  );
}

beforeEach(() => replaceLocation.mockReset());
afterEach(() => vi.unstubAllGlobals());

describe("Shell", () => {
  it("links the list, the keys and the account console, around the page", () => {
    renderShell("https://auth.example/account");
    expect(screen.getByRole("link", { name: "문진 목록" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "API 키" })).toHaveAttribute("href", "/keys");
    expect(screen.getByRole("link", { name: "계정 설정" })).toHaveAttribute(
      "href",
      "https://auth.example/account",
    );
    expect(screen.getByRole("heading", { name: "본문" })).toBeVisible();
  });

  it("leaves out the account link when there is no console url", () => {
    renderShell(null);
    expect(screen.queryByRole("link", { name: "계정 설정" })).not.toBeInTheDocument();
  });

  it("logs out with the CSRF token, then replaces the location", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    renderShell(null);

    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));

    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("/auth/logout");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-CSRF-Token")).toBe("tok");
    expect(fetchMock.mock.invocationCallOrder[0]!).toBeLessThan(replaceLocation.mock.invocationCallOrder[0]!);
  });

  it("asks for a reload when the CSRF token is stale", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ type: "/problems/csrf" }), {
          status: 403,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    renderShell(null);
    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("새로고침");
    expect(replaceLocation).not.toHaveBeenCalled();
  });

  it("stays and says so when the logout fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 500 })));
    renderShell(null);
    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("로그아웃하지 못했습니다");
    expect(replaceLocation).not.toHaveBeenCalled();
  });
});
