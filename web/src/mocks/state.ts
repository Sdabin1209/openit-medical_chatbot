/**
 * The shape of the fake server's state in mock mode, and the fresh one every scenario starts from.
 * Nothing of the mock layer is imported here: the scenarios and the store both build on it.
 */
import type { AccountSessionInfo, ApiKeyView, Message, QuestionnairePage, SessionSummary } from "../api/types";

export type ScenarioId = string;

/** Raised when the shape below changes: an older stored state is then seeded again. */
export const VERSION = 1;

/** Whom the fake server sees: logged in, not, waiting for approval, or with the login service down. */
export type Account = "in" | "out" | "not-approved" | "login-service-down";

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
  /** What `GET /account/session` tells of the login's time limits. */
  lifetime: Pick<AccountSessionInfo, "expires_in_seconds" | "idle_timeout_seconds">;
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
    sessions: [],
    keys: [],
    made: 0,
  };
}
