/** The state of one conversation and everything that changes it. The view only draws it. */
import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiProblem, api, isNotFound } from "../api/client";
import { streamRevisit, streamTurn, type TurnHandlers } from "../api/turns";
import type {
  DoneData,
  ErrorData,
  Message,
  QuestionnairePage,
  SessionSummary,
  Suggestions,
} from "../api/types";
import { changedFields } from "../questionnaire/layout";
import type { SessionStatus } from "../sessionStatus";
import type { SuggestionBlock } from "./Suggestions";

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
  /** The item a revisit asks again; null for a turn. Its words are the questionnaire's, not typed. */
  item: string | null;
  reply: string;
  waiting: boolean;
}

/** A turn that may or may not have been saved: it was sent after turn `after`. */
interface Sent {
  utterance: string | null;
  item: string | null;
  after: number;
}

/** The words that go back to the box when the turn is lost: only those the patient typed. */
const typed = (turn: { utterance: string | null; item: string | null } | null): string | null =>
  turn === null || turn.item !== null ? null : turn.utterance;

/** How to ask for the lost turn again: words are sent again, a press is tried again. */
const againFor = (turn: { utterance: string | null; item: string | null } | null): string =>
  typed(turn) === null ? "다시 시도해 주세요." : "다시 보내 주세요.";

/** A revisit can be tried again on an ended session too; a turn only on an active one. */
const canRetry = (sent: Sent, status: SessionStatus): boolean =>
  status === "active" || (sent.item !== null && status === "ended");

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
  /**
   * Ready answers (ADR 0020): the reading of the form they were asked for after, the last turn then
   * (a turn saved since may have moved the questionnaire on), and the answer once it comes.
   */
  suggested: { page: QuestionnairePage; seq: number; answer: Suggestions | null } | null;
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
  suggested: null,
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
  | { type: "sending"; utterance: string | null; item: string | null }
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
  | { type: "formStale" }
  | { type: "suggesting"; page: QuestionnairePage }
  | { type: "suggested"; page: QuestionnairePage; answer: Suggestions };

const lastSeq = (turns: Turn[]): number => turns.at(-1)?.seq ?? 0;

/** One empty list, so that a view keyed on the suggestions sees no change while there are none. */
const NO_SUGGESTIONS: string[] = [];

/** The first turn: the counselor speaks first, to no words. */
const FIRST: Sent = { utterance: null, item: null, after: 0 };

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
    const back = { ...next, draft: restored(state.draft, typed(state.pending)) };
    return moved ? movedOn(back, reading) : back;
  }
  // A late check (after a reading failed): the words are in the box already.
  const inBox = state.unconfirmed !== null;
  const saved = reading.turns.find((t) => t.seq > sent.after && t.utterance === sent.utterance);
  if (saved !== undefined) {
    // The sent words leave the box. Anything else in it was written before this turn was seen, so
    // the patient has to look before sending it.
    const draft = inBox ? without(state.draft, typed(sent)) : state.draft;
    return {
      ...next,
      draft,
      notice: draft !== "" && reading.status === "active" ? said(MOVED_ON) : null,
      announcement: saved.reply,
      replies: state.replies + 1,
    };
  }
  const unsaved: State = {
    ...next,
    draft: inBox ? state.draft : restored(state.draft, typed(sent)),
    notice: canRetry(sent, reading.status) ? said(`연결이 끊겨 답을 받지 못했습니다. ${againFor(sent)}`) : null,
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
        pending: { utterance: action.utterance, item: action.item, reply: "", waiting: false },
        draft: typed(action) === null ? state.draft : "",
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
    case "turnFailed":
      return {
        ...state,
        pending: null,
        draft: restored(state.draft, typed(pending)),
        status: action.data.status,
        // A session that is no longer active explains itself.
        notice: action.data.retryable ? said(`답을 만들지 못했습니다. ${againFor(pending)}`) : null,
      };
    case "refused":
      return {
        ...state,
        pending: null,
        draft: restored(state.draft, typed(pending)),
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
        draft: restored(state.draft, typed(pending)),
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
    case "suggesting":
      return { ...state, suggested: { page: action.page, seq: lastSeq(state.turns), answer: null } };
    case "suggested": {
      // An answer for an older reading of the form is no longer wanted.
      const { suggested } = state;
      if (suggested?.page !== action.page) return state;
      return { ...state, suggested: { ...suggested, answer: action.answer } };
    }
  }
}

/** What to tell the patient when the server refused the turn before the stream. */
function refusal(problem: ApiProblem, sent: Sent): Notice {
  const again = againFor(sent);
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
  // A revisit has no words of the patient's to fix.
  if (sent.item !== null) return said("다시 답하기를 시작하지 못했습니다. 다시 시도해 주세요.");
  if (problem.status === 422) return said("보낼 수 없는 내용입니다. 고쳐서 다시 보내 주세요.");
  return said(sent.utterance === null ? "문진을 시작하지 못했습니다. 다시 시도해 주세요." : "보내지 못했습니다. 다시 보내 주세요.");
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

  /** Sends a turn (`item` null) or a revisit of `item`; `utterance` is what the chat shows the patient say. */
  const run = useCallback(
    async (sent: Sent) => {
      if (busy.current) return;
      busy.current = true;
      const signal = life.current.signal;
      const { utterance, item, after } = sent;
      dispatch({ type: "sending", utterance, item });
      const ended = () => {
        busy.current = false;
        void readForm();
      };
      try {
        const handlers: TurnHandlers = {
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
        };
        const outcome =
          item === null
            ? await streamTurn(sessionId, utterance, after, csrf, handlers, signal)
            : await streamRevisit(sessionId, item, after, csrf, handlers, signal);
        // An abort also gives "broken": the screen is gone and there is nothing to read.
        if (outcome === "broken" && !signal.aborted) await resync(sent);
      } catch (error) {
        if (signal.aborted) return;
        if (!(error instanceof ApiProblem)) {
          await resync(sent);
          return;
        }
        // The session moved on (another window, or a turn saved late), or the item is no longer one
        // to revisit (the page is out of date): read where it is now.
        const stale =
          error.type === "/problems/session-not-active" ||
          error.type === "/problems/turn-out-of-date" ||
          error.type === "/problems/item-not-revisitable";
        if (stale) {
          await resync(null);
          return;
        }
        if (isNotFound(error)) {
          dispatch({ type: "gone" });
          return;
        }
        const wait = error.status === 429 ? error.retryAfter : undefined;
        dispatch({ type: "refused", notice: refusal(error, sent), blocked: wait !== undefined });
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
        if (reading.status === "active" && reading.turns.length === 0) void run(FIRST);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) dispatch({ type: isNotFound(error) ? "gone" : "loadFailed" });
      });
    return () => {
      controller.abort();
      window.clearTimeout(waitTimer.current);
    };
  }, [path, run]);

  // After each reading of the form, a separate request for the asked item's ready answers. Its
  // failure, or its slowness, leaves everything else as it is: the chips are help only.
  const { page, status } = state;
  useEffect(() => {
    if (page === null || status !== "active" || page.current_item === null) return;
    const signal = life.current.signal;
    dispatch({ type: "suggesting", page });
    api<Suggestions>(`${path}/suggestions`, { signal })
      .then((answer) => {
        if (!signal.aborted) dispatch({ type: "suggested", page, answer });
      })
      .catch(() => undefined);
  }, [path, page, status]);

  /** Nothing runs and nothing is in doubt: the screen shows what the server holds. */
  const idle = state.pending === null && state.unconfirmed === null && !state.blocked && !state.reading;
  const free = state.status === "active" && idle;
  /** No greeting yet: the only turn to take is the first one, without words. */
  const needsStart = free && state.turns.length === 0;
  const length = [...state.draft].length;
  const canSend = free && !needsStart && state.draft.trim() !== "" && length <= MAX_LENGTH;
  /** A finished item may be answered again on an active or an ended session (Q97). */
  const canRevisit =
    state.phase === "ready" && (state.status === "active" || state.status === "ended") && idle && !needsStart;
  const after = lastSeq(state.turns);
  /** The ready answers to the item the form shows asked, unless a turn has been saved since they were asked for. */
  const { suggested } = state;
  const answer = suggested !== null && suggested.page === page && suggested.seq === after ? suggested.answer : null;
  const suggestions =
    status === "active" && answer !== null && answer.item_id !== null && answer.item_id === page?.current_item
      ? answer.suggestions
      : NO_SUGGESTIONS;
  /** A chip sends at once, so only into an empty box: words being written are not lost. */
  const suggestionBlock: SuggestionBlock = !free || needsStart ? "waiting" : state.draft !== "" ? "typed" : null;

  return {
    ...state,
    suggestions,
    suggestionBlock,
    /** Sends a suggested answer's words as the patient's turn, as if typed and sent. */
    suggest: (text: string) => {
      if (suggestionBlock === null && text.trim() !== "" && [...text].length <= MAX_LENGTH) {
        void run({ utterance: text, item: null, after });
      }
    },
    needsStart,
    canSend,
    setDraft: (text: string) => dispatch({ type: "draft", text }),
    canRevisit,
    send: () => {
      if (canSend) void run({ utterance: state.draft, item: null, after });
    },
    start: () => {
      if (needsStart) void run(FIRST);
    },
    /**
     * Asks the counselor to ask the finished item `itemId` again; the chat shows the questionnaire's
     * words for it as the patient's. True when the request is sent.
     */
    revisit: (itemId: string): boolean => {
      const item = state.page?.items.find((each) => each.id === itemId);
      const utterance = item?.revisitable === true ? item.revisit_utterance : null;
      if (!canRevisit || busy.current || utterance === null) return false;
      void run({ utterance, item: itemId, after });
      return true;
    },
    recheck: () => {
      if (!busy.current) void resync(state.unconfirmed);
    },
    readForm: () => void readForm(),
  };
}

export type Conversation = ReturnType<typeof useConversation>;
