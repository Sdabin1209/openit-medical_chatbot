import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api, isNotFound } from "../api/client";
import type { QuestionnairePage } from "../api/types";
import { SessionGone } from "../chat/SessionGone";
import { SessionStrip } from "../session/SessionStrip";
import { PageTitle } from "../PageTitle";
import { QuestionnaireForm } from "../questionnaire/QuestionnaireForm";
import { REVISIT_LINK_TEXT } from "../sessionStatus";

const NOTHING: Set<string> = new Set();

type State = { kind: "loading" } | { kind: "ready"; page: QuestionnairePage } | { kind: "failed" } | { kind: "gone" };

/** The result screen: the filled form alone, with the session's status and progress (Q63, Q98). */
export function FormPage() {
  const { sessionId } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let current = true;
    api<QuestionnairePage>(`/account/sessions/${encodeURIComponent(sessionId ?? "")}/questionnaire`)
      .then((page) => current && setState({ kind: "ready", page }))
      .catch((error: unknown) => current && setState({ kind: isNotFound(error) ? "gone" : "failed" }));
    return () => {
      current = false;
    };
  }, [sessionId]);

  if (state.kind === "gone") return <SessionGone />;
  const title = <PageTitle name="문진표" />;
  if (state.kind === "loading") {
    return (
      <>
        {title}
        <p role="status">불러오는 중입니다.</p>
      </>
    );
  }
  if (state.kind === "failed") {
    return (
      <>
        {title}
        <p role="alert">문진표를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</p>
        <Link to="/">문진 목록으로</Link>
      </>
    );
  }
  return (
    <>
      {title}
      <h1>문진표</h1>
      {/* The session's status, in the same strip as on the conversation screen. */}
      <SessionStrip status={state.page.status} progress={state.page.progress} />
      {/* Answering again happens in the conversation (Q97); the server says which items allow it. */}
      {state.page.items.some((item) => item.revisitable) && (
        <p>
          <Link to={`/sessions/${encodeURIComponent(sessionId ?? "")}`}>{REVISIT_LINK_TEXT}</Link>
        </p>
      )}
      <QuestionnaireForm page={state.page} highlight={NOTHING} showCurrent={false} />
    </>
  );
}
