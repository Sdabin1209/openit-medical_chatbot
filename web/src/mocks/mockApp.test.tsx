/**
 * The whole app on the fake API: the same handlers the browser's service worker runs, here through
 * MSW's Node side, with the real routes.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setupServer } from "msw/node";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { stubWidth } from "../chat/testServer";
import { routes } from "../routes";
import { SESSION } from "../testData";
import { handlers, onUnhandledFrame } from "./handlers";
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

  it("reports a route it does not answer as an error, and the request fails", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    await expect(fetch("/account/nope")).rejects.toThrow();
    expect(error).toHaveBeenCalled();
    expect(error.mock.calls.flat().join(" ")).toContain("/account/nope");
  });
});
