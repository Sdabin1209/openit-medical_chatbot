/**
 * The whole app on the fake API: the same handlers the browser's service worker runs, here through
 * MSW's Node side, with the real routes.
 */
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { stubWidth } from "../chat/testServer";
import { routes } from "../routes";
import { SESSION } from "../testData";
import { handlers, isPageLoad, onUnhandledFrame, pageLoads } from "./handlers";
import { scenarios } from "./scenarios";
import { loadState, resetState, saveState } from "./store";

const server = setupServer(...handlers);
/** Every request the app made, as `METHOD path`. */
let requests: string[] = [];
server.events.on("request:start", ({ request }) => {
  requests.push(`${request.method} ${new URL(request.url).pathname}`);
});

beforeAll(() => server.listen({ onUnhandledFrame }));
afterAll(() => server.close());
beforeEach(() => {
  requests = [];
  resetState();
  stubWidth(true);
});
afterEach(() => vi.unstubAllGlobals());

function open(scenario: string, path: string) {
  saveState(scenarios[scenario]!.seed());
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

const log = () => screen.getByRole("region", { name: "대화 내용" });
const bubbles = () => within(log()).queryAllByRole("listitem").map((item) => item.textContent ?? "");
const dots = () => document.querySelector(".typing");

describe("mock mode: the scenarios", () => {
  it("logged-out: shows the welcome page and its login link", async () => {
    open("logged-out", "/");
    const link = await screen.findByRole("link", { name: "로그인" });
    expect(link).toHaveAttribute("href", "/auth/login?next=%2F");
  });

  it("active: shows the conversation and the form", async () => {
    open("active", `/sessions/${SESSION}`);
    await screen.findByRole("region", { name: "대화 내용" });
    expect(bubbles().length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Made-up form" })).toBeVisible();
  });

  it("active: suggests answers to the asked item, and a chip sends its words", async () => {
    open("active", `/sessions/${SESSION}`);
    const group = await screen.findByRole("group", { name: "이렇게 답해 볼 수 있어요" });
    const chips = within(group).getAllByRole("button");
    expect(chips.length).toBeGreaterThan(1);
    const words = chips[0]!.textContent!;
    expect(requests).toContain(`GET /account/sessions/${SESSION}/suggestions`);
    await userEvent.click(chips[0]!);
    await waitFor(() => expect(saved().at(-1)!.utterance).toBe(words), { timeout: 5000 });
  });

  it("ended: suggests nothing for a session that takes no answers", async () => {
    saveState(scenarios.ended!.seed());
    const response = await fetch(`/account/sessions/${SESSION}/suggestions`);
    expect(await response.json()).toEqual({ item_id: null, suggestions: [] });
  });

  it("active: a message streams a reply, the dots go, and the form is read again", async () => {
    open("active", `/sessions/${SESSION}`);
    await screen.findByRole("region", { name: "대화 내용" });
    const before = bubbles().length;
    const progressBefore = screen.getByRole("progressbar", { name: "문진 진행" }).getAttribute("aria-valuetext");
    requests = [];
    // What the counselor's last bubble said along the way.
    const seen: string[] = [];
    const watch = new MutationObserver(() => seen.push(bubbles().at(-1) ?? ""));
    watch.observe(log(), { subtree: true, childList: true, characterData: true });

    await userEvent.type(screen.getByRole("textbox", { name: "보낼 말" }), "네, 괜찮아요{Enter}");

    const savedTurn = () => loadState().sessions.find((s) => s.summary.id === SESSION)!.messages.at(-1)!;
    await waitFor(() => expect(savedTurn().utterance).toBe("네, 괜찮아요"), { timeout: 5000 });
    const { reply } = savedTurn();
    await waitFor(() => expect(bubbles()).toHaveLength(before + 2));
    watch.disconnect();
    expect(bubbles().at(-2)).toContain("네, 괜찮아요");
    expect(bubbles().at(-1)).toContain(reply);
    expect(dots()).toBeNull();
    // The reply came in pieces: the bubble showed a part of it first.
    const counselor = bubbles().at(-1)!.replace(reply, "");
    const parts = seen.map((text) => text.replace(counselor, "")).filter((text) => text !== "" && text !== reply);
    expect(parts.some((text) => reply.startsWith(text))).toBe(true);
    // After `done` the form is read again, and shows what the fake server now holds.
    await waitFor(() => expect(requests).toContain(`GET /account/sessions/${SESSION}/questionnaire`));
    await waitFor(() =>
      expect(screen.getByRole("progressbar", { name: "문진 진행" })).not.toHaveAttribute("aria-valuetext", progressBefore!),
    );
  });
});

const IDS = [
  "logged-out",
  "not-approved",
  "login-service-down",
  "empty",
  "active",
  "ended",
  "aborted",
  "failed-turn",
  "queued",
  "revisit",
  "expiring",
  "expired",
];

const saved = () => loadState().sessions.find((s) => s.summary.id === SESSION)!.messages;

async function send(words: string) {
  await userEvent.type(screen.getByRole("textbox", { name: "보낼 말" }), `${words}{Enter}`);
}

describe("mock mode: every situation of the picker shows its screen", () => {
  it("has the situations the spec lists, each with a label", () => {
    expect(Object.keys(scenarios)).toEqual(IDS);
    for (const id of IDS) expect(scenarios[id]!.label).not.toBe("");
    expect(new Set(IDS.map((id) => scenarios[id]!.label)).size).toBe(IDS.length);
  });

  it("not-approved: says approval is awaited", async () => {
    open("not-approved", "/");
    expect(await screen.findByText("관리자 승인 후 이용할 수 있습니다.")).toBeVisible();
  });

  it("login-service-down: says the login service cannot be reached", async () => {
    open("login-service-down", "/");
    expect(await screen.findByRole("alert")).toHaveTextContent("로그인 서비스에 연결할 수 없습니다.");
  });

  it("empty: the start screen with no sessions", async () => {
    open("empty", "/");
    expect(await screen.findByText("아직 문진이 없습니다.")).toBeVisible();
    expect(screen.getByRole("heading", { name: "건강 문진 도우미" })).toBeVisible();
    expect(screen.getByRole("button", { name: "새 문진 시작" })).toBeVisible();
  });

  it("ended: the list offers the ended session's conversation", async () => {
    open("ended", "/");
    expect(await screen.findByRole("link", { name: /^대화 보기/ })).toHaveAttribute("href", `/sessions/${SESSION}`);
    expect(screen.queryByRole("link", { name: /^이어 하기/ })).toBeNull();
  });

  it("aborted: the session's status line says it stopped", async () => {
    open("aborted", `/sessions/${SESSION}`);
    expect(await screen.findByText("문진이 중단되었어요")).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "보낼 말" })).toBeNull();
  });

  it("failed-turn: the error strip after sending, the words back in the box, nothing saved", async () => {
    open("failed-turn", `/sessions/${SESSION}`);
    await screen.findByRole("region", { name: "대화 내용" });
    const before = saved().length;
    await send("네, 괜찮아요");
    expect(await screen.findByRole("alert", {}, { timeout: 5000 })).toHaveTextContent("답을 만들지 못했습니다. 다시 보내 주세요.");
    expect(screen.getByRole("textbox", { name: "보낼 말" })).toHaveValue("네, 괜찮아요");
    expect(saved()).toHaveLength(before);
  });

  it("queued: the waiting notice comes before the reply, then the reply", async () => {
    open("queued", `/sessions/${SESSION}`);
    await screen.findByRole("region", { name: "대화 내용" });
    const before = bubbles().length;
    await send("네, 괜찮아요");
    expect(await screen.findByText("대기 중")).toBeVisible();
    // Only the patient's words so far: no part of the reply has come.
    expect(bubbles()).toHaveLength(before + 1);
    await waitFor(() => expect(saved().at(-1)!.utterance).toBe("네, 괜찮아요"), { timeout: 8000 });
    await waitFor(() => expect(bubbles()).toHaveLength(before + 2));
    expect(bubbles().at(-1)).toContain(saved().at(-1)!.reply);
    expect(screen.queryByText("대기 중")).toBeNull();
  }, 15_000);

  it("revisit: the confirm box, then the counselor asks the item again in a stream", async () => {
    open("revisit", `/sessions/${SESSION}`);
    await screen.findByRole("region", { name: "대화 내용" });
    const before = bubbles().length;
    const doneBefore = loadState().sessions[0]!.page.progress.done;
    const seen: string[] = [];
    const watch = new MutationObserver(() => seen.push(bubbles().at(-1) ?? ""));
    watch.observe(log(), { subtree: true, childList: true, characterData: true });

    await userEvent.click(screen.getByRole("button", { name: "1번 Apple 다시 답하기" }));
    expect(screen.getByRole("group", { name: /이 문항을 다시 답할까요/ })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));

    await waitFor(() => expect(saved()).toHaveLength(4), { timeout: 5000 });
    await waitFor(() => expect(bubbles()).toHaveLength(before + 2));
    watch.disconnect();
    // A revisit is no new item answered: the progress stays.
    expect(loadState().sessions[0]!.page.progress.done).toBe(doneBefore);
    const { utterance, reply } = saved().at(-1)!;
    expect(bubbles().at(-2)).toContain(utterance);
    expect(reply).toContain("Apple");
    expect(bubbles().at(-1)).toContain(reply);
    // In pieces: the bubble held a part of the reply first.
    const label = bubbles().at(-1)!.replace(reply, "");
    expect(seen.map((text) => text.replace(label, "")).some((text) => text !== "" && text !== reply && reply.startsWith(text))).toBe(true);
  });

  it("expiring: the warning that the login is about to end, which can be extended", async () => {
    open("expiring", "/");
    await screen.findByText("문진 목록", { selector: "h2" });
    const alert = await screen.findByText(/에 로그인이 끝나고/, {}, { timeout: 8000 });
    expect(alert).toHaveTextContent("계속 이용");
    expect(screen.getByRole("button", { name: "계속 이용" })).toBeVisible();
  }, 15_000);

  it("expired: the login ends, and the fake server refuses the next request", async () => {
    open("expired", "/");
    expect(await screen.findByRole("heading", { name: "로그인이 끝났습니다" }, { timeout: 8000 })).toBeVisible();
    expect((await fetch("/account/sessions")).status).toBe(401);
    expect(loadState().account).toBe("out");
  }, 15_000);
});

describe("mock mode: the fake data lasts", () => {
  it("keeps a session made and a session deleted across a reload", async () => {
    open("empty", "/");
    await userEvent.click(await screen.findByRole("button", { name: "새 문진 시작" }));
    await screen.findByRole("region", { name: "대화 내용" });
    // The greeting is saved before the screen goes.
    await waitFor(() => expect(loadState().sessions[0]?.messages).toHaveLength(1), { timeout: 5000 });
    cleanup();

    // A reload: a new app, with only the stored state.
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/"] })} />);
    expect(await screen.findByRole("link", { name: /^이어 하기/ })).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: /^삭제/ }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "삭제" }));
    expect(await screen.findByText("아직 문진이 없습니다.")).toBeVisible();
    cleanup();

    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/"] })} />);
    expect(await screen.findByText("아직 문진이 없습니다.")).toBeVisible();
    expect(loadState().sessions).toEqual([]);
    expect(loadState().scenario).toBe("empty");
  });
});

describe("mock mode: the fake API itself", () => {
  it("sends a turn's reply as more than one token, in more than one read, and ends with done", async () => {
    saveState(scenarios.active!.seed());
    const after = loadState().sessions.find((s) => s.summary.id === SESSION)!.messages.at(-1)!.seq;
    const response = await fetch(`/account/sessions/${SESSION}/turns`, {
      method: "POST",
      headers: { "content-type": "application/json", "X-CSRF-Token": loadState().csrf },
      body: JSON.stringify({ utterance: "네", after_seq: after }),
    });
    expect(response.headers.get("content-type")).toContain("text/event-stream");
    const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
    const reads: string[] = [];
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      reads.push(value);
    }
    const frames = reads.join("").split("\n\n").filter((frame) => frame !== "");
    const names = frames.map((frame) => /^event: (\w+)$/m.exec(frame)?.[1]);
    expect(names.filter((name) => name === "token").length).toBeGreaterThan(1);
    expect(names.at(-1)).toBe("done");
    expect(reads.length).toBeGreaterThan(1);
    const done = JSON.parse(/^data: (.*)$/m.exec(frames.at(-1)!)![1]!) as { reply: string; status: string };
    const tokens = frames
      .filter((frame) => frame.startsWith("event: token"))
      .map((frame) => (JSON.parse(/^data: (.*)$/m.exec(frame)![1]!) as { text: string }).text);
    expect(tokens.join("")).toBe(done.reply);
    expect(done.status).toBe("active");
  });

  // The browser's worker runs `pageLoads` first: it must take page loads only, or every GET the
  // fake API does not know would go to the dev server (index.html) without a word.
  it("with the browser's page loads first: still reports a GET it does not answer", async () => {
    server.use(pageLoads);
    try {
      const error = vi.spyOn(console, "error").mockImplementation(() => {});
      await expect(fetch("/account/nope")).rejects.toThrow();
      expect(error.mock.calls.flat().join(" ")).toContain("/account/nope");
    } finally {
      server.resetHandlers();
    }
  });

  it("takes page loads alone through to the dev server", () => {
    const at = "http://localhost/sessions/s1";
    const page = new Request(at, { headers: { accept: "text/html,application/xhtml+xml" } });
    const call = new Request(at, { headers: { accept: "application/json" } });
    expect(isPageLoad(page)).toBe(true);
    expect(isPageLoad(call)).toBe(false);
    expect(isPageLoad(new Request(at))).toBe(false);
  });

  it("reports a route it does not answer as an error, and the request fails", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    await expect(fetch("/account/nope")).rejects.toThrow();
    expect(error).toHaveBeenCalled();
    expect(error.mock.calls.flat().join(" ")).toContain("/account/nope");
  });
});
