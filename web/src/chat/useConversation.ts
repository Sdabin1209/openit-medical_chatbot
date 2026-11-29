/** The state of one conversation and everything that changes it. The view only draws it. */
import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiProblem, api, isNotFound } from "../api/client";
import { streamTurn } from "../api/turns";
import type {
  DoneData,
  ErrorData,
  Message,
  QuestionnairePage,
  SessionSummary,
} from "../api/types";
import { changedFields } from "../questionnaire/layout";
import type { SessionStatus } from "../sessionStatus";

/** The most characters (code points) one turn takes (Q26). The server has the last word. */
export const MAX_LENGTH = 1000;

export interface Turn {
  seq: number;
  utterance: string | null;
  reply: string;
}

/** The turn in flight. It joins the turns when it is done, and is dropped when it fails. */
export interface PendingTurn {
  utterance: string | null;
  reply: string;
  waiting: boolean;
}

/** Words whose turn may or may not have been saved: they were sent after turn `after`. */
interface Sent {
  utterance: string | null;
  after: number;
}

export interface Notice {
  text: string;
  /** Offer to read the session again. */
  recheck: boolean;
}

interface State {
  /** "gone": the server no longer has the session, and the screen holds nothing of it. */
  phase: "loading" | "ready" | "failed" | "gone";
  status: SessionStatus;
  turns: Turn[];
  pending: PendingTurn | null;
  page: QuestionnairePage | null;
  changed: Set<string>;
  formStale: boolean;
  draft: string;
  notice: Notice | null;
  /** Set while it is unknown whether a turn was saved; nothing is sent until it is known. */
  unconfirmed: Sent | null;
  /** The server asked to wait before the next turn. */
  blocked: boolean;
  /** The session is being read again; nothing is sent meanwhile. */
  reading: boolean;
  /** The last reply, whole, for the screen reader. */
  announcement: string;
  /** Replies that arrived since the screen opened. */
  replies: number;
}

const START: State = {
  phase: "loading",
  status: "active",
  turns: [],
  pending: null,
  page: null,
  changed: new Set(),
  formStale: false,
  draft: "",
  notice: null,
  unconfirmed: null,
  blocked: false,
  reading: false,
  announcement: "",
  replies: 0,
};

interface Reading {
  status: SessionStatus;
  turns: Turn[];
  page: QuestionnairePage;
}

type Action =
  | { type: "loaded"; reading: Reading }
  | { type: "loadFailed" }
  | { type: "gone" }
  | { type: "draft"; text: string }
  | { type: "sending"; utterance: string | null }
  | { type: "waiting" }
  | { type: "token"; text: string }
  | { type: "done"; data: DoneData }
  | { type: "turnFailed"; data: ErrorData }
  | { type: "refused"; notice: Notice | null; blocked: boolean }
  | { type: "unblocked" }
  | { type: "reading" }
  | { type: "synced"; reading: Reading; sent: Sent | null }
  | { type: "unreachable"; sent: Sent | null }
  | { type: "page"; page: QuestionnairePage }
  | { type: "formStale" };

const lastSeq = (turns: Turn[]): number => turns.at(-1)?.seq ?? 0;

/** The words back in the box, ahead of anything typed since. */
function restored(draft: string, words: string | null): string {
  if (words === null) return draft;
  return draft === "" || draft === words ? words : `${words}\n${draft}`;
}

const said = (text: string): Notice => ({ text, recheck: false });

const MOVED_ON = "대화가 이미 더 진행되었습니다. 확인한 뒤 보내 주세요.";

function withPage(state: State, page: QuestionnairePage): State {
  return { ...state, page, changed: changedFields(state.page, page), formStale: false };
}

/** The words out of the box again, keeping anything typed since. */
function without(draft: string, words: string | null): string {
  if (words === null || draft === words) return words === null ? draft : "";
  return draft.startsWith(`${words}\n`) ? draft.slice(words.length + 1) : draft;
}

/**
 * Turns the screen had not shown have appeared: another window's, or one whose stream broke. Words
 * left in the box may answer a question that is past. If they are the last ones saved, they are
 * recorded already; otherwise the patient has to look before sending them.
 */
function movedOn(next: State, reading: Reading): State {
  const last = reading.turns.at(-1)!;
  const shown = { ...next, announcement: last.reply, replies: next.replies + 1 };
  if (next.draft === "") return shown;
  if (next.draft === last.utterance) return { ...shown, draft: "", notice: null };
  return { ...shown, notice: reading.status === "active" ? said(MOVED_ON) : null };
}

/** The server's reading replaces the screen's; `sent` tells which words to look for in it. */
function synced(state: State, reading: Reading, sent: Sent | null): State {
  const next: State = {
    ...withPage(state, reading.page),
    status: reading.status,
    turns: reading.turns,
    pending: null,
    reading: false,
    unconfirmed: null,
    notice: null,
  };
  const moved = lastSeq(reading.turns) > lastSeq(state.turns);
  if (sent === null) {
    const back = { ...next, draft: restored(state.draft, state.pending?.utterance ?? null) };
    return moved ? movedOn(back, reading) : back;
  }
  // A late check (after a reading failed): the words are in the box already.
  const inBox = state.unconfirmed !== null;
  const saved = reading.turns.find((t) => t.seq > sent.after && t.utterance === sent.utterance);
  if (saved !== undefined) {
    // The sent words leave the box. Anything else in it was written before this turn was seen, so
    // the patient has to look before sending it.
    const draft = inBox ? without(state.draft, sent.utterance) : state.draft;
    return {
      ...next,
      draft,
      notice: draft !== "" && reading.status === "active" ? said(MOVED_ON) : null,
      announcement: saved.reply,
      replies: state.replies + 1,
    };
  }
  const again = sent.utterance === null ? "다시 시도해 주세요." : "다시 보내 주세요.";
  const unsaved: State = {
    ...next,
    draft: inBox ? state.draft : restored(state.draft, sent.utterance),
    notice: reading.status === "active" ? said(`연결이 끊겨 답을 받지 못했습니다. ${again}`) : null,
  };
  return moved ? movedOn(unsaved, reading) : unsaved;
}

function reduce(state: State, action: Action): State {
  // Nothing brings back a session that is gone: a late answer changes nothing.
  if (state.phase === "gone") return state;
  const { pending } = state;
  switch (action.type) {
    case "gone":
      return { ...START, phase: "gone" };
    case "loaded":
      return { ...withPage(state, action.reading.page), ...action.reading, phase: "ready" };
    case "loadFailed":
      return { ...state, phase: "failed" };
    case "draft":
      return { ...state, draft: action.text };
    case "sending":
      return {
        ...state,
        pending: { utterance: action.utterance, reply: "", waiting: false },
        draft: action.utterance === null ? state.draft : "",
        notice: null,
        announcement: "",
      };
    case "waiting":
      return pending === null ? state : { ...state, pending: { ...pending, waiting: true } };
    case "token":
      return pending === null
        ? state
        : { ...state, pending: { ...pending, waiting: false, reply: pending.reply + action.text } };
    case "done": {
      if (pending === null) return state;
      const turn = { seq: lastSeq(state.turns) + 1, utterance: pending.utterance, reply: action.data.reply };
      return {
        ...state,
        turns: [...state.turns, turn],
        pending: null,
        status: action.data.status,
        announcement: action.data.reply,
        replies: state.replies + 1,
      };
    }
    case "turnFailed": {
      const utterance = pending?.utterance ?? null;
      const again = utterance === null ? "다시 시도해 주세요." : "다시 보내 주세요.";
      return {
        ...state,
        pending: null,
        draft: restored(state.draft, utterance),
        status: action.data.status,
        // A session that is no longer active explains itself.
        notice: action.data.retryable ? said(`답을 만들지 못했습니다. ${again}`) : null,
      };
    }
    case "refused":
      return {
        ...state,
        pending: null,
        draft: restored(state.draft, pending?.utterance ?? null),
        notice: action.notice,
        blocked: action.blocked,
      };
    case "unblocked":
      return { ...state, blocked: false, notice: null };
    case "reading":
      return { ...state, reading: true };
    case "synced":
      return synced(state, action.reading, action.sent);
    case "unreachable":
      return {
        ...state,
        pending: null,
        reading: false,
        draft: restored(state.draft, pending?.utterance ?? null),
        unconfirmed: action.sent,
        notice: {
          text:
            action.sent === null
              ? "문진을 다시 읽지 못했습니다. 잠시 뒤에 다시 확인해 주세요."
              : "연결이 끊겼습니다. 저장되었는지 다시 확인해 주세요.",
          recheck: true,
        },
      };
    case "page":
      return withPage(state, action.page);
    case "formStale":
      return { ...state, formStale: true };
  }
}

/** What to tell the patient when the server refused the turn before the stream. */
function refusal(problem: ApiProblem, first: boolean): Notice {
  const again = first ? "다시 시도해 주세요." : "다시 보내 주세요.";
  if (problem.type === "/problems/session-busy") {
    return { text: "다른 창에서 처리 중입니다. 끝난 뒤에 다시 확인해 주세요.", recheck: true };
  }
  if (problem.status === 429) {
    const wait = problem.retryAfter === undefined ? "잠시" : `${problem.retryAfter}초`;
    return said(`요청이 너무 많습니다. ${wait} 뒤에 ${again}`);
  }
  if (problem.type === "/problems/identity-unavailable") {
    return said(`로그인 서비스에 연결할 수 없습니다. 잠시 뒤에 ${again}`);
  }
  if (problem.status === 503) return said(`지금은 문진을 처리할 수 없습니다. 잠시 뒤에 ${again}`);
  if (problem.status === 422) return said("보낼 수 없는 내용입니다. 고쳐서 다시 보내 주세요.");
  return said(first ? "문진을 시작하지 못했습니다. 다시 시도해 주세요." : "보내지 못했습니다. 다시 보내 주세요.");
}

async function read(path: string): Promise<Reading> {
  const [summary, messages, page] = await Promise.all([
    api<SessionSummary>(path),
    api<Message[]>(`${path}/messages`),
    api<QuestionnairePage>(`${path}/questionnaire`),
  ]);
  const turns = messages.map(({ seq, utterance, reply }) => ({ seq, utterance, reply }));
  return { status: summary.status, turns, page };
}

/** One questionnaire session as a conversation. Leaving the screen aborts its stream. */
export function useConversation(sessionId: string, csrf: string) {
  const [state, dispatch] = useReducer(reduce, START);
  const path = `/account/sessions/${encodeURIComponent(sessionId)}`;
  const life = useRef(new AbortController());
  /** A turn or a re-reading is under way. Set at once, unlike the state: Enter can come twice. */
  const busy = useRef(false);
  /** Numbers the readings of the form, so that an older answer cannot replace a newer one. */
  const formReading = useRef(0);
  const waitTimer = useRef<number | undefined>(undefined);

  const readForm = useCallback(async () => {
    const signal = life.current.signal;
    const number = ++formReading.current;
    const current = () => !signal.aborted && number === formReading.current;
    try {
      const page = await api<QuestionnairePage>(`${path}/questionnaire`);
      if (current()) dispatch({ type: "page", page });
    } catch (error) {
      if (current()) dispatch({ type: isNotFound(error) ? "gone" : "formStale" });
    }
  }, [path]);

  /** Read everything again, to match the screen to what the server holds. */
  const resync = useCallback(
    async (sent: Sent | null) => {
      const signal = life.current.signal;
      busy.current = true;
      dispatch({ type: "reading" });
      formReading.current += 1;
      try {
        const reading = await read(path);
        if (!signal.aborted) dispatch({ type: "synced", reading, sent });
      } catch (error) {
        if (signal.aborted) return;
        dispatch(isNotFound(error) ? { type: "gone" } : { type: "unreachable", sent });
      }
      busy.current = false;
    },
    [path],
  );

  const run = useCallback(
    async (utterance: string | null, after: number) => {
      if (busy.current) return;
      busy.current = true;
      const signal = life.current.signal;
      dispatch({ type: "sending", utterance });
      const ended = () => {
        busy.current = false;
        void readForm();
      };
      try {
        const outcome = await streamTurn(
          sessionId,
          utterance,
          after,
          csrf,
          {
            onWaiting: () => dispatch({ type: "waiting" }),
            onToken: (text) => dispatch({ type: "token", text }),
            onDone: (data) => {
              dispatch({ type: "done", data });
              ended();
            },
            onError: (data) => {
              dispatch({ type: "turnFailed", data });
              ended();
            },
          },
          signal,
        );
        // An abort also gives "broken": the screen is gone and there is nothing to read.
        if (outcome === "broken" && !signal.aborted) await resync({ utterance, after });
      } catch (error) {
        if (signal.aborted) return;
        if (!(error instanceof ApiProblem)) {
          await resync({ utterance, after });
          return;
        }
        // The session moved on (another window, or a turn saved late): read where it is now.
        const stale =
          error.type === "/problems/session-not-active" || error.type === "/problems/turn-out-of-date";
        if (stale) {
          await resync(null);
          return;
        }
        if (isNotFound(error)) {
          dispatch({ type: "gone" });
          return;
        }
        const wait = error.status === 429 ? error.retryAfter : undefined;
        dispatch({ type: "refused", notice: refusal(error, utterance === null), blocked: wait !== undefined });
        if (wait !== undefined) {
          waitTimer.current = window.setTimeout(() => dispatch({ type: "unblocked" }), wait * 1000);
        }
        busy.current = false;
      }
    },
    [sessionId, csrf, readForm, resync],
  );

  useEffect(() => {
    const controller = new AbortController();
    life.current = controller;
    read(path)
      .then((reading) => {
        if (controller.signal.aborted) return;
        dispatch({ type: "loaded", reading });
        // A new session: the counselor speaks first (Q76). Only a reading that is still wanted
        // starts it, so StrictMode's second mount does not start it twice.
        if (reading.status === "active" && reading.turns.length === 0) void run(null, 0);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) dispatch({ type: isNotFound(error) ? "gone" : "loadFailed" });
      });
    return () => {
      controller.abort();
      window.clearTimeout(waitTimer.current);
    };
  }, [path, run]);

  const free =
    state.status === "active" &&
    state.pending === null &&
    state.unconfirmed === null &&
    !state.blocked &&
    !state.reading;
  /** No greeting yet: the only turn to take is the first one, without words. */
  const needsStart = free && state.turns.length === 0;
  const length = [...state.draft].length;
  const canSend = free && !needsStart && state.draft.trim() !== "" && length <= MAX_LENGTH;
  const after = lastSeq(state.turns);

  return {
    ...state,
    needsStart,
    canSend,
    setDraft: (text: string) => dispatch({ type: "draft", text }),
    send: () => {
      if (canSend) void run(state.draft, after);
    },
    start: () => {
      if (needsStart) void run(null, 0);
    },
    recheck: () => {
      if (!busy.current) void resync(state.unconfirmed);
    },
    readForm: () => void readForm(),
  };
}

export type Conversation = ReturnType<typeof useConversation>;
