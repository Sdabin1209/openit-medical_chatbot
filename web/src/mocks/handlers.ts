/**
 * The fake API of the mock mode: every `/account/…` and `/auth/…` route the screens call, answered
 * from the stored state (`store.ts`) and in the generated API types, so that a change of the API
 * breaks `npm run typecheck` here. A turn's reply streams as server-sent events, as
 * `src/api/turns.ts` reads them.
 */
import { http, HttpResponse, passthrough, type RequestHandler, type SharedOptions } from "msw";
import type { components } from "../api/schema";
import type {
  AccountSessionInfo,
  ApiKeyView,
  DoneData,
  ErrorData,
  IssuedKey,
  Message,
  QuestionnairePage,
  RevisitRequest,
  SessionInfo,
  SessionSummary,
  Suggestions,
  TokenData,
  TurnRequest,
  WaitingData,
} from "../api/types";
import { session, SUGGESTIONS } from "./scenarios";
import type { MockSession, MockState, TurnWay } from "./state";
import { loadState, saveState } from "./store";

type NewApiKey = components["schemas"]["NewApiKey"];

/** A request no handler answers fails, and the console says which (MSW's "error" strategy). */
export const onUnhandledFrame = "error" satisfies SharedOptions["onUnhandledFrame"];

/** A page load (a reload, the login link, the page after logout), not a call of the app's. */
export function isPageLoad(request: Request): boolean {
  return request.mode === "navigate" || (request.headers.get("accept") ?? "").includes("text/html");
}

/**
 * The browser's worker sees page loads too: they are the dev server's to answer, not errors. It runs
 * before `handlers` (browser.ts). It matches page loads alone: a handler that matched a request
 * counts as handling it, so a match on every GET would hide the ones the fake API does not answer.
 */
export const pageLoads = http.get(({ request }) => isPageLoad(request), () => passthrough());

/** The pause before each piece of a streamed reply. */
const PIECE_MS = 30;

/** How long a turn waits in the queue (scenario `queued`) before its reply starts. */
const QUEUE_MS = 1500;

/** How long a failing turn (scenario `failed-turn`) takes before its `error` event. */
const FAIL_MS = 300;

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

/** The stored state; a login past its end is logged out, as the server forgets it then. */
function liveState(): MockState {
  const state = loadState();
  if (state.endsAt === null || Date.now() < state.endsAt) return state;
  const out: MockState = { ...state, account: "out", endsAt: null };
  saveState(out);
  return out;
}

/**
 * Reads the state and lets `answer` change it, then saves it unless the request was a GET. Nothing
 * waits in between, so two requests cannot save over each other: read a body before.
 */
function withState(request: Request, answer: (state: MockState) => Response): Response {
  const state = liveState();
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

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

type TurnEvent = ["waiting", WaitingData] | ["token", TokenData] | ["done", DoneData] | ["error", ErrorData];

/** The events as server-sent events, each sent when the reader asks for the next. */
function eventStream(events: AsyncGenerator<TurnEvent>): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    async pull(controller) {
      const next = await events.next();
      if (next.done === true) {
        controller.close();
        return;
      }
      const [event, data] = next.value;
      controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
    },
    async cancel() {
      await events.return(undefined);
    },
  });
  return new HttpResponse(body, { headers: { "content-type": "text/event-stream", "cache-control": "no-cache" } });
}

/**
 * A turn's events as the scenario has them: the reply one character per `token`, then `done`
 * (after `waiting` and a pause in the queue); or an `error` that saves nothing. The turn is saved
 * just before `done`, as the server saves it before it says so; a stream the browser leaves early
 * saves nothing.
 */
async function* turnEvents(id: string, utterance: string | null, reply: string, way: TurnWay, counts: boolean): AsyncGenerator<TurnEvent> {
  if (way === "fail") {
    await pause(FAIL_MS);
    yield ["error", { kind: "server_error", retryable: true, counted: true, failure_streak: 1, status: "active" }];
    return;
  }
  if (way === "queue") {
    yield ["waiting", {}];
    await pause(QUEUE_MS);
  }
  for (const piece of Array.from(reply)) {
    await pause(PIECE_MS);
    yield ["token", { text: piece }];
  }
  await pause(PIECE_MS);
  yield ["done", { reply, status: saveTurn(id, utterance, reply, counts) }];
}

function saveTurn(id: string, utterance: string | null, reply: string, counts: boolean): SessionSummary["status"] {
  const state = loadState();
  const found = state.sessions.find((s) => s.summary.id === id);
  if (found === undefined) return "active";
  const at = now();
  const turn: Message = { seq: lastSeq(found) + 1, utterance, reply, created_at: at };
  found.messages.push(turn);
  // Revisiting an ended session opens it again, as on the server.
  found.summary = { ...found.summary, status: "active", last_reply: reply, updated_at: at };
  const { progress } = found.page;
  // Only a new answer moves the bar; asking an answered item again does not.
  if (counts) found.page.progress = { ...progress, done: Math.min(progress.done + 1, progress.total) };
  saveState(state);
  return found.summary.status;
}

const base = "/account/sessions/:id";

export const handlers: RequestHandler[] = [
  http.get("/auth/session", () => {
    const state = liveState();
    if (state.account === "out") return problem(401, "not-authenticated");
    return json<SessionInfo>({ csrf_token: state.csrf });
  }),

  http.post("/auth/logout", ({ request }) => {
    const state = liveState();
    if (state.account === "out") return problem(401, "not-authenticated");
    const refusal = wrongToken(state, request);
    if (refusal !== null) return refusal;
    saveState({ ...state, account: "out", endsAt: null });
    return empty();
  }),

  // Also the login's extension (`SessionWarning`): reading it again counts as activity. The
  // login's maximum age counts from its first reading.
  http.get("/account/session", ({ request }) =>
    withState(request, (state) => {
      const at = Date.now();
      if (state.endsAt === null) {
        state.endsAt = at + state.lifetime.expires_in_seconds * 1000;
        saveState(state);
      }
      return json<AccountSessionInfo>({
        csrf_token: state.csrf,
        account_console_url: null,
        idle_timeout_seconds: state.lifetime.idle_timeout_seconds,
        expires_in_seconds: Math.max(0, Math.floor((state.endsAt - at) / 1000)),
      });
    }),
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

  // As the server: only an active session's asked item has any, and an unknown one has none.
  http.get<Params>(`${base}/suggestions`, ({ request, params }) =>
    withSession(request, params.id, (found) => {
      const item = found.summary.status === "active" ? found.page.current_item : null;
      return json<Suggestions>({ item_id: item, suggestions: item === null ? [] : (SUGGESTIONS[item] ?? []) });
    }),
  ),

  http.post<Params>(`${base}/turns`, async ({ request, params }) => {
    const sent = (await request.json()) as TurnRequest;
    return withSession(request, params.id, (found, state) => {
      if (found.summary.status !== "active") return problem(409, "session-not-active");
      if (sent.after_seq !== undefined && sent.after_seq !== null && sent.after_seq !== lastSeq(found)) {
        return problem(409, "turn-out-of-date");
      }
      const utterance = sent.utterance ?? null;
      return eventStream(turnEvents(params.id, utterance, utterance === null ? GREETING : ANSWERED, state.turns, true));
    });
  }),

  http.post<Params>(`${base}/revisit`, async ({ request, params }) => {
    const sent = (await request.json()) as RevisitRequest;
    return withSession(request, params.id, (found, state) => {
      const { status } = found.summary;
      if (status !== "active" && status !== "ended") return problem(409, "session-not-active");
      if (sent.after_seq !== lastSeq(found)) return problem(409, "turn-out-of-date");
      const item = found.page.items.find((i) => i.id === sent.item_id);
      if (item?.revisitable !== true) return problem(409, "item-not-revisitable");
      const reply = `다시 여쭙겠습니다. ${item.text}`;
      return eventStream(turnEvents(params.id, item.revisit_utterance, reply, state.turns, false));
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
