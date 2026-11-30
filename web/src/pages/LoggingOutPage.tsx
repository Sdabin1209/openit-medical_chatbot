import { PageTitle } from "../PageTitle";
import { SignedOutFrame } from "./SignedOutFrame";

/** Replaces the whole app while a logout waits for the server; nothing of the screen stays. */
export function LoggingOutPage() {
  return (
    <SignedOutFrame>
      <PageTitle name="로그아웃 중" />
      <h1>로그아웃</h1>
      <p role="status">화면의 내용을 지웠습니다. 로그아웃하는 중입니다.</p>
    </SignedOutFrame>
  );
}
