/** A turn: POST, then the answer streams as server-sent events (`waiting`, `token`, `done`, `error`). */
import { EventSourceParserStream } from "eventsource-parser/stream";
import { problemFrom } from "./client";
import type { DoneData, ErrorData } from "./types";

export interface TurnHandlers {
  onWaiting(): void;
  onToken(text: string): void;
  onDone(data: DoneData): void;
  onError(data: ErrorData): void;
}

export type TurnOutcome = "done" | "error" | "broken";

/** `broken`: the stream ended or failed without `done` or `error`; the caller reloads from the server. */
export async function streamTurn(
  sessionId: string,
  utterance: string | null,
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
    body: JSON.stringify({ utterance }),
  };
  if (signal) init.signal = signal;

  let response: Response;
  try {
    response = await fetch(`/account/sessions/${encodeURIComponent(sessionId)}/turns`, init);
  } catch {
    return "broken";
  }
  if (!response.ok) throw await problemFrom(response);
  if (response.body === null) return "broken";

  const events = response.body
    .pipeThrough(new TextDecoderStream())
    .pipeThrough(new EventSourceParserStream());
  const reader = events.getReader();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return "broken";
      switch (value.event) {
        case "waiting":
          handlers.onWaiting();
          break;
        case "token":
          handlers.onToken((JSON.parse(value.data) as { text: string }).text);
          break;
        case "done":
          handlers.onDone(JSON.parse(value.data) as DoneData);
          return "done";
        case "error":
          handlers.onError(JSON.parse(value.data) as ErrorData);
          return "error";
      }
    }
  } catch {
    return "broken";
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}
