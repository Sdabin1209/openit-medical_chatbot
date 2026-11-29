/** Every screen names the browser tab after itself (WCAG 2.4.2). */
import { render, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setUnauthorizedHandler } from "./api/client";
import { fakeServer, SESSION, stubWidth } from "./chat/testServer";
import { fakeFetch, json, problem, type Call } from "./pages/accountServer";
import { routes } from "./routes";

const INFO = { csrf_token: "tok", account_console_url: null, idle_timeout_seconds: 1800, expires_in_seconds: 43200 };

/** The title index.html ships, which a screen's own title has to win over. */
let shipped: HTMLTitleElement;

beforeEach(() => {
  shipped = document.createElement("title");
  shipped.textContent = "문진";
  document.head.append(shipped);
});
afterEach(() => {
  shipped.remove();
  setUnauthorizedHandler(null);
  vi.unstubAllGlobals();
});

const show = (path: string) =>
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);

const titled = (name: string) => waitFor(() => expect(document.title).toBe(`${name} - 문진`));

const signedIn = (call: Call) => {
  if (call.path === "/account/session") return json(INFO);
  if (call.path === "/account/sessions") return json([]);
  if (call.path === "/account/api-keys") return json([]);
  return problem(404, "/problems/session-not-found");
};

describe("each screen's title", () => {
  it.each([
    ["/", "문진 목록"],
    ["/keys", "API 키"],
    ["/nope", "찾을 수 없는 화면"],
  ])("names %s", async (path, name) => {
    fakeFetch(signedIn);
    show(path);
    await titled(name);
  });

  it("names the conversation", async () => {
    stubWidth(true);
    const server = fakeServer();
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) =>
      url === "/account/session" ? json(INFO) : answer(url, init),
    );
    show(`/sessions/${SESSION}`);
    await titled("문진 대화");
  });

  it("names the result screen", async () => {
    const server = fakeServer();
    const answer = server.fetch.getMockImplementation()!;
    server.fetch.mockImplementation(async (url, init) =>
      url === "/account/session" ? json(INFO) : answer(url, init),
    );
    show(`/sessions/${SESSION}/form`);
    await titled("문진표");
  });

  it.each([
    [401, "/problems/not-authenticated", "로그인"],
    [403, "/problems/not-approved", "이용 승인 안내"],
    [503, "/problems/identity-unavailable", "로그인 서비스 연결 안 됨"],
    [500, "about:blank", "화면을 불러오지 못함"],
  ])("names the screen before a session (%i)", async (status, type, name) => {
    fakeFetch(() => problem(status, type));
    show("/");
    await titled(name);
  });

  it("names the login error screen", async () => {
    show("/login-error");
    await titled("로그인을 마치지 못함");
  });
});
