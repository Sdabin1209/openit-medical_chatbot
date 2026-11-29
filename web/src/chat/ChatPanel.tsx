import { ChatLog } from "./ChatLog";
import { Composer } from "./Composer";
import { SessionOver } from "./SessionOver";
import type { Conversation } from "./useConversation";
import "./chat.css";

/** The conversation side: the log, what went wrong, and the box or why there is none. */
export function ChatPanel({ talk, visible }: { talk: Conversation; visible: boolean }) {
  return (
    <div className="chat">
      <ChatLog turns={talk.turns} pending={talk.pending} visible={visible} />
      {talk.notice !== null && (
        <div className="chat-notice">
          <p role="alert">{talk.notice.text}</p>
          {talk.notice.recheck && (
            <button type="button" className="button button--quiet" onClick={talk.recheck}>
              다시 확인
            </button>
          )}
        </div>
      )}
      {talk.needsStart && talk.notice?.recheck !== true && (
        <button type="button" className="button button--quiet" onClick={talk.start}>
          다시 시도
        </button>
      )}
      {talk.status === "active" ? (
        <Composer draft={talk.draft} canSend={talk.canSend} onChange={talk.setDraft} onSend={talk.send} />
      ) : (
        <SessionOver status={talk.status} />
      )}
    </div>
  );
}
