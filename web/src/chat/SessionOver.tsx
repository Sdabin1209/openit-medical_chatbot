import type { SessionStatus } from "../sessionStatus";
import { NewSessionButton } from "./NewSessionButton";

const WHY: Record<Exclude<SessionStatus, "active">, string> = {
  ended: "문진이 끝났습니다",
  aborted: "답을 거듭 만들지 못해 문진이 중단되었습니다. 저장된 답은 문진표에 남아 있습니다.",
  closed: "문진표가 바뀌어 닫힌 문진입니다. 저장된 답만 문진표에서 볼 수 있습니다.",
};

/** Stands where the box was once nothing more can be said. */
export function SessionOver({ status }: { status: Exclude<SessionStatus, "active"> }) {
  return (
    <div className="session-over">
      {/* A stop is unexpected: say it at once. */}
      <p role={status === "aborted" ? "alert" : "status"}>{WHY[status]}</p>
      {status === "aborted" && <NewSessionButton />}
    </div>
  );
}
