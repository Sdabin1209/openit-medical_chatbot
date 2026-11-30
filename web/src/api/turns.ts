/** A turn or a revisit: POST, then the answer streams as server-sent events (`waiting`, `token`, `done`, `error`). */
import { EventSourceParserStream } from "eventsource-parser/stream";
import { answered, holdExpiry } from "./activity";
import { problemFrom } from "./client";
import type { DoneData, ErrorData, RevisitRequest, TokenData, TurnRequest } from "./types";

export interface TurnHandlers {
  onWaiting(): void;
  onToken(text: string): void;
  onDone(data: DoneData): void;
  onError(data: ErrorData): void;
}

export type TurnOutcome = "done" | "error" | "broken";

/** `afterSeq` is the seq of the last message shown (0: none): the server refuses the turn
 * (`/problems/turn-out-of-date`) if the conversation has moved on since.
 *
 * `broken`: the stream ended or failed without `done` or `error`; the caller reloads from the
 * server. An abort through `signal` also gives `broken`, so check `signal.aborted` before reloading. */
export function streamTurn(
  sessionId: string,
  utterance: string | null,
  afterSeq: number,
  csrf: string,
  handlers: TurnHandlers,
  signal?: AbortSignal,
): Promise<TurnOutcome> {
  const body: TurnRequest = { utterance, after_seq: afterSeq };
  return held(`${base(sessionId)}/turns`, body, csrf, handlers, signal);
}

/** Answer the finished item `itemId` again (Q97): the counselor asks it anew, in a stream like a
 * turn's. Besides a turn's problems, `/problems/item-not-revisitable` says the page is out of date. */
export function streamRevisit(
  sessionId: string,
  itemId: string,
  afterSeq: number,
  csrf: string,
  handlers: TurnHandlers,
  signal?: AbortSignal,
): Promise<TurnOutcome> {
  const body: RevisitRequest = { item_id: itemId, after_seq: afterSeq };
  return held(`${base(sessionId)}/revisit`, body, csrf, handlers, signal);
}

const base = (sessionId: string): string => `/account/sessions/${encodeURIComponent(sessionId)}`;

async function held(...request: Parameters<typeof stream>): Promise<TurnOutcome> {
  // The expiry timer waits for a running turn.
  const release = holdExpiry();
  try {
    return await stream(...request);
  } finally {
    release();
  }
}

async function stream(
  path: string,
  body: TurnRequest | RevisitRequest,
  csrf: string,
  handlers: TurnHandlers,
  signal?: AbortSignal,
): Promise<TurnOutcome> {
  const init: RequestInit = {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      "X-CSRF-Token": csrf,
    },
    body: JSON.stringify(body),
  };
  if (signal) init.signal = signal;

  const sentAt = Date.now();
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    return "broken";
  }
  answered(path, response.status, sentAt);
  if (!response.ok) throw await problemFrom(response);
  if (response.body === null) return "broken";

  const events = response.body
    .pipeThrough(new TextDecoderStream())
    .pipeThrough(new EventSourceParserStream());
  const reader = events.getReader();
  try {
    for (;;) {
      // Only reading and parsing may turn into "broken"; a handler's own bug must surface.
      let event: TurnEvent | "end" | null;
      try {
        const next = await reader.read();
        event = next.done ? "end" : parse(next.value);
      } catch {
        return "broken";
      }
      if (event === "end") return "broken";
      if (event === null) continue;
      switch (event.name) {
        case "waiting":
          handlers.onWaiting();
          break;
        case "token":
          handlers.onToken(event.data.text);
          break;
        case "done":
          handlers.onDone(event.data);
          return "done";
        case "error":
          handlers.onError(event.data);
          return "error";
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}

type TurnEvent =
  | { name: "waiting" }
  | { name: "token"; data: TokenData }
  | { name: "done"; data: DoneData }
  | { name: "error"; data: ErrorData };

/** The event of a frame, or null for a name this client does not know. Throws on bad JSON. */
function parse(frame: { event?: string | undefined; data: string }): TurnEvent | null {
  switch (frame.event) {
    case "waiting":
      return { name: "waiting" };
    case "token":
      return { name: "token", data: JSON.parse(frame.data) as TokenData };
    case "done":
      return { name: "done", data: JSON.parse(frame.data) as DoneData };
    case "error":
      return { name: "error", data: JSON.parse(frame.data) as ErrorData };
    default:
      return null;
  }
}
