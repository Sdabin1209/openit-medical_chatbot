import type { Progress } from "../api/types";

interface Props {
  /** Finished items out of the items that apply now, as the server counts them (Q98). */
  progress: Progress;
  /** The session ended normally: the bar is full and says 완료, whatever the count. */
  finished: boolean;
}

/**
 * How far the questionnaire is. A native <progress> (role progressbar) with a constant name and the
 * visible words as its value text; the words beside it are hidden from assistive technology so they
 * are not read twice. Not a live region: the count changes with every turn, and the conversation's
 * own announcement is the one that matters then.
 */
export function ProgressBar({ progress, finished }: Props) {
  const words = finished ? "완료" : `${progress.done} / ${progress.total} 항목`;
  // A <progress> with max 0 takes max 1; with no value it is indeterminate. Both are set, so no
  // items shows as empty (0%) and an ended session as full.
  const max = Math.max(progress.total, 1);
  const value = finished ? max : Math.min(progress.done, max);
  return (
    <div className="progress">
      <span className="progress-count" aria-hidden="true">
        {words}
      </span>
      <progress className="progress-bar" aria-label="문진 진행" aria-valuetext={words} value={value} max={max} />
    </div>
  );
}
