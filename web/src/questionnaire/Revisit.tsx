/**
 * Answering a finished item again (Q97): the button on the item's row, and the confirmation it opens
 * beside the row. Only the confirmation's own button asks for the revisit; pressing the row's button
 * shows the current answer and nothing else.
 */
import { useEffect, useId, useRef, type Ref } from "react";
import type { QuestionnairePage } from "../api/types";
import { FieldCell } from "./fields";

export type ItemView = QuestionnairePage["items"][number];

const NOTHING = new Set<string>();

/** The item as the paper shows it: its number and its text. */
const nameOf = (item: ItemView): string => `${item.prefix}번 ${item.text}`;

/**
 * Why the buttons wait. They wait while a turn or a revisit runs, while its outcome is read, after
 * an abort and on a session that no longer takes answers; the form knows only that they wait, so
 * the words say no more than that.
 */
const WAIT_REASON = "지금은 누를 수 없습니다.";

interface ButtonProps {
  item: ItemView;
  /** Its confirmation is open. */
  expanded: boolean;
  /** The id of the confirmation. */
  controls: string;
  enabled: boolean;
  onPress(): void;
  buttonRef: Ref<HTMLButtonElement>;
}

/**
 * The row's button. It stays focusable while it waits (`aria-disabled`), so the focus has somewhere to
 * return to. Its name says which item, for a screen reader that hears it apart from the row.
 */
export function RevisitButton({ item, expanded, controls, enabled, onPress, buttonRef }: ButtonProps) {
  const reason = useId();
  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="button button--quiet revisit-button"
        aria-expanded={expanded}
        aria-controls={expanded ? controls : undefined}
        aria-disabled={!enabled}
        aria-describedby={enabled ? undefined : reason}
        onClick={onPress}
      >
        <span className="visually-hidden">{nameOf(item)}</span> 다시 답하기
      </button>
      {/* The row has no room for it: only the button's description reads it. */}
      {!enabled && (
        <span id={reason} hidden>
          {WAIT_REASON}
        </span>
      )}
    </>
  );
}

interface ConfirmProps {
  item: ItemView;
  id: string;
  enabled: boolean;
  onConfirm(): void;
  onClose(): void;
}

/** The question beside the row: the item's current answer, then go on or close. Escape closes it. */
export function RevisitConfirm({ item, id, enabled, onConfirm, onClose }: ConfirmProps) {
  const box = useRef<HTMLDivElement>(null);
  const own = useId();

  // The focus comes here, not to the button that sends: a second press of Enter must not send.
  useEffect(() => box.current?.focus(), []);

  return (
    <div
      ref={box}
      id={id}
      className="revisit-confirm"
      role="group"
      aria-labelledby={`${own}-title`}
      tabIndex={-1}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        onClose();
      }}
    >
      <p id={`${own}-title`} className="revisit-title">
        <span className="revisit-name">{nameOf(item)}</span> 이 문항을 다시 답할까요?
      </p>
      <p id={`${own}-answer`} className="revisit-label">
        지금 답
      </p>
      <ul className="revisit-answer" aria-labelledby={`${own}-answer`}>
        {item.fields.map((field) => (
          <li key={field.key}>
            {field.group !== null && <span className="field-label">{field.group.label}</span>}
            <FieldCell field={field} highlight={NOTHING} inCell={false} showLabel />
          </li>
        ))}
      </ul>
      <p className="revisit-note">상담원이 이 문항을 다시 묻습니다. 답하고 나면 남은 문항으로 이어집니다.</p>
      {!enabled && (
        <p id={`${own}-wait`} className="revisit-wait">
          {WAIT_REASON}
        </p>
      )}
      <div className="revisit-actions">
        <button
          type="button"
          className="button"
          aria-disabled={!enabled}
          aria-describedby={enabled ? undefined : `${own}-wait`}
          onClick={() => enabled && onConfirm()}
        >
          이 문항 다시 답하기
        </button>
        <button type="button" className="button button--quiet" onClick={onClose}>
          닫기
        </button>
      </div>
    </div>
  );
}
