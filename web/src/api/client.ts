/** Every call to the server goes through here: cookie, CSRF header and problem details. */
import { answered } from "./activity";

export class ApiProblem extends Error {
  status: number;
  type: string;
  detail: string;
  retryAfter?: number;

  constructor(status: number, type: string, detail: string, retryAfter?: number) {
    super(detail || type);
    this.name = "ApiProblem";
    this.status = status;
    this.type = type;
    this.detail = detail;
    if (retryAfter !== undefined) this.retryAfter = retryAfter;
  }
}

let onUnauthorized: (() => void) | null = null;

/** The one place that hears of every 401 (the app tree then shows the expired page). */
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

function secondsOf(header: string | null): number | undefined {
  if (header === null || !/^\d+$/.test(header.trim())) return undefined;
  return Number(header);
}

/** The problem a non-2xx response carries; a 401 is announced to the handler first. */
export async function problemFrom(response: Response): Promise<ApiProblem> {
  if (response.status === 401) onUnauthorized?.();
  let type = "about:blank";
  let detail = response.statusText;
  if ((response.headers.get("content-type") ?? "").includes("application/problem+json")) {
    const body = (await response.json().catch(() => ({}))) as { type?: unknown; detail?: unknown };
    if (typeof body.type === "string") type = body.type;
    if (typeof body.detail === "string") detail = body.detail;
  }
  return new ApiProblem(response.status, type, detail, secondsOf(response.headers.get("retry-after")));
}

export interface ApiOptions {
  method?: string;
  body?: unknown;
  csrf?: string;
  signal?: AbortSignal;
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers = new Headers();
  if (method !== "GET") {
    if (options.csrf !== undefined) headers.set("X-CSRF-Token", options.csrf);
  }
  const init: RequestInit = { method, credentials: "same-origin", headers };
  if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    init.body = JSON.stringify(options.body);
  }
  if (options.signal !== undefined) init.signal = options.signal;
  const sentAt = Date.now();
  const response = await fetch(path, init);
  answered(path, response.status, sentAt);
  if (!response.ok) throw await problemFrom(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
