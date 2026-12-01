import { useEffect, useRef } from "react";
import { ChatLog } from "./ChatLog";
import { Composer } from "./Composer";
import { SessionOver } from "./SessionOver";
import { Suggestions } from "./Suggestions";
import type { Conversation } from "./useConversation";
import "./chat.css";

interface Props {
  talk: Conversation;
  visible: boolean;
  /** Counts the requests to bring the focus here (a revisit was sent from the form); 0: none yet. */
  focusRequests: number;
}

/** The conversation side: the log, what went wrong, and the box or why there is none. */
export function ChatPanel({ talk, visible, focusRequests }: Props) {
  const box = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);

  /** A focus request went to the log because there was no box yet: the box takes it when it comes. */
  const awaitingBox = useRef(false);

  // To the box, where the answer goes; to the log while there is no box (an ended session).
  useEffect(() => {
    if (focusRequests === 0) return;
    awaitingBox.current = box.current === null;
    (box.current ?? log.current)?.focus();
  }, [focusRequests]);

  // A revisit made an ended session active again: the box has just come, and the answer goes there.
  const active = talk.status === "active";
  useEffect(() => {
    if (!active || !awaitingBox.current) return;
    awaitingBox.current = false;
    box.current?.focus();
  }, [active]);

  // A chip that waits keeps the focus, so its reason can be heard; the chips go when the turn is
  // saved. The focus they had goes to the box, where the answer goes, not to the page.
  const chipsHadFocus = useRef(false);
  const { suggestions } = talk;
  useEffect(() => {
    if (!chipsHadFocus.current || document.activeElement !== document.body) return;
    chipsHadFocus.current = false;
    box.current?.focus();
  }, [suggestions]);

  /** These buttons go away (or are disabled) once pressed: the focus goes to the box. */
  const then = (act: () => void) => () => {
    box.current?.focus();
    act();
  };

  return (
    <div className="chat">
      <ChatLog turns={talk.turns} pending={talk.pending} visible={visible} logRef={log} />
      {talk.notice !== null && (
        <div className="chat-notice">
          <p role="alert">{talk.notice.text}</p>
          {talk.notice.recheck && (
            <button
              type="button"
              className="button button--quiet"
              disabled={talk.reading}
              onClick={then(talk.recheck)}
            >
              다시 확인
            </button>
          )}
        </div>
      )}
      {talk.reading && talk.pending === null && <p className="chat-status">다시 읽는 중입니다.</p>}
      {talk.needsStart && talk.notice?.recheck !== true && (
        <button type="button" className="button button--quiet" onClick={then(talk.start)}>
          다시 시도
        </button>
      )}
      {/* One child of the column, so the empty end region adds no gap under the box. */}
      <div>
        {talk.status === "active" && (
          <div
            onFocus={() => (chipsHadFocus.current = true)}
            // Focus that moves elsewhere is no longer theirs; focus lost with a removed chip still is.
            onBlur={(event) => {
              if (event.relatedTarget !== null) chipsHadFocus.current = false;
            }}
          >
            <Suggestions
              texts={talk.suggestions}
              blocked={talk.suggestionBlock}
              onPick={(text) => then(() => talk.suggest(text))()}
            />
          </div>
        )}
        {talk.status === "active" && (
          <Composer
            boxRef={box}
            draft={talk.draft}
            canSend={talk.canSend}
            onChange={talk.setDraft}
            onSend={talk.send}
          />
        )}
        <SessionOver status={talk.status} />
      </div>
    </div>
  );
}
