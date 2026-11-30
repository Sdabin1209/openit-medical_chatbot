import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ApiProblem, api } from "../api/client";
import type { SessionSummary } from "../api/types";
import { useSession } from "../auth";
import { BotIcon } from "../brand/BotIcon";
import { NewSessionButton } from "../chat/NewSessionButton";
import { SessionStrip } from "../chat/SessionStrip";
import { ConfirmDialog } from "../ConfirmDialog";
import { PageTitle } from "../PageTitle";
import { CONVERSATION_LINK_TEXT, STATUS_TEXT } from "../sessionStatus";
import { kst } from "../time";
import "./pages.css";

type Load = { kind: "loading" } | { kind: "ready"; sessions: SessionSummary[] } | { kind: "failed" };

/**
 * The start screen (the mockup's: the counselor, the title, what it does, a large start button) and
 * below it the patient's sessions: continue, go back to an ended one's conversation, look at the
 * form, delete.
 */
export function SessionsPage() {
  const { csrf } = useSession();
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [asking, setAsking] = useState<SessionSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteFailed, setDeleteFailed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const [removed, setRemoved] = useState(0);

  useEffect(() => {
    let current = true;
    api<SessionSummary[]>("/account/sessions")
      .then((sessions) => current && setLoad({ kind: "ready", sessions }))
      .catch(() => current && setLoad({ kind: "failed" }));
    return () => {
      current = false;
    };
  }, []);

  // The row that held focus is gone: the heading above the list takes it.
  useEffect(() => {
    if (removed > 0) heading.current?.focus();
  }, [removed]);

  async function remove(session: SessionSummary) {
    setDeleting(true);
    setDeleteFailed(false);
    try {
      try {
        await api(`/account/sessions/${encodeURIComponent(session.id)}`, { method: "DELETE", csrf });
      } catch (error) {
        // Already gone (deleted elsewhere): the list should say so too.
        if (!(error instanceof ApiProblem && error.status === 404)) throw error;
      }
      setLoad((was) =>
        was.kind === "ready" ? { kind: "ready", sessions: was.sessions.filter((s) => s.id !== session.id) } : was,
      );
      setRemoved((n) => n + 1);
    } catch {
      setDeleteFailed(true);
    } finally {
      setDeleting(false);
      setAsking(null);
    }
  }

  return (
    <>
      <PageTitle name="문진 목록" />
      <SessionStrip status={null} />
      <div className="start">
        <BotIcon className="start-icon" size={88} />
        <h1 className="start-title">건강 문진 도우미</h1>
        <p className="start-text">
          AI와 대화하며 생활 습관 문진을 작성해요.
          <br />
          말하듯 편하게 답해 주세요.
        </p>
        <NewSessionButton className="button--start" />
      </div>
      <h2 ref={heading} tabIndex={-1}>
        문진 목록
      </h2>
      {deleteFailed && <p role="alert">문진을 삭제하지 못했습니다. 잠시 뒤에 다시 시도해 주세요.</p>}
      {load.kind === "loading" && <p role="status">불러오는 중입니다.</p>}
      {load.kind === "failed" && <p role="alert">문진 목록을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>}
      {load.kind === "ready" && load.sessions.length === 0 && <p>아직 문진이 없습니다.</p>}
      {load.kind === "ready" && load.sessions.length > 0 && (
        <ul className="rows">
          {load.sessions.map((session) => {
            const when = kst(session.created_at);
            const hidden = <span className="visually-hidden"> ({when})</span>;
            return (
              <li key={session.id} className="row">
                <p className="row-title">
                  <time dateTime={session.created_at}>{when}</time>
                  <strong className="row-status">{STATUS_TEXT[session.status]}</strong>
                </p>
                <p className="row-meta">
                  {session.questionnaire_title} {session.questionnaire_version}
                </p>
                {session.last_reply !== null && <p className="row-reply">{session.last_reply}</p>}
                <div className="row-actions">
                  {session.status === "active" && (
                    <Link className="button" to={`/sessions/${encodeURIComponent(session.id)}`}>
                      이어 하기{hidden}
                    </Link>
                  )}
                  {session.status === "ended" && (
                    <Link className="button button--quiet" to={`/sessions/${encodeURIComponent(session.id)}`}>
                      {CONVERSATION_LINK_TEXT}
                      {hidden}
                    </Link>
                  )}
                  <Link className="button button--quiet" to={`/sessions/${encodeURIComponent(session.id)}/form`}>
                    문진표 보기{hidden}
                  </Link>
                  <button type="button" className="button button--quiet" onClick={() => setAsking(session)}>
                    삭제{hidden}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {asking !== null && (
        <ConfirmDialog
          title="이 문진을 삭제할까요?"
          confirmLabel="삭제"
          busy={deleting}
          onConfirm={() => void remove(asking)}
          onCancel={() => setAsking(null)}
        >
          <p>
            {kst(asking.created_at)}에 시작한 문진과 그 대화, 문진표가 지워지며 되돌릴 수 없습니다.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}
