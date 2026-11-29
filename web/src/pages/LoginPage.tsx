import { PageTitle } from "../PageTitle";
import { loginHref } from "./loginLink";

/** Shown to a visitor who is not logged in. No automatic redirect: login asks for the password. */
export function LoginPage({ next }: { next: string }) {
  return (
    <main className="page page--narrow">
      <PageTitle name="로그인" />
      <h1>문진</h1>
      <p>이용하려면 로그인해 주세요.</p>
      <a className="button" href={loginHref(next)}>
        로그인
      </a>
    </main>
  );
}
