/** A stand-in for the web app's session routes, with turn streams the test writes by hand. */
import { vi } from "vitest";
import type { DoneData, ErrorData, Message, QuestionnairePage } from "../api/types";
import madeUp from "../questionnaire/fixtures/made-up.json";
import type { SessionStatus } from "../sessionStatus";

export const SESSION = "s1";
const BASE = `/account/sessions/${SESSION}`;

export const madeUpPage = (): QuestionnairePage => structuredClone(madeUp) as unknown as QuestionnairePage;

export function message(seq: number, utterance: string | null, reply: string): Message {
  return { seq, utterance, reply, created_at: "2026-11-29T00:00:00Z" };
}

/** One POST to the turn route. */
export interface SentTurn {
  utterance: string | null;
  csrf: string | null;
  signal: AbortSignal | undefined;
  token(text: string): void;
  waiting(): void;
  done(reply: string, status?: SessionStatus): void;
  error(data?: Partial<ErrorData>): void;
  /** Ends the stream with neither `done` nor `error`. */
  cut(): void;
}

export interface Refusal {
  status: number;
  type: string;
  retryAfter?: number;
}

function json(value: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

function problem({ status, type, retryAfter }: Refusal): Response {
  return json({ type, detail: "detail" }, status, {
    "content-type": "application/problem+json",
    ...(retryAfter === undefined ? {} : { "retry-after": String(retryAfter) }),
  });
}

function openStream(utterance: string | null, init: RequestInit): { turn: SentTurn; response: Response } {
  const encoder = new TextEncoder();
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  const signal = init.signal ?? undefined;
  signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")));
  const send = (event: string, data: unknown) =>
    controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  const turn: SentTurn = {
    utterance,
    csrf: new Headers(init.headers).get("X-CSRF-Token"),
    signal,
    token: (text) => send("token", { text }),
    waiting: () => send("waiting", {}),
    done: (reply, status = "active") => {
      send("done", { reply, status } satisfies DoneData);
      controller.close();
    },
    error: (data = {}) => {
      send("error", {
        kind: "server_error",
        counted: true,
        retryable: true,
        failure_streak: 1,
        status: "active",
        ...data,
      } satisfies ErrorData);
      controller.close();
    },
    cut: () => controller.close(),
  };
  return { turn, response: new Response(body, { headers: { "content-type": "text/event-stream" } }) };
}

export function fakeServer(
  initial: { status?: SessionStatus; messages?: Message[]; page?: QuestionnairePage } = {},
) {
  const server = {
    status: initial.status ?? ("active" as SessionStatus),
    messages: initial.messages ?? [message(1, null, "첫 인사")],
    page: initial.page ?? madeUpPage(),
    turns: [] as SentTurn[],
    /** The next POST of a turn is answered with this problem, once. */
    refuse: null as Refusal | null,
    /** While true every GET of the session fails. */
    down: false,
    gets: [] as string[],
    created: 0,
    fetch: vi.fn(async (url: string, init: RequestInit = {}): Promise<Response> => {
      if (init.method === "POST") {
        if (url === "/account/sessions") {
          server.created += 1;
          return json({ id: "s2" }, 201);
        }
        if (url !== `${BASE}/turns`) return problem({ status: 404, type: "about:blank" });
        const { utterance } = JSON.parse(init.body as string) as { utterance: string | null };
        const refusal = server.refuse;
        if (refusal !== null) {
          server.refuse = null;
          return problem(refusal);
        }
        const { turn, response } = openStream(utterance, init);
        server.turns.push(turn);
        return response;
      }
      server.gets.push(url);
      if (server.down) throw new TypeError("network");
      if (url === `${BASE}/messages`) return json(structuredClone(server.messages));
      if (url === `${BASE}/questionnaire`) return json({ ...server.page, status: server.status });
      if (url === BASE) return json({ id: SESSION, status: server.status });
      return problem({ status: 404, type: "/problems/session-not-found" });
    }),
  };
  vi.stubGlobal("fetch", server.fetch);
  return server;
}

/** Answers the wide-layout media query; jsdom has no `matchMedia` of its own. */
export function stubWidth(wide: boolean): void {
  vi.stubGlobal("matchMedia", (query: string) => ({
    media: query,
    matches: query.includes("min-width") ? wide : false,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}
