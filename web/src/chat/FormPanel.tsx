import { QuestionnaireForm } from "../questionnaire/QuestionnaireForm";
import type { Conversation } from "./useConversation";

interface Props {
  talk: Conversation;
  visible: boolean;
  /** Asks to answer a finished item again; true when it was sent. */
  onRevisit(itemId: string): boolean;
}

/** The form side: the questionnaire as the server holds it now. */
export function FormPanel({ talk, visible, onRevisit }: Props) {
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
      <QuestionnaireForm
        page={talk.page}
        highlight={talk.changed}
        showCurrent={visible}
        revisits={{ enabled: talk.canRevisit, onRevisit }}
      />
    </>
  );
}
