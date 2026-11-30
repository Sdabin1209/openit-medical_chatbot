import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionContext } from "../auth";
import { fakeFetch, json, summary, type Call } from "./accountServer";
import { SessionsPage } from "./SessionsPage";

afterEach(() => vi.unstubAllGlobals());

function show(list: ReturnType<typeof summary>[], extra?: (call: Call) => Response | undefined) {
  const calls = fakeFetch((call) => {
    const own = extra?.(call);
    if (own) return own;
    if (call.method === "GET" && call.path === "/account/sessions") return json(list);
    return undefined;
  });
  const router = createMemoryRouter(
    [
      { path: "/", element: <SessionsPage /> },
      { path: "/sessions/:id", element: <p>문진 화면</p> },
    ],
    { initialEntries: ["/"] },
  );
  const view = render(
    <SessionContext.Provider value={{ csrf: "tok", accountUrl: null }}>
      <RouterProvider router={router} />
    </SessionContext.Provider>,
  );
  return { calls, router, ...view };
}

const rows = () => screen.getAllByRole("listitem");

describe("SessionsPage", () => {
  it("lists a session with its time in Korean time, status, form name and version, and last reply", async () => {
    show([summary("a")]);
    const row = (await screen.findAllByRole("listitem"))[0]!;
    expect(row.querySelector("time")).toHaveTextContent(/2026\. 11\. 30\./);
    expect(within(row).getByText("진행 중")).toBeVisible();
    expect(within(row).getByText(/Made-up form/)).toBeVisible();
    expect(within(row).getByText(/v7/)).toBeVisible();
    expect(within(row).getByText("Last words")).toBeVisible();
  });

  it("encodes the session ID into its links and into the screen a new session opens", async () => {
    const odd = "a b?c#d";
    const { router } = show([summary(odd)], (call) =>
      call.method === "POST" ? json(summary(odd), 201) : undefined,
    );
    const row = (await screen.findAllByRole("listitem"))[0]!;
    const encoded = "/sessions/a%20b%3Fc%23d";
    expect(within(row).getByRole("link", { name: /이어 하기/ })).toHaveAttribute("href", encoded);
    expect(within(row).getByRole("link", { name: /문진표 보기/ })).toHaveAttribute("href", `${encoded}/form`);
    await userEvent.click(screen.getByRole("button", { name: "새 문진 시작" }));
    await waitFor(() => expect(router.state.location.pathname).toBe(encoded));
    expect(router.state.location.search).toBe("");
  });

  it("offers to continue and to view the form on an active row, the conversation too on an ended one, only the form on the others", async () => {
    show([summary("a"), summary("b", { status: "ended" }), summary("c", { status: "aborted" }), summary("d", { status: "closed" })]);
    await screen.findAllByRole("listitem");
    const [active, ended, aborted, closed] = rows();
    expect(within(active!).getByRole("link", { name: /이어 하기/ })).toHaveAttribute("href", "/sessions/a");
    expect(within(active!).getByRole("link", { name: /문진표 보기/ })).toHaveAttribute("href", "/sessions/a/form");
    expect(within(active!).queryByRole("link", { name: /대화 보기/ })).not.toBeInTheDocument();
    // The list cannot tell whether an item can still be answered again; the result page can (Q97).
    const conversation = within(ended!).getByRole("link", { name: /대화 보기/ });
    expect(conversation).toHaveAttribute("href", "/sessions/b");
    expect(conversation).toHaveAccessibleName(/^대화 보기 ?\(/);
    expect(conversation).not.toHaveTextContent(/다시 답하기/);
    for (const row of [aborted, closed]) {
      expect(within(row!).queryByRole("link", { name: /대화 보기/ })).not.toBeInTheDocument();
    }
    for (const [row, id, word] of [[ended, "b", "끝남"], [aborted, "c", "중단"], [closed, "d", "닫힘"]] as const) {
      expect(within(row!).getByText(word)).toBeVisible();
      expect(within(row!).queryByRole("link", { name: /이어 하기/ })).not.toBeInTheDocument();
      expect(within(row!).getByRole("link", { name: /문진표 보기/ })).toHaveAttribute("href", `/sessions/${id}/form`);
      expect(within(row!).getByRole("button", { name: /삭제/ })).toBeVisible();
    }
  });

  it("opens on the start screen: the counselor, the product's title, what it does, the start button", async () => {
    show([summary("a")]);
    await screen.findAllByRole("listitem");
    const title = screen.getByRole("heading", { level: 1, name: "건강 문진 도우미" });
    const start = title.closest(".start")!;
    expect(start).not.toBeNull();
    expect(start.querySelector("svg.bot-icon")).toHaveAttribute("aria-hidden", "true");
    expect(within(start as HTMLElement).getByText(/AI와 대화하며 건강 문진을 작성해요/)).toBeVisible();
    // Which topics a questionnaire asks about is the questionnaire data's to say, not the screen's.
    expect(document.body).not.toHaveTextContent("생활 습관");
    expect(within(start as HTMLElement).getByRole("button", { name: "새 문진 시작" })).toBeVisible();
    expect(screen.getByText("문진을 시작할 준비가 되었어요")).toBeVisible();
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("lists the earlier sessions below the start screen, under their own heading", async () => {
    show([summary("a")]);
    await screen.findAllByRole("listitem");
    const headings = screen.getAllByRole("heading").map((h) => [h.tagName, h.textContent]);
    expect(headings).toEqual([
      ["H1", "건강 문진 도우미"],
      ["H2", "문진 목록"],
    ]);
    const list = screen.getByRole("list");
    expect(screen.getByRole("heading", { name: "문진 목록" }).compareDocumentPosition(list)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("says so when there is nothing, and when the list cannot be read", async () => {
    show([]);
    expect(await screen.findByText(/아직 문진이 없습니다/)).toBeVisible();
    expect(screen.getByRole("button", { name: "새 문진 시작" })).toBeVisible();
  });

  it("says so when the list cannot be read", async () => {
    show([], (call) => (call.method === "GET" ? new Response("x", { status: 500 }) : undefined));
    expect(await screen.findByRole("alert")).toBeVisible();
  });

  it("deletes only after the confirmation, with the CSRF token, and keeps the others", async () => {
    const { calls } = show([summary("a"), summary("b")]);
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    const dialog = await screen.findByRole("dialog");
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "삭제" }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    const sent = calls.find((c) => c.method === "DELETE")!;
    expect(sent.path).toBe("/account/sessions/a");
    expect(sent.csrf).toBe("tok");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("keeps the row and returns focus to its delete button when the confirmation is cancelled", async () => {
    const { calls } = show([summary("a")]);
    await screen.findAllByRole("listitem");
    const button = within(rows()[0]!).getByRole("button", { name: /삭제/ });
    await userEvent.click(button);
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "취소" }));
    expect(rows()).toHaveLength(1);
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    expect(button).toHaveFocus();
  });

  it("moves focus to the list heading when a deleted row takes its button away", async () => {
    show([summary("a"), summary("b")]);
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "삭제" }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(screen.getByRole("heading", { name: "문진 목록" })).toHaveFocus();
  });

  it("tells the patient when a delete fails, and keeps the row", async () => {
    show([summary("a")], (call) => (call.method === "DELETE" ? new Response("x", { status: 500 }) : undefined));
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "삭제" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(rows()).toHaveLength(1);
  });

  it("drops a session that is already gone (404) from the list", async () => {
    show([summary("a")], (call) => (call.method === "DELETE" ? new Response("x", { status: 404 }) : undefined));
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "삭제" }));
    await waitFor(() => expect(screen.queryAllByRole("listitem")).toHaveLength(0));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps the dialog open when it is closed during the request, and ties the warning to it", async () => {
    let release: (r: Response) => void = () => {};
    const gate = new Promise<Response>((resolve) => (release = resolve));
    show([summary("a")], (call) => (call.method === "DELETE" ? (gate as unknown as Response) : undefined));
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveAccessibleDescription(/되돌릴 수 없습니다/);
    const confirm = within(dialog).getByRole("button", { name: "삭제" });
    await userEvent.click(confirm);
    expect(confirm).toHaveFocus();
    (dialog as HTMLDialogElement).close();
    expect(dialog).toHaveAttribute("open");
    release(new Response(null, { status: 204 }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("goes away when the dialog is closed while idle, and the row stays", async () => {
    show([summary("a")]);
    await screen.findAllByRole("listitem");
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    (await screen.findByRole("dialog") as HTMLDialogElement).close();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(rows()).toHaveLength(1);
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    expect(await screen.findByRole("dialog")).toBeVisible();
  });

  it("starts a session and opens it; a double click posts once", async () => {
    const { calls, router } = show([], (call) =>
      call.method === "POST" ? json(summary("new"), 201) : undefined,
    );
    const button = await screen.findByRole("button", { name: "새 문진 시작" });
    await userEvent.dblClick(button);
    await waitFor(() => expect(router.state.location.pathname).toBe("/sessions/new"));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(calls.find((c) => c.method === "POST")!.csrf).toBe("tok");
  });

  it("has no axe violations, with the dialog open too", async () => {
    const { container } = show([summary("a"), summary("b", { status: "ended" })]);
    await screen.findAllByRole("listitem");
    const check = async () =>
      (await axe.run(container, { rules: { "color-contrast": { enabled: false } } })).violations.map(
        (v) => `${v.id}: ${v.help}`,
      );
    expect(await check()).toEqual([]);
    await userEvent.click(within(rows()[0]!).getByRole("button", { name: /삭제/ }));
    await screen.findByRole("dialog");
    expect(await check()).toEqual([]);
  });
});
