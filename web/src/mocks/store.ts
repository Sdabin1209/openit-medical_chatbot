/**
 * The fake server's state in mock mode: the chosen scenario and its data, kept in `sessionStorage`
 * under one key (the app itself stores nothing), so that a reload keeps them.
 */
import type { AccountSessionInfo, ApiKeyView, Message, QuestionnairePage, SessionSummary } from "../api/types";
import { LOGIN_MARK } from "./loginMark";
import { DEFAULT_SCENARIO, scenarios, type ScenarioId } from "./scenarios";

const KEY = "openit-mock";
/** Raised when the shape below changes: an older stored state is then seeded again. */
const VERSION = 1;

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

export function loadState(): MockState {
  const stored = sessionStorage.getItem(KEY);
  if (stored !== null) {
    try {
      const state = JSON.parse(stored) as Partial<MockState>;
      if (state.version === VERSION && typeof state.scenario === "string" && state.scenario in scenarios) {
        return state as MockState;
      }
    } catch {
      // Not ours, or broken: seed again.
    }
  }
  return scenarios[DEFAULT_SCENARIO]!.seed();
}

export function saveState(state: MockState): void {
  sessionStorage.setItem(KEY, JSON.stringify(state));
}

/** Back to the default scenario's data at the next read. */
export function resetState(): void {
  sessionStorage.removeItem(KEY);
}

/**
 * The page the dev server's `/auth/login` sent the browser back to: the visitor is logged in now,
 * with the scenario's data, and the mark leaves the address before the app reads it.
 */
export function takeLogin(): void {
  if (window.location.hash !== LOGIN_MARK) return;
  saveState({ ...loadState(), account: "in" });
  window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
}
