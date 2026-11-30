import type { components } from "./api/schema";

export type SessionStatus = components["schemas"]["SessionStatus"];

/** What each status of a session is called on screen. */
export const STATUS_TEXT: Record<SessionStatus, string> = {
  active: "진행 중",
  ended: "끝남",
  aborted: "중단",
  closed: "닫힘",
};

/**
 * The link from the list and the result page to the conversation screen, where a finished item can be
 * answered again (Q97). An ended session has no "이어 하기", so this is its way back.
 */
export const REVISIT_LINK_TEXT = "대화 보기·다시 답하기";
