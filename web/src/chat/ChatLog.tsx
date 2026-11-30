import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { BotIcon } from "../brand/BotIcon";
import { isAtBottom } from "./follow";
import type { PendingTurn, Turn } from "./useConversation";

/**
 * The counselor's face and name beside what it says. Both are for the eye: the face is decoration
 * and the name repeats the hidden speaker label, so neither is read.
 */
function FromCounselor({ children }: { children: ReactNode }) {
  return (
    <>
      <BotIcon className="speaker-avatar" />
      <div className="speaker-words">
        <p className="speaker-name" aria-hidden="true">
          문진 도우미
        </p>
        {children}
      </div>
    </>
  );
}

function Bubble({ who, text }: { who: "patient" | "counselor"; text: string }) {
  const label = <span className="visually-hidden">{who === "patient" ? "나: " : "상담원: "}</span>;
  if (who === "patient") {
    return (
      <li className="bubble bubble--patient">
        {label}
        {text}
      </li>
    );
  }
  return (
    <li className="speaker">
      <FromCounselor>
        <div className="bubble bubble--counselor">
          {label}
          {text}
        </div>
      </FromCounselor>
    </li>
  );
}

/**
 * Three dots in the counselor's place until its words come, and under them the same in words, shown
 * and read where they stand (no live region). In the queue the status line says 대기 중 instead.
 */
function Typing({ words }: { words: boolean }) {
  return (
    <div className="speaker speaker--typing">
      <FromCounselor>
        <div className="typing" aria-hidden="true">
          <span className="typing-dot" />
          <span className="typing-dot" />
          <span className="typing-dot" />
        </div>
        {words && <p className="typing-words">답을 기다리는 중입니다.</p>}
      </FromCounselor>
    </div>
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
        {pending !== null && pending.reply === "" && <Typing words={!pending.waiting} />}
        <p className="chat-status" role="status">
          {pending?.waiting === true ? "대기 중" : ""}
        </p>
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
