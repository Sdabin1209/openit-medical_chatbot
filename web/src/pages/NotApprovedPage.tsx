import { useContext } from "react";
import { LogoutContext } from "../logoutContext";
import { PageTitle } from "../PageTitle";
import { SignedOutFrame } from "./SignedOutFrame";

/** Says nothing of why: waiting for approval and a revoked approval look the same. */
export function NotApprovedPage() {
  const leave = useContext(LogoutContext);

  return (
    <SignedOutFrame>
      <PageTitle name="이용 승인 안내" />
      <h1>문진</h1>
      <p>관리자 승인 후 이용할 수 있습니다.</p>
      {/* This patient has no approved session, so the CSRF token comes from the stored login. */}
      <button type="button" className="button" onClick={() => leave(null)}>
        로그아웃
      </button>
    </SignedOutFrame>
  );
}
