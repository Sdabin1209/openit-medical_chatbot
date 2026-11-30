/** A stand-in for the account routes of the session list and the API keys, for tests. */
import { vi } from "vitest";
export { key, summary } from "../testData";

export function json(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status, headers: { "content-type": "application/json" } });
}

export function problem(status: number, type: string): Response {
  return new Response(JSON.stringify({ type, detail: "detail" }), {
    status,
    headers: { "content-type": "application/problem+json" },
  });
}

export interface Call {
  method: string;
  path: string;
  csrf: string | null;
  body: unknown;
}

/** `handle` answers a call, or returns undefined to let the default (an empty 204) answer. */
export function fakeFetch(handle: (call: Call) => Response | Promise<Response> | undefined) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    const headers = new Headers(init?.headers);
    const call: Call = {
      method: init?.method ?? "GET",
      path,
      csrf: headers.get("X-CSRF-Token"),
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    };
    calls.push(call);
    return (await handle(call)) ?? new Response(null, { status: 204 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}
