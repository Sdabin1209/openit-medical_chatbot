/** The screen clears itself when the login ends without this tab asking the server (ASVS 14.3.1). */
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { holdExpiry } from "./api/activity";
import { api, setUnauthorizedHandler } from "./api/client";
import { fakeFetch, json, problem, summary, type Call } from "./pages/accountServer";
import { routes } from "./routes";

const replaceLocation = vi.hoisted(() => vi.fn());
vi.mock("./navigate", () => ({ replaceLocation }));

const CHANNEL = "openit-session";
const MINUTE = 60_000;
const INFO = {
  csrf_token: "tok",
  account_console_url: null,
  idle_timeout_seconds: 30 * 60,
  expires_in_seconds: 12 * 60 * 60,
};

/** A real timer, taken before any test fakes them: other tabs' messages arrive on real ones. */
const realTimeout = globalThis.setTimeout;
const delivery = () => new Promise<void>((resolve) => realTimeout(resolve, 30));

let heard: unknown[] = [];
let otherTab: BroadcastChannel;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  replaceLocation.mockReset();
  heard = [];
  otherTab = new BroadcastChannel(CHANNEL);
  otherTab.onmessage = (event) => heard.push(event.data);
});
afterEach(() => {
  otherTab.close();
  setUnauthorizedHandler(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function open(extra: (call: Call) => Response | undefined = () => undefined, info = INFO) {
  const calls = fakeFetch((call) => {
    const own = extra(call);
    if (own) return own;
    if (call.path === "/account/session") return json(info);
    if (call.path === "/account/sessions" && call.method === "GET") return json([summary("a")]);
    return undefined;
  });
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/"] })} />);
  await screen.findByText("Last words");
  return calls;
}

const content = () => screen.queryByText("Last words");
const expired = () => screen.queryByRole("heading", { name: "로그인이 끝났습니다" });
const unconfirmed = () => screen.queryByRole("heading", { name: "로그아웃을 확인하지 못했습니다" });
const later = (minutes: number) => act(() => vi.advanceTimersByTimeAsync(minutes * MINUTE));
const ask = (path: string) => act(() => api(path).then(() => undefined, () => undefined));

async function fromAnotherTab(message: unknown) {
  await act(async () => {
    otherTab.postMessage(message);
    await delivery();
  });
}

describe("the login running out", () => {
  it("clears the screen when the idle limit passes, without asking the server", async () => {
    const calls = await open();
    const before = calls.length;
    await later(29);
    expect(content()).toBeInTheDocument();
    await later(2);
    expect(content()).not.toBeInTheDocument();
    expect(expired()).toBeVisible();
    expect(calls).toHaveLength(before);
  });

  it("counts the idle limit from the last request that reached the server", async () => {
    await open((call) => (call.path === "/account/gone" ? problem(404, "/problems/not-found") : undefined));
    await later(20);
    await ask("/account/gone");
    await later(20);
    expect(content()).toBeInTheDocument();
    await later(11);
    expect(expired()).toBeVisible();
  });

  it("does not count requests the server does not count as activity", async () => {
    await open((call) => {
      if (call.path === "/account/down") return problem(503, "/problems/identity-unavailable");
      if (call.path === "/account/forged") return problem(403, "/problems/csrf");
      if (call.path === "/account/unreachable") throw new TypeError("network");
      return undefined;
    });
    await later(20);
    await ask("/account/down");
    await ask("/account/forged");
    await ask("/account/unreachable");
    await ask("/auth/session");
    await later(11);
    expect(expired()).toBeVisible();
  });

  it("clears at the maximum age, however busy the screen was", async () => {
    await open(undefined, { ...INFO, expires_in_seconds: 10 * 60 });
    await later(9);
    await ask("/account/sessions");
    expect(content()).toBeInTheDocument();
    await later(2);
    expect(expired()).toBeVisible();
  });

  it("checks again when the tab is shown, as a hidden tab's timers run late", async () => {
    await open();
    vi.setSystemTime(Date.now() + 31 * MINUTE);
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(expired()).toBeVisible();
  });

  it("does not cut a streaming turn, and checks when it ends", async () => {
    await open();
    const release = holdExpiry();
    await later(31);
    expect(content()).toBeInTheDocument();
    act(() => release());
    expect(expired()).toBeVisible();
  });

  it("notices within half a minute that the clock jumped, as after the computer slept", async () => {
    await open();
    // The clock moves on and no timer has run for it; no event tells the page either.
    vi.setSystemTime(Date.now() + 31 * MINUTE);
    await later(0.5);
    expect(expired()).toBeVisible();
  });

  it("checks again when the window gets the focus", async () => {
    await open();
    vi.setSystemTime(Date.now() + 31 * MINUTE);
    act(() => {
      window.dispatchEvent(new Event("focus"));
    });
    expect(expired()).toBeVisible();
  });

  it("does not let a hung stream hold the maximum age", async () => {
    await open(undefined, { ...INFO, expires_in_seconds: 40 * 60 });
    const release = holdExpiry();
    await later(39);
    expect(content()).toBeInTheDocument();
    await later(2);
    expect(content()).not.toBeInTheDocument();
    expect(expired()).toBeVisible();
    release();
  });

  it("counts what another tab of the same login did", async () => {
    await open();
    await later(20);
    await fromAnotherTab({ type: "seen", login: "tok", at: Date.now() });
    await later(20);
    expect(content()).toBeInTheDocument();
    await fromAnotherTab({ type: "seen", login: "another", at: Date.now() });
    await later(11);
    expect(expired()).toBeVisible();
  });
});

describe("other tabs", () => {
  it("clears on another tab's logout", async () => {
    await open();
    await fromAnotherTab({ type: "logout" });
    expect(content()).not.toBeInTheDocument();
    expect(expired()).toBeVisible();
  });

  it("clears when another tab of the same login ran out, not one of a replaced login", async () => {
    await open();
    await fromAnotherTab({ type: "expired", login: "an older one" });
    expect(content()).toBeInTheDocument();
    await fromAnotherTab({ type: "expired", login: "tok" });
    expect(expired()).toBeVisible();
  });

  it("clears on another tab's unconfirmed logout, and follows when that tab gets it done", async () => {
    await open();
    await fromAnotherTab({ type: "logout-unconfirmed" });
    expect(content()).not.toBeInTheDocument();
    expect(unconfirmed()).toBeVisible();
    await fromAnotherTab({ type: "logout" });
    expect(expired()).toBeVisible();
  });

  it("ignores what is not one of its messages", async () => {
    await open();
    for (const message of [null, "logout", { type: "other" }, { type: "expired" }, { type: "seen", login: "tok" }]) {
      await fromAnotherTab(message);
    }
    expect(content()).toBeInTheDocument();
  });

  it("tells the others of a logout", async () => {
    await open();
    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));
    await waitFor(() => expect(heard).toContainEqual({ type: "logout" }));
    expect(replaceLocation).toHaveBeenCalledWith("/");
  });

  it("tells the others of a logout it could not confirm", async () => {
    await open((call) => (call.path === "/auth/logout" ? problem(500, "/problems/internal") : undefined));
    await userEvent.click(screen.getByRole("button", { name: "로그아웃" }));
    await waitFor(() => expect(heard).toContainEqual({ type: "logout-unconfirmed" }));
  });

  it("tells the others when its login ran out", async () => {
    await open();
    await later(31);
    await act(delivery);
    expect(heard).toContainEqual({ type: "expired", login: "tok" });
  });

  it("tells the others when the server refuses the login", async () => {
    await open((call) => (call.path === "/account/refused" ? problem(401, "/problems/not-authenticated") : undefined));
    await ask("/account/refused");
    await act(delivery);
    expect(expired()).toBeVisible();
    expect(heard).toContainEqual({ type: "expired", login: "tok" });
  });
});
