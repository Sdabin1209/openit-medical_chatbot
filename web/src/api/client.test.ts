// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiProblem, api, setRefusalHandler } from "./client";

function respond(status: number, body: BodyInit | null, headers: Record<string, string> = {}) {
  const fetchMock = vi.fn().mockResolvedValue(new Response(body, { status, headers }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const problem = (status: number, type: string, extra: Record<string, string> = {}) =>
  respond(status, JSON.stringify({ type, title: "t", status, detail: "자세히" }), {
    "content-type": "application/problem+json",
    ...extra,
  });

afterEach(() => {
  setRefusalHandler(null);
  vi.unstubAllGlobals();
});

describe("api", () => {
  it("returns the parsed JSON of a 200", async () => {
    const fetchMock = respond(200, '{"a":1}', { "content-type": "application/json" });
    expect(await api<{ a: number }>("/account/session")).toEqual({ a: 1 });
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    expect(init.credentials).toBe("same-origin");
    expect(new Headers(init.headers).has("X-CSRF-Token")).toBe(false);
  });

  it("returns undefined for a 204", async () => {
    respond(204, null);
    expect(await api("/auth/logout", { method: "POST", csrf: "c" })).toBeUndefined();
  });

  it("sends the CSRF token and the JSON body on a write", async () => {
    const fetchMock = respond(204, null);
    await api("/account/api-keys", { method: "POST", body: { label: "x" }, csrf: "tok" });
    const init = fetchMock.mock.calls[0]![1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(init.method).toBe("POST");
    expect(headers.get("X-CSRF-Token")).toBe("tok");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init.body).toBe('{"label":"x"}');
  });

  it("turns a problem+json answer into an ApiProblem", async () => {
    problem(409, "/problems/key-limit");
    const error = await api("/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiProblem);
    expect(error).toMatchObject({ status: 409, type: "/problems/key-limit", detail: "자세히" });
  });

  it("reads Retry-After in seconds", async () => {
    problem(429, "/problems/rate-limited", { "retry-after": "17" });
    const error = (await api("/x").catch((e: unknown) => e)) as ApiProblem;
    expect(error.retryAfter).toBe(17);
  });

  it("still throws an ApiProblem when the error body is not a problem", async () => {
    respond(502, "bad gateway", { "content-type": "text/plain" });
    const error = (await api("/x").catch((e: unknown) => e)) as ApiProblem;
    expect(error).toBeInstanceOf(ApiProblem);
    expect(error.status).toBe(502);
  });

  it("calls the registered handler on every 401, and still throws", async () => {
    const handler = vi.fn();
    setRefusalHandler(handler);
    problem(401, "/problems/not-authenticated");
    await expect(api("/x")).rejects.toBeInstanceOf(ApiProblem);
    problem(401, "/problems/not-authenticated");
    await expect(api("/y")).rejects.toBeInstanceOf(ApiProblem);
    expect(handler).toHaveBeenCalledTimes(2);
    expect(handler).toHaveBeenLastCalledWith("expired");
  });

  it.each([
    ["/problems/not-approved", "not-approved"],
    ["/problems/csrf", "replaced"],
  ])("tells the handler of a 403 %s", async (type, why) => {
    const handler = vi.fn();
    setRefusalHandler(handler);
    problem(403, type);
    await expect(api("/x")).rejects.toBeInstanceOf(ApiProblem);
    expect(handler).toHaveBeenCalledExactlyOnceWith(why);
  });

  it("does not call the handler for other problems", async () => {
    const handler = vi.fn();
    setRefusalHandler(handler);
    problem(403, "/problems/reauthentication-required");
    await expect(api("/x")).rejects.toBeInstanceOf(ApiProblem);
    expect(handler).not.toHaveBeenCalled();
  });
});
