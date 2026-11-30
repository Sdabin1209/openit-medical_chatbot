import type { Progress } from "../api/types";
import { READY_LINE, STATUS_LINE, type SessionStatus } from "../sessionStatus";
import { ProgressBar } from "./ProgressBar";
import "./sessionStrip.css";

interface Props {
  /** The session's status; null on the start screen, before any session. */
  status: SessionStatus | null;
  /** The form's count; null while the form has not been read (no bar then). */
  progress?: Progress | null;
}

/**
 * The line under the brand bar on the session screens and the start screen: what is happening in a
 * few words, and how far the questionnaire is. The screens draw it themselves, from the form they
 * read, so the Shell needs to know nothing of sessions.
 */
export function SessionStrip({ status, progress = null }: Props) {
  return (
    <div className="session-strip">
      <p className="strip-status">
        <span className="strip-dot" aria-hidden="true" />
        {status === null ? READY_LINE : STATUS_LINE[status]}
      </p>
      {status !== null && progress !== null && <ProgressBar progress={progress} finished={status === "ended"} />}
    </div>
  );
}
