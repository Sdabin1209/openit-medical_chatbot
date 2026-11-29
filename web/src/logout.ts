import { ApiProblem, api } from "./api/client";
import { replaceLocation } from "./navigate";

/** Ends the login on the server, then opens `/` as a new document so no conversation stays in memory. */
export async function logout(csrf: string): Promise<void> {
  await api<void>("/auth/logout", { method: "POST", csrf });
  replaceLocation("/");
}

const CSRF_PROBLEM = "/problems/csrf";

/** What to tell the patient when logout failed. A stale CSRF token never works on retry. */
export function logoutFailure(error: unknown): string {
  if (error instanceof ApiProblem && error.type === CSRF_PROBLEM) {
    return "화면이 오래되었습니다. 페이지를 새로고침한 뒤 다시 로그아웃해 주세요.";
  }
  return "로그아웃하지 못했습니다. 다시 시도해 주세요.";
}
