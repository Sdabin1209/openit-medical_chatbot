import { render, screen, act, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, setRefusalHandler } from "./api/client";
import { AuthGate, useSession } from "./auth";

const replaceLocation = vi.hoisted(() => vi.fn());
vi.mock("./navigate", () => ({ replaceLocation }));

type Reply = { status: number; body?: unknown; problem?: boolean };

const LIMITS = { idle_timeout_seconds: 1800, expires_in_seconds: 43200 };

/** Answers by path; an unlisted path fails the test loudly. */
function server(replies: Record<string, Reply>) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const reply = replies[String(input)];
    if (!reply) throw new Error(`unexpected request ${String(input)}`);
    return Promise.resolve(
      new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
        status: reply.status,
        headers: {
          "content-type": reply.problem ? "application/problem+json" : "application/json",
        },
      }),
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Screen() {
  const { csrf, accountUrl } = useSession();
  return (
    <p>
      화면 내용 {csrf} {accountUrl ?? "없음"}
    </p>
  );
}

function renderGate(path = "/sessions/7?x=1") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthGate>
        <Screen />
      </AuthGate>
    </MemoryRouter>,
  );
}

beforeEach(() => replaceLocation.mockReset());
afterEach(() => {
  setRefusalHandler(null);
  vi.unstubAllGlobals();
});

describe("AuthGate", () => {
  it("shows the app with the session from a 200", async () => {
    server({
      "/account/session": {
        status: 200,
        body: { ...LIMITS, csrf_token: "tok", account_console_url: "https://auth.example/account" },
      },
    });
    renderGate();
    expect(await screen.findByText("화면 내용 tok https://auth.example/account")).toBeVisible();
  });

  it("shows the login link, with the current path as next, on a 401", async () => {
    server({
      "/account/session": { status: 401, problem: true, body: { type: "/problems/not-authenticated" } },
    });
    renderGate();
    const link = await screen.findByRole("link", { name: "로그인" });
    expect(link).toHaveAttribute("href", `/auth/login?next=${encodeURIComponent("/sessions/7?x=1")}`);
    expect(screen.queryByText(/화면 내용/)).not.toBeInTheDocument();
    expect(replaceLocation).not.toHaveBeenCalled();
  });

  it("shows the not-approved page, saying nothing of pending or revoked", async () => {
    server({
      "/account/session": { status: 403, problem: true, body: { type: "/problems/not-approved" } },
      "/auth/session": { status: 200, body: { csrf_token: "stored" } },
      "/auth/logout": { status: 204 },
    });
    const fetchMock = vi.mocked(fetch);
    renderGate();
    expect(await screen.findByText(/관리자 승인 후 이용할 수 있습니다/)).toBeVisible();
    expect(document.body.textContent).not.toMatch(/대기|회수|취소|거부/);

    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));

    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    const logout = fetchMock.mock.calls.find(([url]) => String(url) === "/auth/logout")!;
    expect(new Headers((logout[1] as RequestInit).headers).get("X-CSRF-Token")).toBe("stored");
  });

  it("shows a message on a 503", async () => {
    server({
      "/account/session": { status: 503, problem: true, body: { type: "/problems/identity-unavailable" } },
    });
    renderGate();
    expect(await screen.findByRole("alert")).toHaveTextContent("로그인 서비스에 연결할 수 없습니다");
    // Outside the login, in the signed-out frame.
    expect(screen.getByRole("banner")).toHaveTextContent("건강 문진 도우미");
    expect(screen.getAllByRole("main")).toHaveLength(1);
  });

  it("says it is loading inside the signed-out frame, so the page does not jump when the answer comes", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    renderGate();
    expect(screen.getByRole("status")).toHaveTextContent("불러오는 중입니다.");
    expect(screen.getByRole("banner")).toHaveTextContent("건강 문진 도우미");
  });

  it("does not blame the login service for other failures", async () => {
    server({ "/account/session": { status: 500, problem: true, body: { type: "/problems/internal" } } });
    renderGate();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("화면을 불러오지 못했습니다");
    expect(alert).not.toHaveTextContent("로그인 서비스");
  });

  it("goes home when the stored login is gone while logging out of the not-approved page", async () => {
    server({
      "/account/session": { status: 403, problem: true, body: { type: "/problems/not-approved" } },
      "/auth/session": { status: 401, problem: true, body: { type: "/problems/not-authenticated" } },
    });
    renderGate();
    await userEvent.click(await screen.findByRole("button", { name: "로그아웃" }));
    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
  });

  it("clears the not-approved page after a failed logout, and retries with the token it had", async () => {
    let status = 500;
    const fetchMock = server({
      "/account/session": { status: 403, problem: true, body: { type: "/problems/not-approved" } },
      "/auth/session": { status: 200, body: { csrf_token: "stored" } },
    });
    const answer = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation((input) =>
      String(input) === "/auth/logout" ? Promise.resolve(new Response(null, { status })) : answer(input),
    );
    renderGate();
    await userEvent.click(await screen.findByRole("button", { name: "로그아웃" }));
    expect(await screen.findByRole("heading", { name: "로그아웃을 확인하지 못했습니다" })).toBeVisible();
    expect(screen.queryByText(/관리자 승인 후/)).not.toBeInTheDocument();
    const asked = fetchMock.mock.calls.filter(([url]) => String(url) === "/auth/session").length;

    status = 204;
    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    expect(fetchMock.mock.calls.filter(([url]) => String(url) === "/auth/session")).toHaveLength(asked);
  });

  it("fetches the token at the retry when the first try got none", async () => {
    let reachable = false;
    const fetchMock = vi.fn<(input: RequestInfo | URL, init?: RequestInit) => Promise<Response>>((input) => {
      const path = String(input);
      if (path === "/account/session") {
        const body = JSON.stringify({ type: "/problems/not-approved" });
        return Promise.resolve(
          new Response(body, { status: 403, headers: { "content-type": "application/problem+json" } }),
        );
      }
      if (!reachable) return Promise.reject(new TypeError("network"));
      return Promise.resolve(
        path === "/auth/session"
          ? new Response(JSON.stringify({ csrf_token: "late" }))
          : new Response(null, { status: 204 }),
      );
    });
    vi.stubGlobal("fetch", fetchMock);
    renderGate();
    await userEvent.click(await screen.findByRole("button", { name: "로그아웃" }));
    expect(await screen.findByRole("heading", { name: "로그아웃을 확인하지 못했습니다" })).toBeVisible();

    reachable = true;
    await userEvent.click(screen.getByRole("button", { name: "다시 로그아웃" }));
    await waitFor(() => expect(replaceLocation).toHaveBeenCalledWith("/"));
    const logout = fetchMock.mock.calls.find(([url]) => String(url) === "/auth/logout")!;
    expect(new Headers(logout[1]?.headers).get("X-CSRF-Token")).toBe("late");
  });

  it("test_expired_session_removes_screen_content", async () => {

    server({
      "/account/session": { status: 200, body: { ...LIMITS, csrf_token: "tok", account_console_url: null } },
      "/account/sessions": { status: 401, problem: true, body: { type: "/problems/not-authenticated" } },
    });
    renderGate();
    expect(await screen.findByText(/화면 내용/)).toBeVisible();
    // The gate listens from an effect, which may not have run yet when the content shows.
    await act(async () => {});

    await act(async () => {
      await api("/account/sessions").catch(() => undefined);
    });

    expect(screen.queryByText(/화면 내용/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "다시 로그인" })).toHaveAttribute(
      "href",
      `/auth/login?next=${encodeURIComponent("/sessions/7?x=1")}`,
    );
  });
});
