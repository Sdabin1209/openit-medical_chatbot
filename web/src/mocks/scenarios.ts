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
function underWay(): MockSession {
  return session(SESSION, {
    messages: [
      message(1, null, "안녕하세요. 건강 문진을 시작하겠습니다. 요즘 몸 상태는 어떠세요?"),
      message(2, "요즘 괜찮아요.", "다행입니다. 지금 드시는 약이 있으신가요?"),
      message(3, "혈압약을 먹어요.", "알겠습니다. 혈압약을 드신 지는 얼마나 되셨나요?"),
    ],
  });
}

export const scenarios: Record<ScenarioId, Scenario> = {
  "logged-out": {
    label: "로그인 전",
    // Logging in (the welcome page's link) leads to the questionnaire under way.
    seed: () => ({ ...baseState("logged-out"), account: "out", sessions: [underWay()] }),
  },
  active: {
    label: "진행 중 문진",
    seed: () => ({ ...baseState("active"), sessions: [underWay()] }),
  },
};

/** The scenario of a first visit, and after "처음으로 되돌리기". */
export const DEFAULT_SCENARIO: ScenarioId = "logged-out";
