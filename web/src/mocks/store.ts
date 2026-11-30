/**
 * The fake server's state in mock mode: the chosen scenario and its data, kept in `sessionStorage`
 * under one key (the app itself stores nothing), so that a reload keeps them.
 */
import { LOGIN_MARK } from "./loginMark";
import { DEFAULT_SCENARIO, scenarios } from "./scenarios";
import { VERSION, type MockState } from "./state";

const KEY = "openit-mock";

export function loadState(): MockState {
  const stored = sessionStorage.getItem(KEY);
  if (stored !== null) {
    try {
      const state = JSON.parse(stored) as Partial<MockState>;
      if (state.version === VERSION && typeof state.scenario === "string" && Object.hasOwn(scenarios, state.scenario)) {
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
 * a new login with the scenario's data and time limits, and the mark leaves the address before
 * the app reads it.
 */
export function takeLogin(): void {
  if (window.location.hash !== LOGIN_MARK) return;
  saveState({ ...loadState(), account: "in", endsAt: null });
  window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
}
