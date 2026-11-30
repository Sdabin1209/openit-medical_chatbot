import { PageTitle } from "../PageTitle";
import { loginHref } from "./loginLink";
import { SignedOutFrame } from "./SignedOutFrame";

/** Where a login that did not finish lands (outside the login gate). */
export function LoginErrorPage() {
  return (
    <SignedOutFrame>
      <PageTitle name="로그인을 마치지 못함" />
      <h1>로그인을 마치지 못했습니다</h1>
      <p>로그인하는 중에 문제가 생겼습니다. 처음부터 다시 로그인해 주세요.</p>
      <a className="button" href={loginHref("/")}>
        다시 로그인
      </a>
    </SignedOutFrame>
  );
}
