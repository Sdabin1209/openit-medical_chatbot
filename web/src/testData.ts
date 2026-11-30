/**
 * Made-up data in the shapes of the API, for the component tests and the mock mode alike. No `vi`
 * here: the mock layer runs in the browser.
 */
import type { ApiKeyView, Message, QuestionnairePage, SessionSummary } from "./api/types";
import madeUp from "./questionnaire/fixtures/made-up.json";

export const SESSION = "s1";

export const madeUpPage = (): QuestionnairePage => structuredClone(madeUp) as unknown as QuestionnairePage;

export function message(seq: number, utterance: string | null, reply: string): Message {
  return { seq, utterance, reply, created_at: "2026-11-29T00:00:00Z" };
}

export function summary(id: string, over: Partial<SessionSummary> = {}): SessionSummary {
  return {
    id,
    created_at: "2026-11-29T15:00:00Z",
    updated_at: "2026-11-29T15:30:00Z",
    status: "active",
    questionnaire_title: "Made-up form",
    questionnaire_version: "v7",
    last_reply: "Last words",
    ...over,
  };
}

export function key(id: string, label: string): ApiKeyView {
  return { client_id: id, label, created_at: "2026-11-29T15:00:00Z" };
}
