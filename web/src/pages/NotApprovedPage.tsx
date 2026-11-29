import { useState } from "react";
import { api } from "../api/client";
import { logout } from "../logout";

/** Says nothing of why: waiting for approval and a revoked approval look the same. */
export function NotApprovedPage() {
  const [failed, setFailed] = useState(false);

  async function leave() {
    setFailed(false);
    try {
      // This patient has no approved session, so the CSRF token comes from the stored login.
      const { csrf_token } = await api<{ csrf_token: string }>("/auth/session");
      await logout(csrf_token);
    } catch {
      setFailed(true);
    }
  }

  return (
    <main className="page page--narrow">
      <h1>문진</h1>
      <p>관리자 승인 후 이용할 수 있습니다.</p>
      {failed && <p role="alert">로그아웃하지 못했습니다. 다시 시도해 주세요.</p>}
      <button type="button" className="button" onClick={() => void leave()}>
        로그아웃
      </button>
    </main>
  );
}
