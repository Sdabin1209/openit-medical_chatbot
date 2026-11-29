import { useState } from "react";
import { ApiProblem, api } from "../api/client";
import { logout, logoutFailure } from "../logout";
import { replaceLocation } from "../navigate";

/** Says nothing of why: waiting for approval and a revoked approval look the same. */
export function NotApprovedPage() {
  const [failure, setFailure] = useState<string | null>(null);

  async function leave() {
    setFailure(null);
    try {
      // This patient has no approved session, so the CSRF token comes from the stored login.
      const { csrf_token } = await api<{ csrf_token: string }>("/auth/session");
      await logout(csrf_token);
    } catch (error) {
      // No stored login any more: nothing is left to end.
      if (error instanceof ApiProblem && error.status === 401) {
        replaceLocation("/");
        return;
      }
      setFailure(logoutFailure(error));
    }
  }

  return (
    <main className="page page--narrow">
      <h1>문진</h1>
      <p>관리자 승인 후 이용할 수 있습니다.</p>
      {failure !== null && <p role="alert">{failure}</p>}
      <button type="button" className="button" onClick={() => void leave()}>
        로그아웃
      </button>
    </main>
  );
}
