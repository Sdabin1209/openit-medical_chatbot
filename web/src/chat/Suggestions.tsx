/**
 * Ready answers to the item being asked (추천 응답, ADR 0020): chips above the box; pressing one sends
 * its words as the patient's. They are help only: with none, nothing is drawn.
 */
import { useId } from "react";
import "./suggestions.css";

/** Why the chips cannot be pressed now: a turn or a reading runs, or the box holds words; null when they can. */
export type SuggestionBlock = "waiting" | "typed" | null;

const REASONS: Record<Exclude<SuggestionBlock, null>, string> = {
  waiting: "지금은 누를 수 없습니다.",
  typed: "입력칸을 비우면 누를 수 있습니다.",
};

interface Props {
  texts: string[];
  blocked: SuggestionBlock;
  onPick(text: string): void;
}

/**
 * A waiting chip stays focusable (`aria-disabled`), so its reason can be heard on it. The reason about
 * the box is shown, since the patient can act on it; while a turn runs the dots say enough on screen.
 */
export function Suggestions({ texts, blocked, onPick }: Props) {
  const id = useId();
  if (texts.length === 0) return null;
  const reason = blocked === null ? null : `${id}-why`;
  return (
    <div className="suggestions" role="group" aria-labelledby={`${id}-label`}>
      <p id={`${id}-label`} className="suggestions-label">
        이렇게 답해 볼 수 있어요
      </p>
      <ul className="suggestions-list">
        {texts.map((text, index) => (
          <li key={`${index}:${text}`}>
            <button
              type="button"
              className="suggestion"
              aria-disabled={blocked !== null}
              aria-describedby={reason ?? undefined}
              onClick={() => {
                if (blocked === null) onPick(text);
              }}
            >
              {text}
            </button>
          </li>
        ))}
      </ul>
      {blocked !== null && (
        <p id={reason!} className="suggestions-why" hidden={blocked === "waiting"}>
          {REASONS[blocked]}
        </p>
      )}
    </div>
  );
}
