/** A stand-in for the web app's session routes, with turn streams the test writes by hand. */
import { vi } from "vitest";
import type { DoneData, ErrorData, Message, QuestionnairePage, Suggestions } from "../api/types";
import type { SessionStatus } from "../sessionStatus";
import { madeUpPage, message, SESSION } from "../testData";

export { madeUpPage, message, SESSION };

const BASE = `/account/sessions/${SESSION}`;

/** One POST to the turn route, or to the revisit route (`itemId` set). */
export interface SentTurn {
  utterance: string | null;
  /** The item a revisit asked for; null for a turn. */
  itemId: string | null;
  afterSeq: number | undefined;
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

function openStream(
  sent: { utterance: string | null; after_seq?: number; item_id?: string },
  init: RequestInit,
  save: (reply: string, status: SessionStatus) => void,
): { turn: SentTurn; response: Response } {
  const { utterance } = sent;
  const encoder = new TextEncoder();
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({ start: (c) => void (controller = c) });
  const signal = init.signal ?? undefined;
  signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")));
  const send = (event: string, data: unknown) =>
    controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  const turn: SentTurn = {
    utterance,
    itemId: sent.item_id ?? null,
    afterSeq: sent.after_seq,
    csrf: new Headers(init.headers).get("X-CSRF-Token"),
    signal,
    token: (text) => send("token", { text }),
    waiting: () => send("waiting", {}),
    done: (reply, status = "active") => {
      save(reply, status);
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

/** A response that never comes; it fails when the request is left. */
function hang(signal: AbortSignal | null | undefined): Promise<Response> {
  return new Promise((_, reject) => {
    signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });
}

/**
 * Like the real one, it saves a turn that is done and refuses one sent from an older reading. A
 * revisit is a turn whose words are the item's phrase on the page; it refuses an item the page does
 * not offer.
 */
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
    /** While true the session is no longer there: every request for it is a 404. */
    deleted: false,
    gets: [] as string[],
    /**
     * What the suggestions route answers: these, these once the promise settles, a failure, or
     * nothing until the request is left.
     */
    suggestions: { item_id: null, suggestions: [] } as Suggestions | Promise<Suggestions> | "fail" | "hang",
    /** The suggestions requests, apart from `gets`: they are no reading of the session. */
    asked: 0,
    created: 0,
    fetch: vi.fn(async (url: string, init: RequestInit = {}): Promise<Response> => {
      if (init.method === "POST") {
        if (url === "/account/sessions") {
          server.created += 1;
          return json({ id: "s2" }, 201);
        }
        const revisit = url === `${BASE}/revisit`;
        if (url !== `${BASE}/turns` && !revisit) return problem({ status: 404, type: "about:blank" });
        if (server.deleted) return problem({ status: 404, type: "/problems/session-not-found" });
        const body = JSON.parse(init.body as string) as {
          utterance?: string | null;
          after_seq?: number;
          item_id?: string;
        };
        const refusal = server.refuse;
        if (refusal !== null) {
          server.refuse = null;
          return problem(refusal);
        }
        if (body.after_seq !== undefined && body.after_seq !== lastSeq()) {
          return problem({ status: 409, type: "/problems/turn-out-of-date" });
        }
        const item = revisit ? server.page.items.find((i) => i.id === body.item_id) : undefined;
        if (revisit && item?.revisitable !== true) {
          return problem({ status: 409, type: "/problems/item-not-revisitable" });
        }
        const sent = { ...body, utterance: revisit ? item!.revisit_utterance : (body.utterance ?? null) };
        const { turn, response } = openStream(sent, init, (reply, status) => {
          server.messages = [...server.messages, message(lastSeq() + 1, sent.utterance, reply)];
          server.status = status;
        });
        server.turns.push(turn);
        return response;
      }
      if (url === `${BASE}/suggestions`) {
        server.asked += 1;
        const { suggestions } = server;
        if (suggestions === "fail") return problem({ status: 500, type: "about:blank" });
        if (suggestions === "hang") return hang(init.signal);
        return json(structuredClone(await suggestions));
      }
      server.gets.push(url);
      if (server.down) throw new TypeError("network");
      if (server.deleted) return problem({ status: 404, type: "/problems/session-not-found" });
      if (url === `${BASE}/messages`) return json(structuredClone(server.messages));
      if (url === `${BASE}/questionnaire`) return json({ ...server.page, status: server.status });
      if (url === BASE) return json({ id: SESSION, status: server.status });
      return problem({ status: 404, type: "/problems/session-not-found" });
    }),
  };
  const lastSeq = () => server.messages.at(-1)?.seq ?? 0;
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
