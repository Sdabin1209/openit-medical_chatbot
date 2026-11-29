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

/**
 * Why no request of this screen can succeed any more: the login ended, its approval is gone, or
 * a newer login replaced it (its token never matches again).
 */
export type Refusal = "expired" | "not-approved" | "replaced";

/** Whether the server answered that what was asked about is not there. */
export const isNotFound = (error: unknown): boolean => error instanceof ApiProblem && error.status === 404;

let onRefused: ((why: Refusal) => void) | null = null;

/** The one place that hears of every such refusal (the app tree then takes the screen away). */
export function setRefusalHandler(handler: ((why: Refusal) => void) | null): void {
  onRefused = handler;
}

function refusalOf(status: number, type: string): Refusal | null {
  if (status === 401) return "expired";
  if (status === 403 && type === "/problems/not-approved") return "not-approved";
  if (status === 403 && type === "/problems/csrf") return "replaced";
  return null;
}

function secondsOf(header: string | null): number | undefined {
  if (header === null || !/^\d+$/.test(header.trim())) return undefined;
  return Number(header);
}

/** The problem a non-2xx response carries; a refusal of the login is announced to the handler first. */
export async function problemFrom(response: Response): Promise<ApiProblem> {
  let type = "about:blank";
  let detail = response.statusText;
  if ((response.headers.get("content-type") ?? "").includes("application/problem+json")) {
    const body = (await response.json().catch(() => ({}))) as { type?: unknown; detail?: unknown };
    if (typeof body.type === "string") type = body.type;
    if (typeof body.detail === "string") detail = body.detail;
  }
  const refusal = refusalOf(response.status, type);
  if (refusal !== null) onRefused?.(refusal);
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
