import { useLayoutEffect, useRef, useState, type RefObject } from "react";
import { isAtBottom } from "./follow";
import type { PendingTurn, Turn } from "./useConversation";

function Bubble({ who, text }: { who: "patient" | "counselor"; text: string }) {
  return (
    <li className={`bubble bubble--${who}`}>
      <span className="visually-hidden">{who === "patient" ? "나: " : "상담원: "}</span>
      {text}
    </li>
  );
}

interface Props {
  turns: Turn[];
  pending: PendingTurn | null;
  /** False while the log is in a hidden panel: it cannot scroll then. */
  visible: boolean;
  logRef?: RefObject<HTMLDivElement | null>;
}

/**
 * The bubbles. The log follows new text only while the patient reads its end; otherwise a button
 * offers the new answer. It is not a live region: the whole reply is announced elsewhere, once.
 */
export function ChatLog({ turns, pending, visible, logRef }: Props) {
  const box = useRef<HTMLDivElement>(null);
  /** How much the counselor had said when the patient scrolled up; null while following. */
  const [left, setLeft] = useState<number | null>(null);
  const said =
    turns.reduce((total, turn) => total + turn.reply.length, 0) + (pending?.reply.length ?? 0);

  const toEnd = () => {
    const el = box.current;
    if (el !== null) el.scrollTop = el.scrollHeight;
  };

  useLayoutEffect(() => {
    if (left === null && visible) toEnd();
  }, [turns, pending, visible, left]);

  const onScroll = () => {
    const el = box.current;
    if (el === null) return;
    if (isAtBottom(el)) setLeft(null);
    else setLeft((before) => before ?? said);
  };

  return (
    <div className="chat-log-frame">
      <div
        ref={(element) => {
          box.current = element;
          if (logRef !== undefined) logRef.current = element;
        }}
        className="chat-log"
        role="region"
        aria-label="대화 내용"
        tabIndex={0}
        onScroll={onScroll}
      >
        <ol className="bubbles">
          {turns.flatMap((turn) => [
            turn.utterance === null ? null : (
              <Bubble key={`p${turn.seq}`} who="patient" text={turn.utterance} />
            ),
            <Bubble key={`c${turn.seq}`} who="counselor" text={turn.reply} />,
          ])}
          {pending !== null && pending.utterance !== null && <Bubble who="patient" text={pending.utterance} />}
          {pending !== null && pending.reply !== "" && <Bubble who="counselor" text={pending.reply} />}
        </ol>
        <p className="chat-status" role="status">
          {pending?.waiting === true ? "대기 중" : ""}
        </p>
        {pending !== null && !pending.waiting && pending.reply === "" && (
          <p className="chat-status">답을 기다리는 중입니다.</p>
        )}
      </div>
      {left !== null && said > left && (
        <button
          type="button"
          className="button chat-new"
          onClick={() => {
            toEnd();
            setLeft(null);
            // The button goes away; the focus stays in the log.
            box.current?.focus();
          }}
        >
          새 답변
        </button>
      )}
    </div>
  );
}
