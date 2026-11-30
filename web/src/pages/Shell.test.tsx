import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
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

  it("puts the brand and the menu in the page's banner, the page in its main region", () => {
    renderShell("https://auth.example/account");
    const banner = screen.getByRole("banner");
    expect(within(banner).getByRole("img", { name: "연세대학교 미래캠퍼스 누리집" })).toBeVisible();
    expect(within(banner).getByRole("img", { name: "오픈잇 누리집" })).toBeVisible();
    expect(within(banner).getByText("건강 문진 도우미")).toBeVisible();
    const menu = within(banner).getByRole("navigation", { name: "주 메뉴" });
    expect(within(menu).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "문진 목록",
      "API 키",
      "계정 설정",
    ]);
    expect(within(menu).getByRole("button", { name: "로그아웃" })).toBeVisible();
    expect(within(screen.getByRole("main")).getByRole("heading", { name: "본문" })).toBeVisible();
  });

  it("has no axe violations", async () => {
    const { container } = renderShell("https://auth.example/account");
    expect((await axe.run(container)).violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});

const INFO = { csrf_token: "tok", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 };

/** The shell behind the login gate, which takes the whole tree away when a logout fails. */
function renderGated(logout: (init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url, init) =>
    url === "/auth/logout"
      ? logout(init)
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

/** A logout request that answers only by being given up. */
const hung = (init?: RequestInit) =>
  new Promise<Response>((_, reject) =>
    init?.signal?.addEventListener("abort", () => reject(new DOMException("timed out", "TimeoutError"))),
  );

/** Stands in for `AbortSignal.timeout`: the test says when the time is up. */
function stubTimeout() {
  const given: { ms: number; elapse: () => void }[] = [];
  vi.spyOn(AbortSignal, "timeout").mockImplementation((ms) => {
    const controller = new AbortController();
    given.push({ ms, elapse: () => controller.abort() });
    return controller.signal;
  });
  return given;
}

describe("logging out", () => {
  it("logs out with the CSRF token, then replaces the location", async () => {
    const fetchMock = renderGated(() => Promise.resolve(new Response(null, { status: 204 })));
    await leave();
    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    const [url, init] = fetchMock.mock.calls.at(-1)!;
    expect(url).toBe("/auth/logout");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("X-CSRF-Token")).toBe("tok");
  });

  it("clears the screen as soon as it is pressed, before the server answers", async () => {
    stubTimeout();
    renderGated(hung);
    await leave();
    expect(screen.getByText(/로그아웃하는 중입니다/)).toBeVisible();
    cleared();
  });

  it("gives up after ten seconds and says it could not confirm, on the retry too", async () => {
    const given = stubTimeout();
    renderGated(hung);
    await leave();
    expect(given.map((t) => t.ms)).toEqual([10_000]);
    act(() => given[0]!.elapse());
    expect(await unconfirmed()).toBeVisible();
    cleared();

    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    act(() => given[1]!.elapse());
    expect(await screen.findByText(/아직 로그아웃하지 못했습니다/)).toBeVisible();
  });
});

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

  it("asks for a reload when a retry finds the token stale", async () => {
    let answer = () => Promise.resolve(new Response(null, { status: 500 }));
    renderGated(() => answer());
    await leave();
    await unconfirmed();
    answer = () =>
      Promise.resolve(
        new Response(JSON.stringify({ type: "/problems/csrf" }), {
          status: 403,
          headers: { "content-type": "application/problem+json" },
        }),
      );
    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    const reload = await screen.findByRole("button", { name: "새로고침" });
    expect(screen.queryByRole("button", { name: "다시 로그아웃" })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("화면이 오래되었습니다");
    expect(screen.queryByText(/아직 로그아웃하지 못했습니다/)).not.toBeInTheDocument();
    expect(reload).toHaveFocus();
    await userEvent.click(reload);
    expect(replaceLocation).toHaveBeenCalledWith("/");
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
