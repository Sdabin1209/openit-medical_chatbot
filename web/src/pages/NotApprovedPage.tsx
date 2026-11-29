import { useContext } from "react";
import { api } from "../api/client";
import { endLogin } from "../logout";
import { LogoutFailedContext } from "../logoutFailed";
import { PageTitle } from "../PageTitle";

/** Says nothing of why: waiting for approval and a revoked approval look the same. */
export function NotApprovedPage() {
  const failed = useContext(LogoutFailedContext);

  async function leave() {
    let csrf: string | null = null;
    try {
      // This patient has no approved session, so the CSRF token comes from the stored login.
      csrf = (await api<{ csrf_token: string }>("/auth/session")).csrf_token;
    } catch {
      // `endLogin` asks again, and handles a login that is gone.
    }
    try {
      await endLogin(csrf);
    } catch (error) {
      failed({ csrf, error });
    }
  }

  return (
    <main className="page page--narrow">
      <PageTitle name="이용 승인 안내" />
      <h1>문진</h1>
      <p>관리자 승인 후 이용할 수 있습니다.</p>
      <button type="button" className="button" onClick={() => void leave()}>
        로그아웃
      </button>
    </main>
  );
}
