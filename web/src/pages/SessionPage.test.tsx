import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { StrictMode } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import indexHtml from "../../index.html?raw";
import baseCss from "../styles/base.css?raw";
import { SessionContext } from "../auth";
import { fakeServer, madeUpPage, message, SESSION, stubWidth, type SentTurn } from "../chat/testServer";
import type { QuestionnairePage, Suggestions } from "../api/types";
import { routes } from "../routes";
import { SessionPage } from "./SessionPage";

beforeEach(() => stubWidth(true));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

type Server = ReturnType<typeof fakeServer>;

function show({ strict = false } = {}) {
  const router = createMemoryRouter(
    [
      { path: "/sessions/:sessionId", element: <SessionPage /> },
      { path: "/", element: <p>목록 화면</p> },
    ],
    { initialEntries: [`/sessions/${SESSION}`] },
  );
  const app = (
    <SessionContext.Provider value={{ csrf: "tok", accountUrl: null }}>
      <RouterProvider router={router} />
    </SessionContext.Provider>
  );
  return { router, ...render(strict ? <StrictMode>{app}</StrictMode> : app) };
}

/** The screen, loaded. */
async function open(server: Server = fakeServer()) {
  const view = show();
  await screen.findByRole("region", { name: "대화 내용" });
  return { server, ...view };
}

const box = () => screen.getByRole("textbox", { name: "보낼 말" });
const sendButton = () => screen.getByRole("button", { name: "보내기" });
const log = () => screen.getByRole("region", { name: "대화 내용" });
/** What a screen reader reads of each bubble: the counselor's face and visible name are hidden from it. */
function heard(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll("[aria-hidden='true']").forEach((part) => part.remove());
  return copy.textContent ?? "";
}
const bubbles = () => within(log()).queryAllByRole("listitem").map(heard);
const announcer = () => screen.getByTestId("announcer");

async function turnNumber(server: Server, index: number): Promise<SentTurn> {
  await waitFor(() => expect(server.turns.length).toBeGreaterThan(index));
  return server.turns[index]!;
}

async function say(server: Server, words: string): Promise<SentTurn> {
  const before = server.turns.length;
  await userEvent.type(box(), `${words}{Enter}`);
  return turnNumber(server, before);
}

/** Lets the stream's bytes reach the screen. */
const settle = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 10)));

async function emit(step: () => void) {
  step();
  await settle();
}

describe("SessionPage: loading and the first turn", () => {
  it("reads the session, the messages and the form, and shows them side by side", async () => {
    const { server } = await open();
    expect(server.gets).toEqual(
      expect.arrayContaining([
        `/account/sessions/${SESSION}`,
        `/account/sessions/${SESSION}/messages`,
        `/account/sessions/${SESSION}/questionnaire`,
      ]),
    );
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(screen.getByRole("heading", { name: "Made-up form" })).toBeVisible();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
    expect(server.turns).toHaveLength(0);
  });

  it("test_first_turn_starts_once", async () => {
    const server = fakeServer({ messages: [] });
    show({ strict: true });
    const turn = await turnNumber(server, 0);
    await settle();
    expect(server.turns).toHaveLength(1);
    expect(turn.utterance).toBeNull();
    expect(turn.csrf).toBe("tok");
    await userEvent.type(box(), "말");
    expect(sendButton()).toBeDisabled();
    await emit(() => turn.done("처음 뵙겠습니다"));
    expect(bubbles()).toEqual(["상담원: 처음 뵙겠습니다"]);
    expect(sendButton()).toBeEnabled();
    expect(server.turns).toHaveLength(1);
  });

  it("offers to try the first turn again when it fails, and sends no words before it", async () => {
    const server = fakeServer({ messages: [] });
    await open(server);
    const first = await turnNumber(server, 0);
    await emit(() => first.error());
    expect(screen.getByRole("alert")).toHaveTextContent("다시 시도해 주세요");
    await userEvent.type(box(), "말{Enter}");
    expect(sendButton()).toBeDisabled();
    expect(server.turns).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect((await turnNumber(server, 1)).utterance).toBeNull();
  });

  it("reads again when the first turn is out of date: the greeting is already there", async () => {
    const server = fakeServer({ messages: [] });
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) => {
      // Another window gets the greeting just as this one asks for it.
      if (init?.method === "POST") server.messages = [message(1, null, "다른 창의 인사")];
      return answer(url, init);
    });
    show();
    await waitFor(() => expect(bubbles()).toEqual(["상담원: 다른 창의 인사"]));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(server.turns).toHaveLength(0);
  });

  it("says so when the session cannot be read", async () => {
    const server = fakeServer();
    server.down = true;
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("문진을 불러오지 못했습니다");
    expect(screen.getByRole("link", { name: "문진 목록으로" })).toHaveAttribute("href", "/");
  });
});

describe("SessionPage: a turn", () => {
  it("shows the patient's bubble at once and grows the counselor's per token", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    expect(turn.utterance).toBe("내 말");
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 내 말"]);
    expect(box()).toHaveValue("");

    await emit(() => turn.token("네, "));
    expect(bubbles().at(-1)).toBe("상담원: 네, ");
    await emit(() => turn.token("알겠습니다"));
    expect(bubbles().at(-1)).toBe("상담원: 네, 알겠습니다");
    await emit(() => turn.done("네, 알겠습니다"));
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 내 말", "상담원: 네, 알겠습니다"]);
  });

  it("shows that the turn waits in the queue, until the reply starts", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    expect(screen.queryByText("대기 중")).not.toBeInTheDocument();
    await emit(() => turn.waiting());
    expect(screen.getByText("대기 중")).toBeVisible();
    await emit(() => turn.token("답"));
    expect(screen.queryByText("대기 중")).not.toBeInTheDocument();
  });

  it("keeps send disabled until the turn ends", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    await userEvent.type(box(), "다음 말{Enter}");
    expect(sendButton()).toBeDisabled();
    await emit(() => turn.token("답"));
    expect(sendButton()).toBeDisabled();
    expect(server.turns).toHaveLength(1);
    await emit(() => turn.done("답"));
    expect(sendButton()).toBeEnabled();
    expect(box()).toHaveValue("다음 말");
  });

  it("test_double_enter_sends_once", async () => {
    const { server } = await open();
    await userEvent.type(box(), "말");
    await userEvent.keyboard("{Enter}{Enter}");
    await userEvent.dblClick(sendButton());
    await settle();
    expect(server.turns).toHaveLength(1);
  });

  it("sends once when two Enters land before the screen redraws", async () => {
    const { server } = await open();
    await userEvent.type(box(), "말");
    const enter = () =>
      box().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    act(() => {
      enter();
      enter();
    });
    await settle();
    expect(server.turns).toHaveLength(1);
  });

  it("reads the form again after a turn and marks the changed fields", async () => {
    const { server, container } = await open();
    expect(container.querySelectorAll("mark")).toHaveLength(0);
    const turn = await say(server, "말");
    const next = madeUpPage();
    next.items[1]!.fields[0]!.value = true;
    server.page = next;
    await emit(() => turn.done("답"));
    await waitFor(() => expect(container.querySelectorAll("mark")).toHaveLength(1));
    expect(server.gets.filter((url) => url.endsWith("/questionnaire"))).toHaveLength(2);

    const second = await say(server, "또");
    await emit(() => second.done("답"));
    await waitFor(() => expect(container.querySelectorAll("mark")).toHaveLength(0));
  });

  it("says when the form cannot be read again", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    server.down = true;
    await emit(() => turn.done("답"));
    expect(await screen.findByText("문진표를 새로 읽지 못했습니다.")).toBeVisible();
    server.down = false;
    await userEvent.click(screen.getByRole("button", { name: "문진표 다시 읽기" }));
    await waitFor(() => expect(screen.queryByText("문진표를 새로 읽지 못했습니다.")).not.toBeInTheDocument());
  });

  it("test_markup_in_a_token_shows_literally", async () => {
    const { server, container } = await open();
    const turn = await say(server, "<i>내 말</i>");
    await emit(() => turn.token("<img src=x onerror=alert(1)>"));
    expect(bubbles().slice(-2)).toEqual(["나: <i>내 말</i>", "상담원: <img src=x onerror=alert(1)>"]);
    expect(container.querySelector("img, i")).toBeNull();
    await emit(() => turn.done("<img src=x onerror=alert(1)>"));
    expect(container.querySelector("img, i")).toBeNull();
  });

  it("test_live_region_announces_after_done_only", async () => {
    const { server } = await open();
    expect(announcer()).toHaveAttribute("aria-live", "polite");
    expect(announcer()).toHaveTextContent("");
    const turn = await say(server, "말");
    await emit(() => turn.token("반쪽 "));
    expect(announcer().textContent).toBe("");
    const bubble = within(log()).getByText("반쪽", { exact: false });
    expect(bubble.closest('[aria-live], [role="status"], [role="alert"], [role="log"]')).toBeNull();
    await emit(() => turn.done("반쪽 답"));
    expect(announcer().textContent).toBe("반쪽 답");
    await say(server, "또");
    expect(announcer().textContent).toBe("");
  });

  it("aborts the stream when the screen is left", async () => {
    const { server, router } = await open();
    const turn = await say(server, "말");
    const reads = server.gets.length;
    expect(turn.signal?.aborted).toBe(false);
    await act(() => router.navigate("/"));
    await settle();
    expect(turn.signal?.aborted).toBe(true);
    // An abort is not a broken stream: nothing is read again.
    expect(server.gets).toHaveLength(reads);
  });

  it.each([
    [403, "/problems/csrf", "화면이 오래되었습니다"],
    [403, "/problems/not-approved", "문진"],
  ])("clears the conversation when a turn is refused with a %i %s", async (status, type, heading) => {
    const server = fakeServer();
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) =>
      url === "/account/session"
        ? new Response(
            JSON.stringify({ csrf_token: "tok", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 }),
          )
        : answer(url, init),
    );
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/sessions/${SESSION}`] })} />,
    );
    await screen.findByRole("region", { name: "대화 내용" });
    server.refuse = { status, type };
    await userEvent.type(box(), "비밀 이야기{Enter}");
    expect(await screen.findByRole("heading", { name: heading, level: 1 })).toBeVisible();
    await waitFor(() => expect(screen.queryByRole("textbox")).not.toBeInTheDocument());
    expect(screen.queryByText("비밀 이야기")).not.toBeInTheDocument();
    expect(screen.queryByText("첫 인사")).not.toBeInTheDocument();
  });

  it("aborts a running turn and clears the conversation when the login ends", async () => {
    const server = fakeServer();
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) =>
      url === "/account/session"
        ? new Response(
            JSON.stringify({ csrf_token: "tok", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 }),
          )
        : answer(url, init),
    );
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: [`/sessions/${SESSION}`] })} />,
    );
    await screen.findByRole("region", { name: "대화 내용" });
    server.refuse = { status: 401, type: "/problems/not-authenticated" };
    await userEvent.type(box(), "비밀 이야기{Enter}");
    expect(await screen.findByRole("heading", { name: "로그인이 끝났습니다" })).toBeVisible();
    expect(screen.queryByText("비밀 이야기")).not.toBeInTheDocument();
    expect(screen.queryByText("첫 인사")).not.toBeInTheDocument();
  });
});

describe("SessionPage: a failed turn", () => {
  it("test_error_event_restores_the_words", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    await emit(() => turn.token("쓰다 만"));
    await emit(() => turn.error({ retryable: true }));
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(box()).toHaveValue("내 말");
    expect(screen.getByRole("alert")).toHaveTextContent("답을 만들지 못했습니다. 다시 보내 주세요.");
    expect(announcer().textContent).toBe("");
    expect(sendButton()).toBeEnabled();
    await waitFor(() => expect(server.gets.filter((url) => url.endsWith("/questionnaire"))).toHaveLength(2));
    await userEvent.click(sendButton());
    expect((await turnNumber(server, 1)).utterance).toBe("내 말");
  });

  it("keeps what was typed meanwhile after the restored words", async () => {
    const { server } = await open();
    const turn = await say(server, "처음 말");
    await userEvent.type(box(), "덧붙임");
    await emit(() => turn.error());
    expect(box()).toHaveValue("처음 말\n덧붙임");
  });

  it("says the session stopped and offers a new one when it is aborted", async () => {
    const { server, router } = await open();
    const turn = await say(server, "말");
    server.status = "aborted";
    await emit(() => turn.error({ status: "aborted", retryable: false, failure_streak: 3 }));
    const end = screen.getByText(/문진이 중단되었습니다/);
    expect(end).toHaveAttribute("role", "status");
    expect(end).toHaveFocus();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "새 문진 시작" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/sessions/s2"));
    expect(server.created).toBe(1);
  });

  it("reads messages, session and form again when the stream breaks; unsaved words go back", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    await emit(() => turn.token("쓰다 만"));
    server.gets.length = 0;
    await emit(() => turn.cut());
    expect(server.gets.sort()).toEqual([
      `/account/sessions/${SESSION}`,
      `/account/sessions/${SESSION}/messages`,
      `/account/sessions/${SESSION}/questionnaire`,
    ]);
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(box()).toHaveValue("내 말");
    expect(screen.getByRole("alert")).toHaveTextContent("연결이 끊겨");
    expect(sendButton()).toBeEnabled();
  });

  it("shows the turn the server saved although the stream broke, and empties the box", async () => {
    const { server, container } = await open();
    const turn = await say(server, "내 말");
    server.messages = [...server.messages, message(2, "내 말", "저장된 답")];
    const next = madeUpPage();
    next.items[1]!.fields[0]!.value = true;
    server.page = next;
    await emit(() => turn.cut());
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 내 말", "상담원: 저장된 답"]);
    expect(box()).toHaveValue("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(announcer().textContent).toBe("저장된 답");
    expect(container.querySelectorAll("mark")).toHaveLength(1);
  });

  it("holds sending until it knows what was saved", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    server.down = true;
    await emit(() => turn.cut());
    expect(box()).toHaveValue("내 말");
    expect(sendButton()).toBeDisabled();
    server.down = false;
    server.messages = [...server.messages, message(2, "내 말", "저장된 답")];
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await waitFor(() => expect(bubbles().at(-1)).toBe("상담원: 저장된 답"));
    expect(box()).toHaveValue("");
    expect(screen.queryByRole("button", { name: "다시 확인" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  // The edited words would go as the answer to a question the patient has not seen.
  it("warns when a late check finds the turn saved and the words in the box were edited", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    server.down = true;
    await emit(() => turn.cut());
    await userEvent.type(box(), "이요");
    server.down = false;
    server.messages = [...server.messages, message(2, "내 말", "저장된 답")];
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await waitFor(() => expect(bubbles().at(-1)).toBe("상담원: 저장된 답"));
    expect(box()).toHaveValue("내 말이요");
    expect(screen.getByRole("alert")).toHaveTextContent("대화가 이미 더 진행되었습니다");
    expect(server.turns).toHaveLength(1);
    // Having seen it, the patient can send.
    await userEvent.type(box(), "{Enter}");
    expect((await turnNumber(server, 1)).afterSeq).toBe(2);
  });

  it("warns of words typed while a turn ran whose stream broke after saving it", async () => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    await userEvent.type(box(), "다음 말");
    server.messages = [...server.messages, message(2, "내 말", "저장된 답")];
    await emit(() => turn.cut());
    expect(box()).toHaveValue("다음 말");
    expect(screen.getByRole("alert")).toHaveTextContent("대화가 이미 더 진행되었습니다");
  });

  it.each([
    ["saved", [message(2, "내 말", "저장된 답")], "덧붙임"],
    ["not saved", [], "내 말\n덧붙임"],
  ])("does not put the words back twice after a late check (%s)", async (_, added, left) => {
    const { server } = await open();
    const turn = await say(server, "내 말");
    server.down = true;
    await emit(() => turn.cut());
    await userEvent.type(box(), "{Shift>}{Enter}{/Shift}덧붙임");
    server.down = false;
    server.messages = [...server.messages, ...added];
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "다시 확인" })).not.toBeInTheDocument());
    expect(box()).toHaveValue(left);
    expect(screen.getByRole("alert")).toHaveTextContent(
      added.length > 0 ? "대화가 이미 더 진행되었습니다" : "연결이 끊겨",
    );
  });

  it("says another window is busy and checks again on request", async () => {
    const { server } = await open();
    server.refuse = { status: 409, type: "/problems/session-busy" };
    await userEvent.type(box(), "내 말{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("다른 창에서 처리 중");
    expect(box()).toHaveValue("내 말");
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    server.messages = [...server.messages, message(2, "다른 창의 말", "그 답")];
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await waitFor(() => expect(bubbles().at(-1)).toBe("상담원: 그 답"));
    expect(box()).toHaveValue("내 말");
    expect(screen.getByRole("alert")).toHaveTextContent("대화가 이미 더 진행되었습니다");
  });

  it("sends the seq of the last message it has shown", async () => {
    const server = fakeServer({ messages: [] });
    await open(server);
    const first = await turnNumber(server, 0);
    expect(first.afterSeq).toBe(0);
    await emit(() => first.done("인사"));
    const second = await say(server, "말");
    expect(second.afterSeq).toBe(1);
    await emit(() => second.done("답"));
    expect((await say(server, "또")).afterSeq).toBe(2);
  });

  /** The stream breaks before the server has saved the turn: the words come back to the box. */
  async function breakBeforeSaving() {
    const { server } = await open();
    const turn = await say(server, "예");
    await emit(() => turn.cut());
    expect(box()).toHaveValue("예");
    const saveLate = () => {
      server.messages = [...server.messages, message(2, "예", "다음 질문")];
    };
    return { server, saveLate };
  }

  it("does not record the words again when the turn was saved after the re-reading", async () => {
    const { server, saveLate } = await breakBeforeSaving();
    saveLate();
    await userEvent.type(box(), "{Enter}");
    await waitFor(() => expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 예", "상담원: 다음 질문"]));
    expect(box()).toHaveValue("");
    expect(server.turns).toHaveLength(1);
    expect(server.messages).toHaveLength(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(announcer().textContent).toBe("다음 질문");
  });

  it("does not record them again after a busy answer and a check either", async () => {
    const { server, saveLate } = await breakBeforeSaving();
    server.refuse = { status: 409, type: "/problems/session-busy" };
    await userEvent.type(box(), "{Enter}");
    await screen.findByRole("button", { name: "다시 확인" });
    saveLate();
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await waitFor(() => expect(bubbles().at(-1)).toBe("상담원: 다음 질문"));
    expect(box()).toHaveValue("");
    await userEvent.type(box(), "{Enter}");
    await settle();
    expect(server.turns).toHaveLength(1);
  });

  it("keeps other words and says the conversation moved on", async () => {
    const { server } = await open();
    server.messages = [...server.messages, message(2, "다른 창의 말", "그 답")];
    await userEvent.type(box(), "내 말{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("대화가 이미 더 진행되었습니다");
    expect(bubbles().at(-1)).toBe("상담원: 그 답");
    expect(box()).toHaveValue("내 말");
    expect(server.turns).toHaveLength(0);
    // Having seen it, the patient can send.
    await userEvent.type(box(), "{Enter}");
    expect((await turnNumber(server, 0)).afterSeq).toBe(2);
  });

  it("reads the session again when it is no longer active", async () => {
    const { server } = await open();
    server.refuse = { status: 409, type: "/problems/session-not-active" };
    server.status = "ended";
    await userEvent.type(box(), "내 말{Enter}");
    expect(await screen.findByText("문진이 끝났습니다")).toBeVisible();
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
  });

  it("puts the words back when an ended-looking session turns out active", async () => {
    const { server } = await open();
    server.refuse = { status: 409, type: "/problems/session-not-active" };
    server.gets.length = 0;
    await userEvent.type(box(), "내 말{Enter}");
    await waitFor(() => expect(server.gets).toHaveLength(3));
    await settle();
    expect(box()).toHaveValue("내 말");
  });

  it("waits for Retry-After seconds after a 429", async () => {
    const { server } = await open();
    server.refuse = { status: 429, type: "/problems/rate-limited", retryAfter: 1 };
    await userEvent.type(box(), "내 말{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("1초 뒤에 다시 보내 주세요");
    expect(box()).toHaveValue("내 말");
    await userEvent.type(box(), "{Enter}");
    expect(sendButton()).toBeDisabled();
    expect(server.turns).toHaveLength(0);
    await waitFor(() => expect(sendButton()).toBeEnabled(), { timeout: 2000 });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [503, "/problems/identity-unavailable", "로그인 서비스에 연결할 수 없습니다"],
    [503, "/problems/no-questionnaire", "지금은 문진을 처리할 수 없습니다"],
    [422, "/problems/invalid-utterance", "보낼 수 없는 내용입니다"],
    [500, "about:blank", "보내지 못했습니다"],
  ])("explains a %i %s and keeps the words", async (status, type, text) => {
    const { server } = await open();
    server.refuse = { status, type };
    await userEvent.type(box(), "내 말{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(box()).toHaveValue("내 말");
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(sendButton()).toBeEnabled();
  });
});

describe("SessionPage: a session deleted in use", () => {
  const gone = () => screen.findByRole("heading", { name: "이 문진은 없습니다" });

  async function nothingLeft() {
    expect(await gone()).toHaveFocus();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByText("첫 인사")).not.toBeInTheDocument();
    expect(screen.queryByText("비밀 이야기")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Made-up form" })).not.toBeInTheDocument();
    expect(screen.queryByText(/다시 보내/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "문진 목록으로" })).toHaveAttribute("href", "/");
  }

  it("is told from the refused turn", async () => {
    const { server } = await open();
    server.deleted = true;
    await userEvent.type(box(), "비밀 이야기{Enter}");
    await nothingLeft();
  });

  it("is told from the reading after a broken stream", async () => {
    const { server } = await open();
    const turn = await say(server, "비밀 이야기");
    server.deleted = true;
    await emit(() => turn.cut());
    await nothingLeft();
  });

  it("is told from the form read after a turn", async () => {
    const { server } = await open();
    const turn = await say(server, "비밀 이야기");
    server.deleted = true;
    await emit(() => turn.error());
    await nothingLeft();
  });

  it("is told from a check the patient asked for", async () => {
    const { server } = await open();
    const turn = await say(server, "비밀 이야기");
    server.down = true;
    await emit(() => turn.cut());
    server.down = false;
    server.deleted = true;
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    await nothingLeft();
  });

  it("is told when the screen is opened", async () => {
    const server = fakeServer();
    server.deleted = true;
    show();
    expect(await gone()).toBeVisible();
    expect(screen.queryByText(/새로고침/)).not.toBeInTheDocument();
  });
});

describe("SessionPage: focus and the reading state", () => {
  it("returns to the box after sending with the button", async () => {
    const { server } = await open();
    await userEvent.type(box(), "말");
    await userEvent.click(sendButton());
    await turnNumber(server, 0);
    expect(box()).toHaveFocus();
  });

  it("returns to the box after trying the first turn again", async () => {
    const server = fakeServer({ messages: [] });
    await open(server);
    const first = await turnNumber(server, 0);
    await emit(() => first.error());
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(box()).toHaveFocus();
  });

  it("returns to the box after a check, and shows that it is reading until it has", async () => {
    const { server } = await open();
    server.refuse = { status: 409, type: "/problems/session-busy" };
    await userEvent.type(box(), "내 말{Enter}");
    await screen.findByRole("button", { name: "다시 확인" });
    expect(sendButton()).toBeEnabled();

    let release!: () => void;
    const held = new Promise<void>((resolve) => (release = resolve));
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) => {
      await held;
      return answer(url, init);
    });
    await userEvent.click(screen.getByRole("button", { name: "다시 확인" }));
    expect(box()).toHaveFocus();
    expect(sendButton()).toBeDisabled();
    expect(screen.getByRole("button", { name: "다시 확인" })).toBeDisabled();
    expect(screen.getByText("다시 읽는 중입니다.")).toBeVisible();

    await emit(release);
    await waitFor(() => expect(sendButton()).toBeEnabled());
    expect(screen.queryByText("다시 읽는 중입니다.")).not.toBeInTheDocument();
  });

  it("moves to the end message when it takes the box's place, in a region that was there before", async () => {
    const { server, container } = await open();
    const region = container.querySelector(".session-end")!;
    expect(region).toHaveAttribute("role", "status");
    expect(region).toBeEmptyDOMElement();
    const turn = await say(server, "말");
    await emit(() => turn.done("마칩니다", "ended"));
    expect(container.querySelector(".session-end")).toBe(region);
    expect(region).toHaveTextContent("문진이 끝났습니다");
    expect(region).toHaveFocus();
  });

  it("takes no focus when the session was over already", async () => {
    await open(fakeServer({ status: "ended" }));
    await settle();
    expect(document.body).toHaveFocus();
  });
});

describe("SessionPage: a session that is over", () => {
  it("replaces the box when the last turn ends the session", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    await emit(() => turn.done("마칩니다", "ended"));
    expect(screen.getByText("문진이 끝났습니다")).toBeVisible();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(bubbles().at(-1)).toBe("상담원: 마칩니다");
  });

  it.each([
    ["ended", "문진이 끝났습니다", false],
    ["aborted", "문진이 중단되었습니다", true],
    ["closed", "문진표가 바뀌어 닫힌 문진입니다", false],
  ] as const)("explains a %s session and shows the saved answers", async (status, text, offersNew) => {
    const server = fakeServer({ status, messages: [] });
    await open(server);
    expect(screen.getByText(text, { exact: false })).toBeVisible();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Made-up form" })).toBeVisible();
    expect(screen.getByRole("rowheader", { name: "Apple" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "새 문진 시작" }) !== null).toBe(offersNew);
    await settle();
    expect(server.turns).toHaveLength(0);
  });

  it("does not open a new session the patient has stopped waiting for", async () => {
    const server = fakeServer({ status: "aborted" });
    const { router } = await open(server);
    let answer!: (response: Response) => void;
    server.fetch.mockImplementationOnce(() => new Promise<Response>((resolve) => (answer = resolve)));
    await userEvent.click(screen.getByRole("button", { name: "새 문진 시작" }));
    await act(() => router.navigate("/"));
    await emit(() => answer(new Response(JSON.stringify({ id: "s2" }), { status: 201 })));
    expect(router.state.location.pathname).toBe("/");
  });

  it("says when a new session cannot be started", async () => {
    const server = fakeServer({ status: "aborted" });
    await open(server);
    server.fetch.mockResolvedValueOnce(new Response(null, { status: 500 }));
    await userEvent.click(screen.getByRole("button", { name: "새 문진 시작" }));
    expect(await screen.findByText(/새 문진을 시작하지 못했습니다/)).toHaveAttribute("role", "alert");
  });
});

describe("SessionPage: narrow screen", () => {
  beforeEach(() => stubWidth(false));

  const tab = (name: RegExp) => screen.getByRole("tab", { name });
  const panel = (container: HTMLElement, name: string) =>
    container.querySelector<HTMLElement>(`.session-panel--${name}`)!;

  it("shows tabs, keeps both panels mounted and hides the inactive one", async () => {
    const { container } = await open();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["대화", "문진표"]);
    expect(panel(container, "chat")).toBeVisible();
    expect(panel(container, "form")).not.toBeVisible();
    expect(within(panel(container, "form")).getByText("Made-up form")).toBeInTheDocument();
    await userEvent.click(tab(/문진표/));
    expect(panel(container, "form")).toBeVisible();
    expect(panel(container, "chat")).not.toBeVisible();
    expect(within(panel(container, "chat")).getByText("첫 인사")).toBeInTheDocument();
  });

  it("test_tab_change_keeps_the_stream", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    await userEvent.click(tab(/문진표/));
    await emit(() => turn.token("이어지는 "));
    expect(turn.signal?.aborted).toBe(false);
    await emit(() => turn.done("이어지는 답"));
    await userEvent.click(tab(/대화/));
    expect(bubbles().at(-1)).toBe("상담원: 이어지는 답");
    expect(server.turns).toHaveLength(1);
  });

  it("marks the conversation tab when a reply arrives while the form is shown", async () => {
    const { server } = await open();
    const turn = await say(server, "말");
    await userEvent.click(tab(/문진표/));
    expect(tab(/대화/)).not.toHaveTextContent("새 답");
    await emit(() => turn.done("답"));
    expect(tab(/대화/)).toHaveTextContent("새 답");
    await userEvent.click(tab(/대화/));
    expect(tab(/대화/)).not.toHaveTextContent("새 답");
    await userEvent.click(tab(/문진표/));
    expect(tab(/대화/)).not.toHaveTextContent("새 답");
  });

  it.each([
    ["a failed turn", (turn: SentTurn) => turn.error(), "알림"],
    ["a stopped session", (turn: SentTurn) => turn.error({ status: "aborted", retryable: false }), "알림"],
    ["an ending reply", (turn: SentTurn) => turn.done("마칩니다", "ended"), "새 답"],
  ])("marks the conversation tab for %s while the form is shown", async (_, happen, mark) => {
    const { server } = await open();
    const turn = await say(server, "말");
    await userEvent.click(tab(/문진표/));
    expect(tab(/대화/).textContent).toBe("대화");
    await emit(() => happen(turn));
    expect(tab(/대화/).textContent).toBe(`대화${mark}`);
    await userEvent.click(tab(/대화/));
    expect(tab(/대화/).textContent).toBe("대화");
    await userEvent.click(tab(/문진표/));
    expect(tab(/대화/).textContent).toBe("대화");
  });

  it("brings the current item into view when the form is opened, not while it is hidden", async () => {
    const original = Element.prototype.scrollIntoView;
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    try {
      await open();
      expect(scroll).not.toHaveBeenCalled();
      await userEvent.click(tab(/문진표/));
      expect(scroll).toHaveBeenCalledTimes(1);
    } finally {
      Element.prototype.scrollIntoView = original;
    }
  });

  describe("React Aria's style element, which the CSP would refuse", () => {
    // It adds one for pressable elements unless the page has its id already, and never under test.
    const ID = "react-aria-pressable-style";
    beforeEach(() => vi.stubEnv("NODE_ENV", "development"));
    // The test run itself puts the imported stylesheets on the page.
    const styles = () => [...document.querySelectorAll("style")];
    const squeeze = (css: string) => css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s+/g, " ").trim();

    async function useTabs() {
      await open();
      await userEvent.click(tab(/문진표/));
    }

    it("has its rules in our stylesheet", async () => {
      await useTabs();
      const injected = document.getElementById(ID)!;
      expect(injected.tagName).toBe("STYLE");
      const rules = /^@layer \{ (.*) \}$/.exec(squeeze(injected.textContent!))?.[1];
      expect(rules).toBeDefined();
      expect(squeeze(baseCss)).toContain(rules);
      injected.remove();
    });

    it("is not added to our page", async () => {
      const head = new DOMParser().parseFromString(indexHtml, "text/html").head;
      const marker = document.head.appendChild(head.querySelector(`#${ID}`)!.cloneNode());
      const before = styles();
      try {
        await useTabs();
        expect(styles()).toEqual(before);
      } finally {
        marker.parentNode?.removeChild(marker);
      }
    });
  });
});

/** The made-up page with these items open to a revisit, as the server marks them. */
function revisitPage(...ids: string[]): QuestionnairePage {
  const page = madeUpPage();
  for (const item of page.items) {
    if (!ids.includes(item.id)) continue;
    item.revisitable = true;
    item.revisit_utterance = `${item.text} 다시 답할게요`;
  }
  return page;
}

describe("SessionPage: revisiting an item", () => {
  const APPLE = "1번 Apple 다시 답하기";
  const toggle = (name = APPLE) => screen.getByRole("button", { name });
  const confirmation = () => screen.queryByRole("group", { name: /이 문항을 다시 답할까요/ });
  const posts = (server: Server) => server.fetch.mock.calls.filter(([, init]) => init?.method === "POST");
  const formReads = (server: Server) => server.gets.filter((url) => url.endsWith("/questionnaire")).length;

  async function revisit(server: Server, name = APPLE): Promise<SentTurn> {
    const before = server.turns.length;
    await userEvent.click(toggle(name));
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    return turnNumber(server, before);
  }

  it("test_click_alone_sends_nothing: opening and closing the confirmation sends no request", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    await userEvent.click(toggle());
    expect(confirmation()).toBeVisible();
    await settle();
    expect(posts(server)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "닫기" }));
    await userEvent.click(toggle());
    await userEvent.keyboard("{Escape}");
    await settle();
    expect(confirmation()).toBeNull();
    expect(posts(server)).toHaveLength(0);
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
  });

  it("sends one revisit with the last seq and shows it in the chat like a turn", async () => {
    const server = fakeServer({
      page: revisitPage("a1"),
      messages: [message(1, null, "첫 인사"), message(2, "내 말", "그 답")],
    });
    await open(server);
    const turn = await revisit(server);
    await settle();
    expect(posts(server)).toHaveLength(1);
    expect(posts(server)[0]![0]).toBe(`/account/sessions/${SESSION}/revisit`);
    expect(turn.itemId).toBe("a1");
    expect(turn.afterSeq).toBe(2);
    expect(turn.csrf).toBe("tok");
    expect(confirmation()).toBeNull();
    expect(bubbles().at(-1)).toBe("나: Apple 다시 답할게요");

    await emit(() => turn.token("Apple을 "));
    expect(bubbles().at(-1)).toBe("상담원: Apple을 ");
    expect(announcer().textContent).toBe("");
    const next = madeUpPage();
    next.current_item = "a1";
    server.page = next;
    await emit(() => turn.done("Apple을 다시 여쭐게요."));
    expect(bubbles().slice(-2)).toEqual(["나: Apple 다시 답할게요", "상담원: Apple을 다시 여쭐게요."]);
    expect(announcer().textContent).toBe("Apple을 다시 여쭐게요.");
    await waitFor(() => expect(formReads(server)).toBe(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: APPLE })).not.toBeInTheDocument());
    expect(box()).toHaveValue("");
  });

  it("leaves words being typed in the box", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    await userEvent.type(box(), "쓰던 말");
    const turn = await revisit(server);
    expect(box()).toHaveValue("쓰던 말");
    await emit(() => turn.done("다시 여쭐게요."));
    expect(box()).toHaveValue("쓰던 말");
  });

  it("moves the focus to the box, where the answer goes", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    await revisit(server);
    expect(box()).toHaveFocus();
  });

  it("is disabled while a turn runs, and while a revisit runs", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1", "c1") }));
    const turn = await say(server, "말");
    expect(toggle()).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(toggle());
    expect(confirmation()).toBeNull();
    await emit(() => turn.done("답"));
    expect(toggle()).not.toHaveAttribute("aria-disabled", "true");

    const first = await revisit(server);
    expect(toggle("3번 Length 다시 답하기")).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(toggle("3번 Length 다시 답하기"));
    expect(confirmation()).toBeNull();
    expect(sendButton()).toBeDisabled();
    await emit(() => first.done("다시 여쭐게요."));
    expect(server.turns).toHaveLength(2);
  });

  it("stops the confirmation button when a turn starts while it is open", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    await userEvent.click(toggle());
    await say(server, "말");
    const button = screen.getByRole("button", { name: "이 문항 다시 답하기" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(button);
    await settle();
    expect(server.turns).toHaveLength(1);
    expect(server.turns[0]!.itemId).toBeNull();
  });

  it("revisits an ended session, which is active again when the reply is done", async () => {
    const server = fakeServer({ status: "ended", page: revisitPage("a1") });
    await open(server);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    const turn = await revisit(server);
    expect(bubbles().at(-1)).toBe("나: Apple 다시 답할게요");
    await emit(() => turn.done("다시 여쭐게요.", "active"));
    expect(box()).toBeVisible();
    expect(screen.queryByText("문진이 끝났습니다")).not.toBeInTheDocument();
  });

  it("moves the focus to the box once an ended session is active again", async () => {
    const server = fakeServer({ status: "ended", page: revisitPage("a1") });
    await open(server);
    const turn = await revisit(server);
    expect(screen.queryByRole("textbox")).toBeNull();
    await emit(() => turn.done("다시 여쭐게요.", "active"));
    expect(box()).toHaveFocus();
  });

  it("leaves the focus where it is when the session was active all along", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    const turn = await revisit(server);
    toggle().focus();
    await emit(() => turn.done("다시 여쭐게요."));
    expect(box()).not.toHaveFocus();
  });

  it("says a failed revisit on an ended session can be tried again, and it stays ended", async () => {
    const server = fakeServer({ status: "ended", page: revisitPage("a1") });
    await open(server);
    const turn = await revisit(server);
    await emit(() => turn.error({ status: "ended", counted: false, retryable: true }));
    expect(screen.getByRole("alert")).toHaveTextContent("답을 만들지 못했습니다. 다시 시도해 주세요.");
    expect(screen.getByText("문진이 끝났습니다")).toBeVisible();
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    await waitFor(() => expect(formReads(server)).toBe(2));
    expect(toggle()).not.toHaveAttribute("aria-disabled", "true");
  });

  it.each(["aborted", "closed"] as const)("offers no revisit on a %s session", async (status) => {
    await open(fakeServer({ status, page: revisitPage("a1") }));
    expect(toggle()).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(toggle());
    expect(confirmation()).toBeNull();
  });

  it("does not put the phrase in the box when the revisit fails", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    const turn = await revisit(server);
    await emit(() => turn.token("쓰다 만"));
    await emit(() => turn.error());
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(box()).toHaveValue("");
    expect(screen.getByRole("alert")).toHaveTextContent("답을 만들지 못했습니다. 다시 시도해 주세요.");
    await waitFor(() => expect(formReads(server)).toBe(2));
  });

  it.each([
    ["/problems/item-not-revisitable", []],
    ["/problems/turn-out-of-date", [message(2, "다른 창의 말", "그 답")]],
  ])("reads the page again when the server answers %s", async (type, added) => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    // Another window moved the session on; this screen has not seen it.
    server.page = madeUpPage();
    server.messages = [...server.messages, ...added];
    server.refuse = { status: 409, type };
    server.gets.length = 0;
    await userEvent.click(toggle());
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    await waitFor(() => expect(server.gets).toHaveLength(3));
    await waitFor(() => expect(screen.queryByRole("button", { name: APPLE })).not.toBeInTheDocument());
    expect(bubbles()).toEqual(["상담원: 첫 인사", ...added.flatMap((m) => [`나: ${m.utterance}`, `상담원: ${m.reply}`])]);
    expect(box()).toHaveValue("");
    expect(screen.queryByText(/다시 보내/)).not.toBeInTheDocument();
    expect(server.turns).toHaveLength(0);
  });

  it("reads again when the stream breaks, and shows the revisit the server saved", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    const turn = await revisit(server);
    server.messages = [...server.messages, message(2, "Apple 다시 답할게요", "저장된 질문")];
    await emit(() => turn.cut());
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: Apple 다시 답할게요", "상담원: 저장된 질문"]);
    expect(box()).toHaveValue("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says to try again when a broken revisit was not saved, with nothing in the box", async () => {
    const server = fakeServer({ status: "ended", page: revisitPage("a1") });
    await open(server);
    const turn = await revisit(server);
    await emit(() => turn.cut());
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
    expect(screen.getByRole("alert")).toHaveTextContent("연결이 끊겨 답을 받지 못했습니다. 다시 시도해 주세요.");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("says another window is busy and leaves the box alone", async () => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    server.refuse = { status: 409, type: "/problems/session-busy" };
    await userEvent.click(toggle());
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("다른 창에서 처리 중");
    expect(box()).toHaveValue("");
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
  });

  it.each([
    [429, "/problems/rate-limited", "요청이 너무 많습니다. 잠시 뒤에 다시 시도해 주세요."],
    [503, "/problems/no-questionnaire", "지금은 문진을 처리할 수 없습니다. 잠시 뒤에 다시 시도해 주세요."],
    [422, "about:blank", "다시 답하기를 시작하지 못했습니다. 다시 시도해 주세요."],
    [500, "about:blank", "다시 답하기를 시작하지 못했습니다. 다시 시도해 주세요."],
  ])("explains a refused revisit (%i %s) without touching the box", async (status, type, text) => {
    const { server } = await open(fakeServer({ page: revisitPage("a1") }));
    server.refuse = { status, type };
    await userEvent.click(toggle());
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(box()).toHaveValue("");
    expect(bubbles()).toEqual(["상담원: 첫 인사"]);
  });

  it("shows the conversation tab on a narrow screen, with the focus in the box", async () => {
    stubWidth(false);
    const { server, container } = await open(fakeServer({ page: revisitPage("a1") }));
    await userEvent.click(screen.getByRole("tab", { name: /문진표/ }));
    const turn = await revisit(server);
    expect(container.querySelector(".session-panel--chat")).toBeVisible();
    expect(box()).toHaveFocus();
    await emit(() => turn.done("다시 여쭐게요."));
    expect(bubbles().at(-1)).toBe("상담원: 다시 여쭐게요.");
  });
});

describe("SessionPage: the progress strip", () => {
  const bar = () => screen.getByRole("progressbar", { name: "문진 진행" });
  const progressed = (done: number, total: number, ids: string[] = []) => {
    const page = revisitPage(...ids);
    page.progress = { done, total };
    return page;
  };

  it("shows the server's count and the status line above the conversation and the form", async () => {
    await open(fakeServer({ page: progressed(3, 14) }));
    expect(screen.getByText("3 / 14 항목")).toBeVisible();
    expect(bar()).toHaveAttribute("value", "3");
    expect(bar()).toHaveAttribute("max", "14");
    expect(screen.getByText("문진을 함께 작성하고 있어요")).toBeVisible();
    expect(bar().compareDocumentPosition(log())).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("moves with every reading of the form after a turn, down too, and says 완료 when the session ends", async () => {
    const server = fakeServer({ page: progressed(3, 14) });
    await open(server);
    const turn = await say(server, "말");
    server.page = progressed(5, 14);
    await emit(() => turn.done("답"));
    await waitFor(() => expect(bar()).toHaveAttribute("value", "5"));
    expect(screen.getByText("5 / 14 항목")).toBeVisible();

    // A child item turned off: both counts drop (the server's rule).
    const second = await say(server, "아니요");
    server.page = progressed(4, 12);
    await emit(() => second.done("답"));
    await waitFor(() => expect(screen.getByText("4 / 12 항목")).toBeVisible());

    const last = await say(server, "끝");
    server.page = progressed(12, 12);
    await emit(() => last.done("마칩니다", "ended"));
    await waitFor(() => expect(screen.getByText("완료")).toBeVisible());
    expect(bar()).toHaveAttribute("value", "12");
    expect(screen.getByText("답변 정리를 마쳤어요")).toBeVisible();
  });

  it("moves after a revisit too", async () => {
    const server = fakeServer({ page: progressed(6, 14, ["a1"]), status: "ended" });
    await open(server);
    expect(screen.getByText("완료")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "1번 Apple 다시 답하기" }));
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    const turn = await turnNumber(server, 0);
    server.page = progressed(5, 14);
    await emit(() => turn.done("Apple을 다시 여쭐게요.", "active"));
    await waitFor(() => expect(screen.getByText("5 / 14 항목")).toBeVisible());
    expect(screen.queryByText("완료")).not.toBeInTheDocument();
  });

  it("shows only the count, never 완료, when the session stops", async () => {
    const server = fakeServer({ page: progressed(3, 14) });
    await open(server);
    const turn = await say(server, "말");
    await emit(() => turn.error({ status: "aborted", retryable: false, failure_streak: 3 }));
    await waitFor(() => expect(screen.getByText("문진이 중단되었어요")).toBeVisible());
    expect(screen.getByText("3 / 14 항목")).toBeVisible();
    expect(screen.queryByText("완료")).not.toBeInTheDocument();
  });

  it("stands above the tabs on a narrow screen and stays in sight on either tab", async () => {
    stubWidth(false);
    await open(fakeServer({ page: progressed(3, 14) }));
    expect(bar().compareDocumentPosition(screen.getByRole("tablist"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(bar()).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: /문진표/ }));
    expect(bar()).toBeVisible();
    expect(screen.getByText("3 / 14 항목")).toBeVisible();
  });
});

describe("SessionPage: suggested answers", () => {
  const TEXTS = ["아니요, 없어요", "네, 있어요"];
  const chipGroup = () => screen.queryByRole("group", { name: "이렇게 답해 볼 수 있어요" });
  const chip = (name: string) => within(chipGroup()!).getByRole("button", { name });
  const chipTexts = () => within(chipGroup()!).getAllByRole("button").map((each) => each.textContent);
  const posts = (server: Server) => server.fetch.mock.calls.filter(([, init]) => init?.method === "POST");

  /** A server whose suggestions answer the made-up form's current item. */
  function suggesting(texts = TEXTS): Server {
    const server = fakeServer();
    server.suggestions = { item_id: madeUpPage().current_item, suggestions: texts };
    return server;
  }

  it("shows the asked item's suggestions as chips above the box", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    expect(chipTexts()).toEqual(TEXTS);
    expect(server.asked).toBe(1);
    // Above the box: the chips come first in the page's order.
    expect(chipGroup()!.compareDocumentPosition(box())).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("sends the pressed chip's words as the patient's turn, once for a double press", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    await userEvent.dblClick(chip("네, 있어요"));
    const turn = await turnNumber(server, 0);
    await settle();
    expect(posts(server)).toHaveLength(1);
    expect(turn.utterance).toBe("네, 있어요");
    expect(turn.afterSeq).toBe(1);
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 네, 있어요"]);
    expect(box()).toHaveValue("");
  });

  it("takes the focus to the box when a chip is pressed, where the next answer goes", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    chip("아니요, 없어요").focus();
    await userEvent.keyboard("{Enter}");
    expect((await turnNumber(server, 0)).utterance).toBe("아니요, 없어요");
    expect(box()).toHaveFocus();
  });

  it("sends once when two presses land before the screen redraws", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    const button = chip("네, 있어요");
    act(() => {
      button.click();
      button.click();
    });
    await settle();
    expect(server.turns).toHaveLength(1);
  });

  it("cannot be pressed while a turn waits, and works again when it is done", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    const turn = await say(server, "말");
    expect(chip("네, 있어요")).toHaveAttribute("aria-disabled", "true");
    expect(chip("네, 있어요")).toHaveAccessibleDescription("지금은 누를 수 없습니다.");
    await userEvent.click(chip("네, 있어요"));
    expect(server.turns).toHaveLength(1);
    server.suggestions = { item_id: madeUpPage().current_item, suggestions: ["다음 답"] };
    await emit(() => turn.done("답"));
    await waitFor(() => expect(chipTexts()).toEqual(["다음 답"]));
    expect(chip("다음 답")).not.toHaveAttribute("aria-disabled", "true");
    expect(server.asked).toBe(2);
  });

  it("cannot be pressed while the box holds words, and works again when it is empty", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    await userEvent.type(box(), "쓰던 말");
    expect(chip("네, 있어요")).toHaveAttribute("aria-disabled", "true");
    expect(chip("네, 있어요")).toHaveAccessibleDescription("입력칸을 비우면 누를 수 있습니다.");
    await userEvent.click(chip("네, 있어요"));
    await settle();
    expect(server.turns).toHaveLength(0);
    expect(box()).toHaveValue("쓰던 말");
    await userEvent.clear(box());
    expect(chip("네, 있어요")).not.toHaveAttribute("aria-disabled", "true");
    await userEvent.click(chip("네, 있어요"));
    expect((await turnNumber(server, 0)).utterance).toBe("네, 있어요");
  });

  it("hides the chips of the item just answered until the next item's come", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    const turn = await say(server, "말");
    server.suggestions = "hang";
    await emit(() => turn.done("답"));
    await waitFor(() => expect(server.asked).toBe(2));
    expect(chipGroup()).toBeNull();
  });

  it("never shows an answer asked before a turn once the turn is saved, even if the form is not read again", async () => {
    const server = fakeServer();
    let answer!: (value: Suggestions) => void;
    server.suggestions = new Promise<Suggestions>((resolve) => (answer = resolve));
    await open(server);
    await waitFor(() => expect(server.asked).toBe(1));
    const turn = await say(server, "말");
    server.down = true;
    await emit(() => turn.done("답"));
    expect(await screen.findByText("문진표를 새로 읽지 못했습니다.")).toBeVisible();
    await act(async () => answer({ item_id: madeUpPage().current_item, suggestions: TEXTS }));
    await settle();
    expect(chipGroup()).toBeNull();
  });

  it("puts the focus in the box when the chips go away under it", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    const turn = await say(server, "말");
    // A waiting chip keeps its focus, so that its reason can be heard.
    chip("네, 있어요").focus();
    server.suggestions = "hang";
    await emit(() => turn.done("답"));
    expect(chipGroup()).toBeNull();
    expect(box()).toHaveFocus();
  });

  it("leaves the focus alone when the chips go away while it is elsewhere", async () => {
    const { server } = await open(suggesting());
    await waitFor(() => expect(chipGroup()).not.toBeNull());
    chip("네, 있어요").focus();
    const turn = await say(server, "말");
    log().focus();
    server.suggestions = "hang";
    await emit(() => turn.done("답"));
    expect(chipGroup()).toBeNull();
    expect(log()).toHaveFocus();
  });

  it("shows no chips for another item than the one asked", async () => {
    const server = fakeServer();
    server.suggestions = { item_id: "a1", suggestions: TEXTS };
    await open(server);
    await waitFor(() => expect(server.asked).toBe(1));
    await settle();
    expect(chipGroup()).toBeNull();
  });

  it("draws nothing for an empty list", async () => {
    const { server } = await open();
    await waitFor(() => expect(server.asked).toBe(1));
    await settle();
    expect(chipGroup()).toBeNull();
  });

  it.each(["fail", "hang"] as const)("leaves the chat working when the suggestions %s", async (way) => {
    const server = fakeServer();
    server.suggestions = way;
    await open(server);
    await waitFor(() => expect(server.asked).toBe(1));
    await settle();
    expect(chipGroup()).toBeNull();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    const turn = await say(server, "말");
    await emit(() => turn.done("답"));
    expect(bubbles()).toEqual(["상담원: 첫 인사", "나: 말", "상담원: 답"]);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(sendButton()).toBeDisabled();
    await userEvent.type(box(), "또");
    expect(sendButton()).toBeEnabled();
  });

  it("asks for none on a session that takes no answers", async () => {
    const server = suggesting();
    server.status = "ended";
    await open(server);
    await settle();
    expect(server.asked).toBe(0);
    expect(chipGroup()).toBeNull();
  });
});

describe("SessionPage: accessibility", () => {
  async function violations(container: HTMLElement) {
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    return result.violations.map((v) => `${v.id}: ${v.help}`);
  }

  it.each([true, false])("has no axe violations while an item is revisited (wide: %s)", async (wide) => {
    stubWidth(wide);
    const { server, container } = await open(fakeServer({ page: revisitPage("a1", "c1") }));
    if (!wide) await userEvent.click(screen.getByRole("tab", { name: /문진표/ }));
    await userEvent.click(screen.getByRole("button", { name: "1번 Apple 다시 답하기" }));
    expect(await violations(container)).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "이 문항 다시 답하기" }));
    const turn = await turnNumber(server, 0);
    await emit(() => turn.token("답"));
    expect(await violations(container)).toEqual([]);
  });

  it.each([true, false])("has no axe violations (wide: %s)", async (wide) => {
    stubWidth(wide);
    const { server, container } = await open();
    const turn = await say(server, "말");
    await emit(() => turn.token("답"));
    expect(await violations(container)).toEqual([]);
    await emit(() => turn.error());
    expect(await violations(container)).toEqual([]);
  });

  it("has no axe violations with the suggested answers showing, pressable or not", async () => {
    const server = fakeServer();
    server.suggestions = { item_id: madeUpPage().current_item, suggestions: ["아니요, 없어요", "네, 있어요"] };
    const { container } = await open(server);
    await screen.findByRole("group", { name: "이렇게 답해 볼 수 있어요" });
    expect(await violations(container)).toEqual([]);
    await userEvent.type(box(), "말");
    expect(await violations(container)).toEqual([]);
  });
});
