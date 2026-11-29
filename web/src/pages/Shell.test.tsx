import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthGate, SessionContext } from "../auth";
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

});

const INFO = { csrf_token: "tok", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 };

/** The shell behind the login gate, which takes the whole tree away when a logout fails. */
function renderGated(logout: () => Promise<Response>) {
  const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url) =>
    url === "/auth/logout"
      ? logout()
      : Promise.resolve(new Response(JSON.stringify(INFO), { headers: { "content-type": "application/json" } })),
  );
  vi.stubGlobal("fetch", fetchMock);
  const element = (
    <AuthGate>
      <Shell />
    </AuthGate>
  );
  const router = createMemoryRouter([{ element, children: [{ path: "/", element: <h1>본문</h1> }] }], {
    initialEntries: ["/"],
  });
  render(<RouterProvider router={router} />);
  return fetchMock;
}

const leave = async () => userEvent.click(await screen.findByRole("button", { name: "로그아웃" }));
const unconfirmed = () => screen.findByRole("heading", { name: "로그아웃을 확인하지 못했습니다" });

function cleared() {
  expect(screen.queryByRole("heading", { name: "본문" })).not.toBeInTheDocument();
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  expect(replaceLocation).not.toHaveBeenCalled();
}

describe("a logout that could not be confirmed", () => {
  it.each([
    ["a server error", () => Promise.resolve(new Response(null, { status: 500 }))],
    ["no connection", () => Promise.reject(new TypeError("network"))],
  ])("clears the screen after %s and offers to try again with the same token", async (_, failure) => {
    let answer: () => Promise<Response> = failure;
    const fetchMock = renderGated(() => answer());
    await leave();
    expect(await unconfirmed()).toBeVisible();
    cleared();
    expect(screen.getByRole("alert")).toHaveTextContent("서버에서 로그아웃되었는지 확인하지 못했습니다");

    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    expect(await screen.findByText(/아직 로그아웃하지 못했습니다/)).toBeVisible();
    cleared();

    answer = () => Promise.resolve(new Response(null, { status: 204 }));
    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    const logouts = fetchMock.mock.calls.filter(([url]) => url === "/auth/logout");
    expect(logouts).toHaveLength(3);
    for (const [, init] of logouts) expect(new Headers(init?.headers).get("X-CSRF-Token")).toBe("tok");
  });

  it("clears the screen when the token is stale too, and asks for a reload", async () => {
    renderGated(() =>
      Promise.resolve(
        new Response(JSON.stringify({ type: "/problems/csrf" }), {
          status: 403,
          headers: { "content-type": "application/problem+json" },
        }),
      ),
    );
    await leave();
    expect(await unconfirmed()).toBeVisible();
    cleared();
    expect(screen.queryByRole("button", { name: "다시 로그아웃" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "새로고침" }));
    expect(replaceLocation).toHaveBeenCalledWith("/");
  });
});
