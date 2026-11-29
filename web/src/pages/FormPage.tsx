import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api/client";
import type { QuestionnairePage } from "../api/types";
import { QuestionnaireForm } from "../questionnaire/QuestionnaireForm";
import { STATUS_TEXT } from "../sessionStatus";

const NOTHING: Set<string> = new Set();

type State = { kind: "loading" } | { kind: "ready"; page: QuestionnairePage } | { kind: "failed" };

/** The result screen: the filled form alone, with the session's status (Q63). */
export function FormPage() {
  const { sessionId } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let current = true;
    api<QuestionnairePage>(`/account/sessions/${encodeURIComponent(sessionId ?? "")}/questionnaire`)
      .then((page) => current && setState({ kind: "ready", page }))
      .catch(() => current && setState({ kind: "failed" }));
    return () => {
      current = false;
    };
  }, [sessionId]);

  if (state.kind === "loading") return <p role="status">불러오는 중입니다.</p>;
  if (state.kind === "failed") {
    return (
      <main className="page">
        <p role="alert">문진표를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.</p>
        <Link to="/">문진 목록으로</Link>
      </main>
    );
  }
  return (
    <main className="page">
      <h1>문진표</h1>
      <p>
        상태: <strong>{STATUS_TEXT[state.page.status]}</strong>
      </p>
      <QuestionnaireForm page={state.page} highlight={NOTHING} showCurrent={false} />
    </main>
  );
}
