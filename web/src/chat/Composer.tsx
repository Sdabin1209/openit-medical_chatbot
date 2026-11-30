import { useId, useRef, type KeyboardEvent, type RefObject } from "react";
import { MAX_LENGTH } from "./useConversation";

interface Props {
  draft: string;
  canSend: boolean;
  onChange(text: string): void;
  onSend(): void;
  boxRef?: RefObject<HTMLTextAreaElement | null>;
}

const count = (n: number): string => n.toLocaleString("ko-KR");

/** The box for the patient's words. Enter sends, Shift+Enter breaks the line. */
export function Composer({ draft, canSend, onChange, onSend, boxRef }: Props) {
  const id = useId();
  const own = useRef<HTMLTextAreaElement>(null);
  const box = boxRef ?? own;
  const length = [...draft].length;
  const tooLong = length > MAX_LENGTH;

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey) return;
    // The Enter that ends a Korean syllable belongs to the input method. Safari reports it after
    // composition has ended, with key code 229.
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    onSend();
  }

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        // The button is disabled while the turn runs; the focus would fall to the page.
        box.current?.focus();
        onSend();
      }}
    >
      <label htmlFor={`${id}-words`} className="visually-hidden">
        보낼 말
      </label>
      <textarea
        ref={box}
        id={`${id}-words`}
        className="composer-box"
        rows={3}
        value={draft}
        aria-describedby={`${id}-count`}
        aria-invalid={tooLong}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <p id={`${id}-count`} className="composer-count">
        {`${count(length)} / ${count(MAX_LENGTH)}자${tooLong ? " (너무 깁니다)" : ""}`}
      </p>
      <button type="submit" className="button composer-send" disabled={!canSend}>
        보내기
      </button>
    </form>
  );
}
