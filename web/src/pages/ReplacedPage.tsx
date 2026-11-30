import { replaceLocation } from "../navigate";
import { PageTitle } from "../PageTitle";
import { SignedOutFrame } from "./SignedOutFrame";

/**
 * Replaces the whole app once a newer login has taken this screen's place: nothing it sends can
 * succeed. A reload of `next` picks up the newer login.
 */
export function ReplacedPage({ next }: { next: string }) {
  // Only a path on this site is reloaded: `//host` and `scheme:` forms would leave it.
  const target = next.startsWith("/") && !next.startsWith("//") ? next : "/";
  return (
    <SignedOutFrame>
      <PageTitle name="화면이 오래됨" />
      <h1>화면이 오래되었습니다</h1>
      <p role="alert">다시 로그인한 뒤라 이 화면은 더 쓸 수 없어 내용을 지웠습니다. 새로고침해 주세요.</p>
      <button type="button" className="button" onClick={() => replaceLocation(target)}>
        새로고침
      </button>
    </SignedOutFrame>
  );
}
