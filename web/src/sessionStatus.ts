import type { components } from "./api/schema";

export type SessionStatus = components["schemas"]["SessionStatus"];

/** What each status of a session is called on screen. */
export const STATUS_TEXT: Record<SessionStatus, string> = {
  active: "진행 중",
  ended: "완료",
  aborted: "중단됨",
  closed: "닫힘",
};
