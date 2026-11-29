import { ApiProblem, api } from "./api/client";
import { replaceLocation } from "./navigate";
import { tellOtherTabs } from "./sessionChannel";

/**
 * Ends the login on the server, tells the other tabs, then opens `/` as a new document so no
 * conversation stays in memory.
 */
export async function logout(csrf: string): Promise<void> {
  await api<void>("/auth/logout", { method: "POST", csrf });
  tellOtherTabs({ type: "logout" });
  replaceLocation("/");
}

/** `logout`, reading the stored login's token first when the screen holds none. */
export async function endLogin(csrf: string | null): Promise<void> {
  let token = csrf;
  if (token === null) {
    try {
      token = (await api<{ csrf_token: string }>("/auth/session")).csrf_token;
    } catch (error) {
      // No stored login any more: nothing is left to end.
      if (error instanceof ApiProblem && error.status === 401) {
        tellOtherTabs({ type: "logout" });
        replaceLocation("/");
        return;
      }
      throw error;
    }
  }
  await logout(token);
}

const CSRF_PROBLEM = "/problems/csrf";

/** A token that no longer matches never works on retry. */
export const isStaleToken = (error: unknown): boolean =>
  error instanceof ApiProblem && error.type === CSRF_PROBLEM;
