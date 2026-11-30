import { PageTitle } from "../PageTitle";
import { loginHref } from "./loginLink";
import { SignedOutFrame } from "./SignedOutFrame";

/** Replaces the whole app when the server stops accepting the login; nothing of the screen stays. */
export function ExpiredPage({ next }: { next: string }) {
  return (
    <SignedOutFrame>
      <PageTitle name="로그인이 끝남" />
      <h1>로그인이 끝났습니다</h1>
      <p role="alert">보안을 위해 화면의 내용을 지웠습니다. 다시 로그인해 주세요.</p>
      <a className="button" href={loginHref(next)}>
        다시 로그인
      </a>
    </SignedOutFrame>
  );
}
