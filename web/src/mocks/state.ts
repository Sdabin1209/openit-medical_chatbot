/**
 * The shape of the fake server's state in mock mode, and the fresh one every scenario starts from.
 * Nothing of the mock layer is imported here: the scenarios and the store both build on it.
 */
import type { AccountSessionInfo, ApiKeyView, Message, QuestionnairePage, SessionSummary } from "../api/types";

export type ScenarioId = string;

/** Raised when the shape below changes: an older stored state is then seeded again. */
export const VERSION = 2;

/** Whom the fake server sees: logged in, not, waiting for approval, or with the login service down. */
export type Account = "in" | "out" | "not-approved" | "login-service-down";

/** How the fake server answers a turn or a revisit: the reply, a failure, or the reply after a wait in the queue. */
export type TurnWay = "answer" | "fail" | "queue";

export interface MockSession {
  summary: SessionSummary;
  messages: Message[];
  page: QuestionnairePage;
}

export interface MockState {
  version: typeof VERSION;
  scenario: ScenarioId;
  account: Account;
  /** The login's CSRF token; a request that changes something must send it. */
  csrf: string;
  /** The login's time limits; `expires_in_seconds` counts from the login's first reading. */
  lifetime: Pick<AccountSessionInfo, "expires_in_seconds" | "idle_timeout_seconds">;
  /**
   * When the login ends (ms since the epoch), set at its first reading; null before. From then on
   * the fake server refuses it (401), as the server does.
   */
  endsAt: number | null;
  turns: TurnWay;
  /** Newest first, as the server lists them. */
  sessions: MockSession[];
  keys: ApiKeyView[];
  /** Numbers the sessions and keys made in mock mode. */
  made: number;
}

/** A fresh state; the scenarios start from it. */
export function baseState(scenario: ScenarioId): MockState {
  return {
    version: VERSION,
    scenario,
    account: "in",
    csrf: "mock-csrf",
    lifetime: { expires_in_seconds: 12 * 3600, idle_timeout_seconds: 30 * 60 },
    endsAt: null,
    turns: "answer",
    sessions: [],
    keys: [],
    made: 0,
  };
}
