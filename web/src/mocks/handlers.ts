/**
 * The fake API of the mock mode: every `/account/…` and `/auth/…` route the screens call, answered
 * from the stored state (`store.ts`) and in the generated API types, so that a change of the API
 * breaks `npm run typecheck` here. A turn's reply streams as server-sent events, as
 * `src/api/turns.ts` reads them.
 */
import { http, HttpResponse, type RequestHandler, type SharedOptions } from "msw";
import type { components } from "../api/schema";
import type {
  AccountSessionInfo,
  ApiKeyView,
  DoneData,
  IssuedKey,
  Message,
  QuestionnairePage,
  RevisitRequest,
  SessionInfo,
  SessionSummary,
  TokenData,
  TurnRequest,
} from "../api/types";
import { session } from "./scenarios";
import type { MockSession, MockState } from "./state";
import { loadState, saveState } from "./store";

type NewApiKey = components["schemas"]["NewApiKey"];

/** A request no handler answers fails, and the console says which (MSW's "error" strategy). */
export const onUnhandledFrame = "error" satisfies SharedOptions["onUnhandledFrame"];

/** The pause before each piece of a streamed reply. */
const PIECE_MS = 30;

const now = (): string => new Date().toISOString();

function json<T>(body: T, status = 200): Response {
  return HttpResponse.json(body as never, { status });
}

const empty = (): Response => new HttpResponse(null, { status: 204 });

/** A problem details answer, as the server's (`type` is what the app tells problems apart by). */
function problem(status: number, slug: string): Response {
  return HttpResponse.json(
    { type: `/problems/${slug}`, title: slug, status, detail: `mock: ${slug}` },
    { status, headers: { "content-type": "application/problem+json" } },
  );
}

/** Why the login may not do this, as the server would answer it; null when it may. */
function refused(state: MockState, request: Request): Response | null {
  if (state.account === "out") return problem(401, "not-authenticated");
  if (state.account === "login-service-down") return problem(503, "identity-unavailable");
  if (state.account === "not-approved") return problem(403, "not-approved");
  return wrongToken(state, request);
}

function wrongToken(state: MockState, request: Request): Response | null {
  if (request.method === "GET") return null;
  return request.headers.get("X-CSRF-Token") === state.csrf ? null : problem(403, "csrf");
}

/**
 * Reads the state and lets `answer` change it, then saves it unless the request was a GET. Nothing
 * waits in between, so two requests cannot save over each other: read a body before.
 */
function withState(request: Request, answer: (state: MockState) => Response): Response {
  const state = loadState();
  const refusal = refused(state, request);
  if (refusal !== null) return refusal;
  const response = answer(state);
  if (request.method !== "GET") saveState(state);
  return response;
}

type Params = { id: string };

/** Like `withState`, for one session of the login; 404 when it has none of that ID. */
function withSession(
  request: Request,
  id: string,
  answer: (found: MockSession, state: MockState) => Response,
): Response {
  return withState(request, (state) => {
    const found = state.sessions.find((s) => s.summary.id === id);
    return found === undefined ? problem(404, "session-not-found") : answer(found, state);
  });
}

const lastSeq = (found: MockSession): number => found.messages.at(-1)?.seq ?? 0;

const GREETING = "안녕하세요. 건강 문진을 시작하겠습니다. 요즘 몸 상태는 어떠세요?";
const ANSWERED = "말씀 감사합니다. 다음 질문으로 넘어가겠습니다. 평소에 운동은 얼마나 하시나요?";

/**
 * The reply, one character per `token` event, then `done`. The turn is saved just before `done`,
 * as the server saves it before it says so; a stream the browser leaves early saves nothing.
 */
function replyStream(id: string, utterance: string | null, reply: string): Response {
  const encoder = new TextEncoder();
  const frame = (event: string, data: unknown) => encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
  const pieces = Array.from(reply);
  let sent = 0;
  const body = new ReadableStream<Uint8Array>({
    async pull(controller) {
      await new Promise((resolve) => setTimeout(resolve, PIECE_MS));
      if (sent < pieces.length) {
        controller.enqueue(frame("token", { text: pieces[sent++]! } satisfies TokenData));
        return;
      }
      const status = saveTurn(id, utterance, reply);
      controller.enqueue(frame("done", { reply, status } satisfies DoneData));
      controller.close();
    },
  });
  return new HttpResponse(body, { headers: { "content-type": "text/event-stream", "cache-control": "no-cache" } });
}

function saveTurn(id: string, utterance: string | null, reply: string): SessionSummary["status"] {
  const state = loadState();
  const found = state.sessions.find((s) => s.summary.id === id);
  if (found === undefined) return "active";
  const at = now();
  const turn: Message = { seq: lastSeq(found) + 1, utterance, reply, created_at: at };
  found.messages.push(turn);
  // Revisiting an ended session opens it again, as on the server.
  found.summary = { ...found.summary, status: "active", last_reply: reply, updated_at: at };
  const { progress } = found.page;
  found.page.progress = { ...progress, done: Math.min(progress.done + 1, progress.total) };
  saveState(state);
  return found.summary.status;
}

const base = "/account/sessions/:id";

export const handlers: RequestHandler[] = [
  http.get("/auth/session", () => {
    const state = loadState();
    if (state.account === "out") return problem(401, "not-authenticated");
    return json<SessionInfo>({ csrf_token: state.csrf });
  }),

  http.post("/auth/logout", ({ request }) => {
    const state = loadState();
    if (state.account === "out") return problem(401, "not-authenticated");
    const refusal = wrongToken(state, request);
    if (refusal !== null) return refusal;
    saveState({ ...state, account: "out" });
    return empty();
  }),

  // Also the login's extension (`SessionWarning`): reading it again counts as activity.
  http.get("/account/session", ({ request }) =>
    withState(request, (state) =>
      json<AccountSessionInfo>({ csrf_token: state.csrf, account_console_url: null, ...state.lifetime }),
    ),
  ),

  http.get("/account/sessions", ({ request }) =>
    withState(request, (state) => json<SessionSummary[]>(state.sessions.map((s) => s.summary))),
  ),

  http.post("/account/sessions", ({ request }) =>
    withState(request, (state) => {
      state.made += 1;
      const at = now();
      const made = session(`mock-${state.made}`);
      made.summary = { ...made.summary, created_at: at, updated_at: at };
      state.sessions.unshift(made);
      return json<SessionSummary>(made.summary, 201);
    }),
  ),

  http.get<Params>(base, ({ request, params }) =>
    withSession(request, params.id, (found) => json<SessionSummary>(found.summary)),
  ),

  http.delete<Params>(base, ({ request, params }) =>
    withSession(request, params.id, (found, state) => {
      state.sessions = state.sessions.filter((s) => s !== found);
      return empty();
    }),
  ),

  http.get<Params>(`${base}/messages`, ({ request, params }) =>
    withSession(request, params.id, (found) => json<Message[]>(found.messages)),
  ),

  http.get<Params>(`${base}/questionnaire`, ({ request, params }) =>
    withSession(request, params.id, (found) =>
      json<QuestionnairePage>({ ...found.page, status: found.summary.status }),
    ),
  ),

  http.post<Params>(`${base}/turns`, async ({ request, params }) => {
    const sent = (await request.json()) as TurnRequest;
    return withSession(request, params.id, (found) => {
      if (found.summary.status !== "active") return problem(409, "session-not-active");
      if (sent.after_seq !== undefined && sent.after_seq !== null && sent.after_seq !== lastSeq(found)) {
        return problem(409, "turn-out-of-date");
      }
      const utterance = sent.utterance ?? null;
      return replyStream(params.id, utterance, utterance === null ? GREETING : ANSWERED);
    });
  }),

  http.post<Params>(`${base}/revisit`, async ({ request, params }) => {
    const sent = (await request.json()) as RevisitRequest;
    return withSession(request, params.id, (found) => {
      const { status } = found.summary;
      if (status !== "active" && status !== "ended") return problem(409, "session-not-active");
      if (sent.after_seq !== lastSeq(found)) return problem(409, "turn-out-of-date");
      const item = found.page.items.find((i) => i.id === sent.item_id);
      if (item?.revisitable !== true) return problem(409, "item-not-revisitable");
      return replyStream(params.id, item.revisit_utterance, `다시 여쭙겠습니다. ${item.text}`);
    });
  }),

  http.get("/account/api-keys", ({ request }) => withState(request, (state) => json<ApiKeyView[]>(state.keys))),

  http.post("/account/api-keys", async ({ request }) => {
    const { label } = (await request.json()) as NewApiKey;
    return withState(request, (state) => {
      state.made += 1;
      const key: ApiKeyView = { client_id: `mock-key-${state.made}`, label, created_at: now() };
      state.keys.push(key);
      return json<IssuedKey>({ ...key, secret: `mock-secret-${state.made}` }, 201);
    });
  }),

  http.delete<{ clientId: string }>("/account/api-keys/:clientId", ({ request, params }) =>
    withState(request, (state) => {
      state.keys = state.keys.filter((k) => k.client_id !== params.clientId);
      return empty();
    }),
  ),
];
