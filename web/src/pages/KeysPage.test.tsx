import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionContext } from "../auth";
import { fakeFetch, json, key, problem, type Call } from "./accountServer";
import { KeysPage } from "./KeysPage";

afterEach(() => vi.unstubAllGlobals());

function show(
  list: ReturnType<typeof key>[],
  extra?: (call: Call) => Response | undefined,
  path = "/keys",
) {
  const calls = fakeFetch((call) => {
    const own = extra?.(call);
    if (own) return own;
    if (call.method === "GET" && call.path === "/account/api-keys") return json(list);
    return undefined;
  });
  const router = createMemoryRouter(
    [
      { path: "/keys", element: <KeysPage /> },
      { path: "/", element: <p>목록 화면</p> },
    ],
    { initialEntries: [path] },
  );
  const view = render(
    <SessionContext.Provider value={{ csrf: "tok", accountUrl: "https://kc.example/account" }}>
      <RouterProvider router={router} />
    </SessionContext.Provider>,
  );
  return { calls, router, ...view };
}

const issued = { ...key("k9", "내 키"), secret: "SECRET-VALUE" };
const issueOk = (call: Call) => (call.method === "POST" ? json(issued, 201) : undefined);

async function issue(label: string) {
  await userEvent.type(await screen.findByRole("textbox", { name: /이름/ }), label);
  await userEvent.click(screen.getByRole("button", { name: "키 발급" }));
}

describe("KeysPage", () => {
  it("lists keys with label and time in Korean time", async () => {
    show([key("k1", "첫 키")]);
    const row = (await screen.findAllByRole("listitem"))[0]!;
    expect(within(row).getByText("첫 키")).toBeVisible();
    expect(within(row).getByText(/11\. 30\./)).toBeVisible();
    expect(within(row).getByRole("button", { name: /폐기/ })).toBeVisible();
  });

  it("revokes only after the confirmation", async () => {
    const { calls } = show([key("k1", "첫 키"), key("k2", "둘째 키")]);
    await screen.findAllByRole("listitem");
    await userEvent.click(within(screen.getAllByRole("listitem")[0]!).getByRole("button", { name: /폐기/ }));
    const dialog = await screen.findByRole("dialog");
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "폐기" }));
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(1));
    const sent = calls.find((c) => c.method === "DELETE")!;
    expect(sent.path).toBe("/account/api-keys/k1");
    expect(sent.csrf).toBe("tok");
    expect(screen.getByRole("heading", { name: "발급한 키" })).toHaveFocus();
  });

  it("returns focus to the button when the revoke is cancelled", async () => {
    show([key("k1", "첫 키")]);
    await screen.findAllByRole("listitem");
    const button = within(screen.getAllByRole("listitem")[0]!).getByRole("button", { name: /폐기/ });
    await userEvent.click(button);
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "취소" }));
    expect(button).toHaveFocus();
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("drops the secret when the page is left, so that going back cannot show it", async () => {
    show([], issueOk);
    await issue("내 키");
    expect(await screen.findByText("SECRET-VALUE")).toBeVisible();
    window.dispatchEvent(new Event("pagehide"));
    // At once: a page the browser keeps for "back" is frozen right after this event.
    expect(screen.queryByText("SECRET-VALUE")).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "새 키의 비밀값" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("list")).getByText("내 키")).toBeVisible();
  });

  it("issues a key with its label, shows the secret once with a copy button, and lists the key", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const { calls } = show([], issueOk);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await issue("내 키");
    expect(await screen.findByText("SECRET-VALUE")).toBeVisible();
    const sent = calls.find((c) => c.method === "POST")!;
    expect(sent.path).toBe("/account/api-keys");
    expect(sent.body).toEqual({ label: "내 키" });
    expect(sent.csrf).toBe("tok");
    await userEvent.click(screen.getByRole("button", { name: "비밀값 복사" }));
    expect(writeText).toHaveBeenCalledWith("SECRET-VALUE");
    expect(await screen.findByText(/복사했습니다/)).toBeVisible();
    expect(within(screen.getByRole("list")).getByText("내 키")).toBeVisible();
  });

  // Client credentials take both: without the client ID the secret cannot be used.
  it("shows the client ID beside the new secret, with its own copy button", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    show([], issueOk);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await issue("내 키");
    const shown = await screen.findByRole("region", { name: "새 키의 비밀값" });
    expect(within(shown).getByText("k9")).toBeVisible();
    expect(within(shown).getByText("클라이언트 ID")).toBeVisible();
    await userEvent.click(within(shown).getByRole("button", { name: "클라이언트 ID 복사" }));
    expect(writeText).toHaveBeenLastCalledWith("k9");
    expect(await within(shown).findByText("클라이언트 ID를 복사했습니다.")).toBeVisible();
    await userEvent.click(within(shown).getByRole("button", { name: "비밀값 복사" }));
    expect(writeText).toHaveBeenLastCalledWith("SECRET-VALUE");
    expect(await within(shown).findByText("비밀값을 복사했습니다.")).toBeVisible();
  });

  it("shows the client ID of every key in the list, with a copy button named after the key", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    show([key("key-aaa", "첫 키"), key("key-bbb", "둘째 키")]);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const rows = await screen.findAllByRole("listitem");
    expect(within(rows[0]!).getByText("key-aaa")).toBeVisible();
    expect(within(rows[1]!).getByText("key-bbb")).toBeVisible();
    await userEvent.click(within(rows[1]!).getByRole("button", { name: /클라이언트 ID 복사\s*\(둘째 키\)/ }));
    expect(writeText).toHaveBeenCalledWith("key-bbb");
    expect(await screen.findByText("클라이언트 ID를 복사했습니다.")).toBeVisible();
  });

  it("says when the browser refuses to copy", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("refused"));
    show([key("key-aaa", "첫 키")]);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await userEvent.click(await screen.findByRole("button", { name: /클라이언트 ID 복사\s*\(첫 키\)/ }));
    expect(await screen.findByText("복사하지 못했습니다. 직접 선택해 복사해 주세요.")).toBeVisible();
  });

  it("drops the secret from the screen when the patient dismisses it, and when they leave", async () => {
    const { router } = show([], issueOk);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    await userEvent.click(screen.getByRole("button", { name: /확인했습니다|닫기/ }));
    expect(screen.queryByText("SECRET-VALUE")).not.toBeInTheDocument();

    await issue("또 키");
    await screen.findByText("SECRET-VALUE");
    await router.navigate("/");
    await screen.findByText("목록 화면");
    await router.navigate("/keys");
    await screen.findByRole("textbox", { name: /이름/ });
    expect(screen.queryByText("SECRET-VALUE")).not.toBeInTheDocument();
  });

  it("does not store the secret in the browser", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    show([], issueOk);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    expect(setItem).not.toHaveBeenCalled();
  });

  it("asks for a label of 1 to 64 characters", async () => {
    const { calls } = show([], issueOk);
    const box = await screen.findByRole("textbox", { name: /이름/ });
    expect(box).toHaveAttribute("maxlength", "64");
    await userEvent.click(screen.getByRole("button", { name: "키 발급" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(await screen.findByRole("alert")).toBeVisible();
  });

  it("explains the key limit on a 409", async () => {
    show([], (call) => (call.method === "POST" ? problem(409, "/problems/api-key-limit") : undefined));
    await issue("내 키");
    expect(await screen.findByRole("alert")).toHaveTextContent(/더 만들 수 없/);
  });

  it("sends the patient to log in again, back to the keys, when the login is too old", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    show([], (call) =>
      call.method === "POST" ? problem(403, "/problems/reauthentication-required") : undefined,
    );
    await issue("내 키");
    // The way back carries a flag, and nothing of the name.
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/auth/login?next=%2Fkeys%3Fagain%3D1"));
  });

  it("says after the new login why it was asked for, and to press issue again", async () => {
    show([], issueOk, "/keys?again=1");
    const box = await screen.findByRole("textbox", { name: /이름/ });
    const why = screen.getByText(/다시 로그인했습니다/);
    expect(why).toHaveTextContent("「키 발급」을 다시 눌러 주세요");
    expect(box).toHaveFocus();
    expect(box).toHaveAccessibleDescription(why.textContent!);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    expect(screen.queryByText(/다시 로그인했습니다/)).not.toBeInTheDocument();
  });

  it("says nothing of a new login otherwise", async () => {
    show([]);
    await screen.findByText("발급한 키가 없습니다.");
    expect(screen.queryByText(/다시 로그인했습니다/)).not.toBeInTheDocument();
  });

  // The key may have been made although its answer was lost: it has to be seen to be revoked.
  it.each([
    ["the answer is lost", () => Promise.reject(new TypeError("network")) as unknown as Response],
    ["the server fails", () => problem(500, "about:blank")],
    ["the limit is reached", () => problem(409, "/problems/api-key-limit")],
  ])("reads the list again when %s", async (_, failure) => {
    let made = false;
    show([], (call) => {
      if (call.method === "POST") {
        made = true;
        return failure();
      }
      return made ? json([key("key-lost", "내 키")]) : undefined;
    });
    await issue("내 키");
    expect(await screen.findByText("key-lost")).toBeVisible();
    expect(screen.getByRole("alert")).toBeVisible();
  });

  it("keeps the list it had when it cannot be read again", async () => {
    let failed = false;
    show([key("k1", "첫 키")], (call) => {
      if (call.method === "POST") failed = true;
      return failed ? problem(500, "about:blank") : undefined;
    });
    await screen.findAllByRole("listitem");
    await issue("내 키");
    expect(await screen.findByRole("alert")).toHaveTextContent("키를 만들지 못했습니다");
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("tells that keys stay after a password change, and how to cut off a device after removing OTP", async () => {
    show([]);
    await screen.findByRole("textbox", { name: /이름/ });
    expect(screen.getByText(/비밀번호를 바꿔도/)).toBeVisible();
    expect(screen.getByText(/기기 목록에서 로그아웃하세요/)).toBeVisible();
    expect(screen.getByRole("link", { name: /계정/ })).toHaveAttribute("href", "https://kc.example/account");
  });

  it("puts focus on the name box when the secret is closed", async () => {
    show([], issueOk);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    await userEvent.click(screen.getByRole("button", { name: "닫기" }));
    expect(screen.getByRole("textbox", { name: /이름/ })).toHaveFocus();
  });

  it("refuses a name of spaces only, and sends the name trimmed", async () => {
    const { calls } = show([], issueOk);
    await issue("   ");
    expect(await screen.findByRole("alert")).toHaveTextContent(/1자에서 64자/);
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.clear(screen.getByRole("textbox", { name: /이름/ }));
    await issue("  내 키 ");
    await screen.findByText("SECRET-VALUE");
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ label: "내 키" });
  });

  it("shows a failed revoke beside the list, not under the issue form", async () => {
    show([key("k1", "첫 키")], (call) => (call.method === "DELETE" ? new Response("x", { status: 500 }) : undefined));
    await screen.findAllByRole("listitem");
    await userEvent.click(screen.getByRole("button", { name: /폐기/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "폐기" }));
    const alert = await screen.findByRole("alert");
    expect(screen.getByRole("textbox", { name: /이름/ })).not.toHaveAttribute("aria-describedby");
    expect(alert.compareDocumentPosition(screen.getByRole("heading", { name: "발급한 키" }))).toBe(
      Node.DOCUMENT_POSITION_PRECEDING,
    );
  });

  it("drops a key that is already gone (404) from the list", async () => {
    show([key("k1", "첫 키")], (call) => (call.method === "DELETE" ? problem(404, "about:blank") : undefined));
    await screen.findAllByRole("listitem");
    await userEvent.click(screen.getByRole("button", { name: /폐기/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "폐기" }));
    await waitFor(() => expect(screen.queryAllByRole("listitem")).toHaveLength(0));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not issue before the list is loaded", async () => {
    let release: (r: Response) => void = () => {};
    const gate = new Promise<Response>((resolve) => (release = resolve));
    const calls = fakeFetch((call) => (call.method === "GET" ? gate : issueOk(call)));
    const router = createMemoryRouter([{ path: "/keys", element: <KeysPage /> }], { initialEntries: ["/keys"] });
    render(
      <SessionContext.Provider value={{ csrf: "tok", accountUrl: null }}>
        <RouterProvider router={router} />
      </SessionContext.Provider>,
    );
    await userEvent.type(await screen.findByRole("textbox", { name: /이름/ }), "내 키");
    await userEvent.click(screen.getByRole("button", { name: "키 발급" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    release(json([]));
    await screen.findByText("발급한 키가 없습니다.");
    await userEvent.click(screen.getByRole("button", { name: "키 발급" }));
    await screen.findByText("SECRET-VALUE");
  });

  it("removes the shown secret when its key is revoked", async () => {
    show([], issueOk);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    await userEvent.click(screen.getByRole("button", { name: /폐기/ }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "폐기" }));
    await waitFor(() => expect(screen.queryByText("SECRET-VALUE")).not.toBeInTheDocument());
  });

  it("keeps focus on the issue button while it works (aria-disabled, not disabled)", async () => {
    let release: (r: Response) => void = () => {};
    const gate = new Promise<Response>((resolve) => (release = resolve));
    show([], (call) => (call.method === "POST" ? (gate as unknown as Response) : undefined));
    await userEvent.type(await screen.findByRole("textbox", { name: /이름/ }), "내 키");
    const button = screen.getByRole("button", { name: "키 발급" });
    await userEvent.click(button);
    expect(button).toHaveFocus();
    expect(button).not.toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    release(json(issued, 201));
    await screen.findByText("SECRET-VALUE");
  });

  it("says why the issue button waits: the list loads, then the key is made", async () => {
    let list: (r: Response) => void = () => {};
    let made: (r: Response) => void = () => {};
    const listed = new Promise<Response>((resolve) => (list = resolve));
    const making = new Promise<Response>((resolve) => (made = resolve));
    show([], (call) => (call.method === "GET" ? (listed as unknown as Response) : (making as unknown as Response)));
    const button = screen.getByRole("button", { name: "키 발급" });
    expect(button).toHaveAccessibleDescription("키 목록을 불러오는 중입니다.");
    list(json([]));
    await screen.findByText("발급한 키가 없습니다.");
    expect(button).not.toHaveAccessibleDescription();

    await issue("내 키");
    expect(button).toHaveAccessibleDescription("키를 만드는 중입니다.");
    made(json(issued, 201));
    await screen.findByText("SECRET-VALUE");
    expect(button).not.toHaveAccessibleDescription();
  });

  it("says why the issue button waits when the list could not be read", async () => {
    show([], (call) => (call.method === "GET" ? problem(500, "/problems/internal") : undefined));
    await screen.findByText(/키 목록을 불러오지 못했습니다/);
    expect(screen.getByRole("button", { name: "키 발급" })).toHaveAccessibleDescription(
      "키 목록을 불러오지 못해 발급할 수 없습니다.",
    );
  });

  it("has no axe violations, with the secret and the dialog showing", async () => {
    const { container } = show([key("k1", "첫 키")], issueOk);
    const check = async () =>
      (await axe.run(container, { rules: { "color-contrast": { enabled: false } } })).violations.map(
        (v) => `${v.id}: ${v.help}`,
      );
    await screen.findAllByRole("listitem");
    expect(await check()).toEqual([]);
    await issue("내 키");
    await screen.findByText("SECRET-VALUE");
    expect(await check()).toEqual([]);
    await userEvent.click(within(screen.getAllByRole("listitem")[0]!).getByRole("button", { name: /폐기/ }));
    await screen.findByRole("dialog");
    expect(await check()).toEqual([]);
  });
});
