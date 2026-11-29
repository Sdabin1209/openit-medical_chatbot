import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { PageTitle } from "../PageTitle";

/** Stands where a questionnaire was that the server no longer has (deleted elsewhere, say). */
export function SessionGone() {
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    // What held the focus is gone with the rest.
    heading.current?.focus();
  }, []);

  return (
    <>
      <PageTitle name="없는 문진" />
      <h1 ref={heading} tabIndex={-1}>
        이 문진은 없습니다
      </h1>
      <p>삭제되었거나 볼 수 없는 문진입니다.</p>
      <Link to="/">문진 목록으로</Link>
    </>
  );
}
