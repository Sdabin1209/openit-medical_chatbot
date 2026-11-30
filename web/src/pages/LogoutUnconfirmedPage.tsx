import { useState } from "react";
import { endLogin, isStaleToken } from "../logout";
import { replaceLocation } from "../navigate";
import { PageTitle } from "../PageTitle";
import { SignedOutFrame } from "./SignedOutFrame";

interface Props {
  /** The token of the login to end, or null when it could not be read. */
  csrf: string | null;
  /** The token no longer matches the session: trying again with it cannot work. */
  stale: boolean;
}

/** Replaces the whole app after a logout the server did not confirm; nothing of the screen stays. */
export function LogoutUnconfirmedPage({ csrf, stale }: Props) {
  const [trying, setTrying] = useState(false);
  const [failedAgain, setFailedAgain] = useState(false);
  /** A retry may be the first to learn that the token no longer matches. */
  const [learnt, setLearnt] = useState(false);
  const reload = stale || learnt;

  async function again() {
    setTrying(true);
    setFailedAgain(false);
    try {
      await endLogin(csrf);
    } catch (error) {
      if (isStaleToken(error)) setLearnt(true);
      else setFailedAgain(true);
    }
    setTrying(false);
  }

  return (
    <SignedOutFrame>
      <PageTitle name="로그아웃을 확인하지 못함" />
      <h1>로그아웃을 확인하지 못했습니다</h1>
      <p role="alert">
        화면의 내용은 지웠습니다. 다만 서버에서 로그아웃되었는지 확인하지 못했습니다.{" "}
        {reload
          ? "화면이 오래되었습니다. 새로고침한 뒤 다시 로그아웃해 주세요."
          : "연결을 확인한 뒤 다시 로그아웃해 주세요."}
      </p>
      <p role="status">{failedAgain ? "아직 로그아웃하지 못했습니다. 잠시 뒤에 다시 시도해 주세요." : ""}</p>
      {reload ? (
        <button type="button" className="button" onClick={() => replaceLocation("/")}>
          새로고침
        </button>
      ) : (
        <button
          type="button"
          className="button"
          aria-disabled={trying}
          aria-describedby={trying ? "logout-trying" : undefined}
          onClick={() => !trying && void again()}
        >
          다시 로그아웃
        </button>
      )}
      {/* Why the retry waits: it keeps its focus, so it says so. Outside the choice above, so that
          the one button element stays and keeps the focus when it turns into 새로고침. */}
      {!reload && trying && (
        <span id="logout-trying" hidden>
          로그아웃하는 중입니다.
        </span>
      )}
    </SignedOutFrame>
  );
}
