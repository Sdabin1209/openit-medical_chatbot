/** The screen clears itself when the login ends without this tab asking the server (ASVS 14.3.1). */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { holdExpiry } from "./api/activity";
import { api, setRefusalHandler } from "./api/client";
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
  setRefusalHandler(null);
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
  // The gate listens from effects, which may not have run yet when the content shows.
  await act(async () => {});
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
      if (call.path === "/account/old") return problem(403, "/problems/reauthentication-required");
      if (call.path === "/account/unreachable") throw new TypeError("network");
      return undefined;
    });
    await later(20);
    await ask("/account/down");
    await ask("/account/old");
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

const keepOn = () => screen.queryByRole("button", { name: "계속 이용" });
const warning = () => screen.queryByRole("alert");
const sessionReads = (calls: Call[]) => calls.filter((call) => call.path === "/account/session").length;
const press = () => userEvent.click(screen.getByRole("button", { name: "계속 이용" }));

// WCAG 2.2.1: a time limit is announced ahead of time and can be extended.
describe("the warning before the login runs out", () => {
  it("comes five minutes ahead, says when, and is announced", async () => {
    vi.setSystemTime(new Date("2026-11-29T05:00:00Z")); // 14:00 in Korea.
    await open();
    await later(24);
    expect(warning()).not.toBeInTheDocument();
    await later(1.5);
    // Node writes the half of the day in English, browsers in Korean.
    expect(warning()).toHaveTextContent(/(오후|PM) 2:30에 로그인이 끝나고/);
    expect(keepOn()).toBeVisible();
    expect(content()).toBeInTheDocument();
  });

  it("asks the server when the patient chooses to go on, and starts the idle limit anew", async () => {
    const calls = await open();
    await later(26);
    const before = sessionReads(calls);
    await press();
    await waitFor(() => expect(warning()).not.toBeInTheDocument());
    expect(sessionReads(calls)).toBe(before + 1);
    await later(24);
    expect(content()).toBeInTheDocument();
    expect(warning()).not.toBeInTheDocument();
    await later(7);
    expect(expired()).toBeVisible();
  });

  it("goes when another tab of the login did something", async () => {
    await open();
    await later(26);
    expect(warning()).toBeVisible();
    await fromAnotherTab({ type: "seen", login: "tok", at: Date.now() });
    expect(warning()).not.toBeInTheDocument();
  });

  it("stays and says so when going on did not reach the server", async () => {
    let down = false;
    await open((call) =>
      down && call.path === "/account/session" ? problem(503, "/problems/identity-unavailable") : undefined,
    );
    await later(26);
    down = true;
    await press();
    expect(await screen.findByText("연장하지 못했습니다. 다시 눌러 주세요.")).toBeVisible();
    expect(keepOn()).toBeVisible();
    down = false;
    await press();
    await waitFor(() => expect(warning()).not.toBeInTheDocument());
  });

  it("leaves the focus and the typed words alone", async () => {
    fakeFetch((call) => {
      if (call.path === "/account/session") return json(INFO);
      if (call.path === "/account/api-keys") return json([]);
      return undefined;
    });
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/keys"] })} />);
    const box = await screen.findByRole("textbox", { name: /이름/ });
    await userEvent.type(box, "적던 이름");
    await later(26);
    expect(warning()).toBeVisible();
    expect(box).toHaveFocus();
    expect(box).toHaveValue("적던 이름");
  });

  it("only warns before the maximum age, which nothing extends", async () => {
    await open(undefined, { ...INFO, expires_in_seconds: 20 * 60 });
    await later(14);
    expect(warning()).not.toBeInTheDocument();
    await later(1.5);
    expect(warning()).toHaveTextContent("연장할 수 없습니다");
    expect(keepOn()).not.toBeInTheDocument();
  });

  it("warns of the maximum age while a turn streams past the idle limit", async () => {
    await open(undefined, { ...INFO, expires_in_seconds: 40 * 60 });
    const release = holdExpiry();
    await later(31);
    expect(warning()).not.toBeInTheDocument();
    await later(5);
    expect(warning()).toHaveTextContent("연장할 수 없습니다");
    act(() => release());
  });

  it("has no axe violations", async () => {
    await open();
    await later(26);
    vi.useRealTimers();
    const found = await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(found.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });
});

const replaced = () => screen.queryByRole("heading", { name: "화면이 오래되었습니다" });
const notApproved = () => screen.queryByText("관리자 승인 후 이용할 수 있습니다.");

/** Presses delete on the listed session and confirms. */
async function remove() {
  await userEvent.click(screen.getByRole("button", { name: /삭제/ }));
  await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "삭제" }));
}

// A login made again (for a key, say) leaves the other tabs with a token that never works again.
describe("a login replaced by a newer one", () => {
  const forged = (call: Call) =>
    call.method === "GET" ? undefined : problem(403, "/problems/csrf");

  it.each([
    ["deleting a session", remove],
    ["starting one", () => userEvent.click(screen.getByRole("button", { name: "새 문진 시작" }))],
  ])("is learnt from %s: the screen is cleared and asks for a reload", async (_, act_) => {
    await open(forged);
    await act_();
    expect(await screen.findByRole("heading", { name: "화면이 오래되었습니다" })).toBeVisible();
    expect(content()).not.toBeInTheDocument();
    expect(screen.queryByText(/잠시 뒤에 다시/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "새로고침" }));
    expect(replaceLocation).toHaveBeenCalledWith("/");
    await act(delivery);
    expect(heard).toContainEqual({ type: "replaced", login: "tok" });
  });

  it("clears when another tab of the same login learnt it", async () => {
    await open();
    await fromAnotherTab({ type: "replaced", login: "an older one" });
    expect(content()).toBeInTheDocument();
    await fromAnotherTab({ type: "replaced", login: "tok" });
    expect(content()).not.toBeInTheDocument();
    expect(replaced()).toBeVisible();
  });

  it("is learnt when going on answers with another login's token", async () => {
    let newer = false;
    await open((call) =>
      newer && call.path === "/account/session" ? json({ ...INFO, csrf_token: "another" }) : undefined,
    );
    await later(26);
    newer = true;
    await press();
    expect(await screen.findByRole("heading", { name: "화면이 오래되었습니다" })).toBeVisible();
    expect(content()).not.toBeInTheDocument();
  });
});

// A second person logging in on a shared PC must not leave the first one's data in an older tab.
describe("a newer login loading in another tab", () => {
  it("a newer login clears an older tab", async () => {
    await open();
    await fromAnotherTab({ type: "login", login: "a newer one" });
    expect(content()).not.toBeInTheDocument();
    expect(replaced()).toBeVisible();
  });

  it("a not-approved newer login clears it too", async () => {
    await open();
    await fromAnotherTab({ type: "login", login: null });
    expect(content()).not.toBeInTheDocument();
    expect(replaced()).toBeVisible();
  });

  it("the same login loading again clears nothing", async () => {
    await open();
    await fromAnotherTab({ type: "login", login: "tok" });
    expect(content()).toBeInTheDocument();
    expect(replaced()).not.toBeInTheDocument();
  });

  it("ignores a login message without a string or null", async () => {
    await open();
    await fromAnotherTab({ type: "login", login: 5 });
    await fromAnotherTab({ type: "login" });
    expect(content()).toBeInTheDocument();
  });

  it("tells the other tabs which login it loaded", async () => {
    await open();
    await act(delivery);
    expect(heard).toContainEqual({ type: "login", login: "tok" });
  });

  it("tells the other tabs when its login is not approved", async () => {
    fakeFetch((call) =>
      call.path === "/account/session" ? problem(403, "/problems/not-approved") : undefined,
    );
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/"] })} />);
    await screen.findByText("관리자 승인 후 이용할 수 있습니다.");
    await act(delivery);
    expect(heard).toContainEqual({ type: "login", login: null });
  });
});

describe("an approval revoked in use", () => {
  it("clears the screen at the next request, like the end of the login, and tells the others", async () => {
    await open((call) => (call.method === "DELETE" ? problem(403, "/problems/not-approved") : undefined));
    await remove();
    expect(await screen.findByText("관리자 승인 후 이용할 수 있습니다.")).toBeVisible();
    expect(content()).not.toBeInTheDocument();
    expect(notApproved()).toBeVisible();
    await act(delivery);
    expect(heard).toContainEqual({ type: "expired", login: "tok" });
  });
});
