import { useEffect, useRef } from "react";
import type { SessionStatus } from "../sessionStatus";
import { NewSessionButton } from "./NewSessionButton";

const WHY: Record<Exclude<SessionStatus, "active">, string> = {
  ended: "문진이 끝났습니다",
  aborted: "답을 거듭 만들지 못해 문진이 중단되었습니다. 저장된 답은 문진표에 남아 있습니다.",
  closed: "문진표가 바뀌어 닫힌 문진입니다. 저장된 답만 문진표에서 볼 수 있습니다.",
};

/**
 * Stands where the box was once nothing more can be said. Its status region is always on the page,
 * empty while the session is active: a region added together with its text is often not read out.
 */
export function SessionOver({ status }: { status: SessionStatus }) {
  const message = useRef<HTMLParagraphElement>(null);
  const wasActive = useRef(false);

  useEffect(() => {
    // Only when it takes the box's place: the focus was there, or on its way there.
    if (status === "active") wasActive.current = true;
    else if (wasActive.current) {
      wasActive.current = false;
      message.current?.focus();
    }
  }, [status]);

  return (
    <div className="session-over">
      <p ref={message} className="session-end" role="status" tabIndex={-1}>
        {status === "active" ? "" : WHY[status]}
      </p>
      {status === "aborted" && <NewSessionButton />}
    </div>
  );
}
