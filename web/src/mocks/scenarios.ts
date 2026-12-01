/** The situations the mock mode can show, each as the fake server's state it starts from. */
import { madeUpPage, message, SESSION, summary } from "../testData";
import { baseState, type MockSession, type MockState, type ScenarioId } from "./state";

export type { ScenarioId };

export interface Scenario {
  /** What the picker shows. */
  label: string;
  seed(): MockState;
}

/** A session with its form; the form's own ID is the session's. */
export function session(id: string, over: Partial<MockSession> = {}): MockSession {
  const page = { ...madeUpPage(), session_id: id };
  return {
    summary: summary(id, { questionnaire_title: page.title, last_reply: over.messages?.at(-1)?.reply ?? null }),
    messages: [],
    page,
    ...over,
  };
}

/** A questionnaire under way: the greeting and two answers. */
function underWay(over: Partial<MockSession> = {}): MockSession {
  return session(SESSION, {
    messages: [
      message(1, null, "안녕하세요. 건강 문진을 시작하겠습니다. 요즘 몸 상태는 어떠세요?"),
      message(2, "요즘 괜찮아요.", "다행입니다. 지금 드시는 약이 있으신가요?"),
      message(3, "혈압약을 먹어요.", "알겠습니다. 혈압약을 드신 지는 얼마나 되셨나요?"),
    ],
    ...over,
  });
}

/** The questionnaire under way with `status`; the list's row and the form say so too. */
function stopped(status: "ended" | "aborted", reply: string): MockSession {
  const found = underWay();
  found.messages.push(message(4, "5년 됐어요.", reply));
  found.summary = { ...found.summary, status, last_reply: reply };
  const { progress } = found.page;
  if (status === "ended") found.page.progress = { ...progress, done: progress.total };
  return found;
}

/** The questionnaire under way, with its first items open to a revisit, as the server marks finished ones. */
function revisitable(): MockSession {
  const found = underWay();
  for (const item of found.page.items.slice(0, 2)) {
    item.revisitable = true;
    item.revisit_utterance = `${item.text}, 다시 답할게요.`;
  }
  return found;
}

/**
 * The ready answers (추천 응답) the fake server offers, by item of the made-up form, as the server's
 * suggestions file would; an item not here gets none.
 */
export const SUGGESTIONS: Record<string, string[]> = {
  b1: ["네, 그래요", "아니요, 그렇지 않아요", "다른 걸로 할게요"],
};

/** The app warns of the login's end five minutes before it (`sessionExpiry.ts`). */
const WARNED_S = 5 * 60;

/** Each scenario, as the picker lists it. */
export const scenarios: Record<ScenarioId, Scenario> = {
  "logged-out": {
    label: "로그인 전",
    // Logging in (the welcome page's link) leads to the questionnaire under way.
    seed: () => ({ ...baseState("logged-out"), account: "out", sessions: [underWay()] }),
  },
  "not-approved": {
    label: "승인 대기",
    seed: () => ({ ...baseState("not-approved"), account: "not-approved" }),
  },
  "login-service-down": {
    label: "로그인 서비스 연결 안 됨",
    seed: () => ({ ...baseState("login-service-down"), account: "login-service-down" }),
  },
  empty: {
    label: "빈 목록",
    seed: () => baseState("empty"),
  },
  active: {
    label: "진행 중 문진",
    seed: () => ({ ...baseState("active"), sessions: [underWay()] }),
  },
  ended: {
    label: "끝난 문진",
    seed: () => ({ ...baseState("ended"), sessions: [stopped("ended", "문진이 모두 끝났습니다. 수고하셨습니다.")] }),
  },
  aborted: {
    label: "중단된 문진",
    seed: () => ({ ...baseState("aborted"), sessions: [stopped("aborted", "다시 한 번 말씀해 주시겠어요?")] }),
  },
  "failed-turn": {
    label: "턴 실패",
    seed: () => ({ ...baseState("failed-turn"), turns: "fail", sessions: [underWay()] }),
  },
  queued: {
    label: "대기열 기다림",
    seed: () => ({ ...baseState("queued"), turns: "queue", sessions: [underWay()] }),
  },
  revisit: {
    label: "다시 답하기",
    seed: () => ({ ...baseState("revisit"), sessions: [revisitable()] }),
  },
  expiring: {
    label: "로그인이 곧 끝남 경고",
    // The idle limit: the warning comes a few seconds after the page, and 「계속 이용」 puts it off.
    seed: () => ({
      ...baseState("expiring"),
      lifetime: { expires_in_seconds: 12 * 3600, idle_timeout_seconds: WARNED_S + 3 },
      sessions: [underWay()],
    }),
  },
  expired: {
    label: "로그인 끝남",
    // A login of a few seconds: the last warning, then the end; the fake server refuses it after.
    seed: () => ({
      ...baseState("expired"),
      lifetime: { expires_in_seconds: 3, idle_timeout_seconds: 30 * 60 },
      sessions: [underWay()],
    }),
  },
};

/** The scenario of a first visit, and after "처음으로 되돌리기". */
export const DEFAULT_SCENARIO: ScenarioId = "logged-out";
