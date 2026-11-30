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
 * The line under the brand bar on the session screens and the start screen (the mockup's way of
 * saying it). Only an ended session has finished its answers; the others say what stopped them.
 * None names a topic of the questionnaire: that is the questionnaire data's to say (ADR 0018).
 */
export const STATUS_LINE: Record<SessionStatus, string> = {
  active: "문진을 함께 작성하고 있어요",
  ended: "답변 정리를 마쳤어요",
  aborted: "문진이 중단되었어요",
  closed: "문진이 닫혔어요",
};

/** The same line on the start screen, before any session. */
export const READY_LINE = "문진을 시작할 준비가 되었어요";

/**
 * The list's link to an ended session's conversation. The list cannot tell whether an item can
 * still be answered again (the version may no longer be active); the result page can, and says so.
 */
export const CONVERSATION_LINK_TEXT = "대화 보기";

/**
 * The link from the result page to the conversation screen, where a finished item can be
 * answered again (Q97). An ended session has no "이어 하기", so this is its way back.
 */
export const REVISIT_LINK_TEXT = "대화 보기·다시 답하기";
