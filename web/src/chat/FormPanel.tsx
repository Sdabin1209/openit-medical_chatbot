import { QuestionnaireForm } from "../questionnaire/QuestionnaireForm";
import type { Conversation } from "./useConversation";

/** The form side: the questionnaire as the server holds it now. */
export function FormPanel({ talk, visible }: { talk: Conversation; visible: boolean }) {
  if (talk.page === null) return null;
  return (
    <>
      {talk.formStale && (
        <div className="chat-notice">
          <p role="alert">문진표를 새로 읽지 못했습니다.</p>
          <button type="button" className="button button--quiet" onClick={talk.readForm}>
            문진표 다시 읽기
          </button>
        </div>
      )}
      <QuestionnaireForm page={talk.page} highlight={talk.changed} showCurrent={visible} />
    </>
  );
}
