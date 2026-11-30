import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { describe, expect, it } from "vitest";
import { ChatLog } from "./ChatLog";
import type { PendingTurn, Turn } from "./useConversation";

const turns: Turn[] = [
  { seq: 1, utterance: null, reply: "첫 인사" },
  { seq: 2, utterance: "내 말", reply: "둘째 답" },
];
const pending = (reply: string): PendingTurn => ({ utterance: "셋째 말", item: null, reply, waiting: false });

/** What a screen reader reads of an element: its text without the parts hidden from it. */
function heard(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll("[aria-hidden='true']").forEach((part) => part.remove());
  return copy.textContent ?? "";
}

/** The three dots that stand for a reply on its way (decoration; the status words speak). */
const dots = (container: HTMLElement) => container.querySelector(".typing");

/** jsdom does no layout: give the log a height and a scroll position. */
function sizeLog(scrollTop: number) {
  const log = screen.getByRole("region", { name: "대화 내용" });
  const metrics = { scrollTop, scrollHeight: 500 };
  Object.defineProperties(log, {
    clientHeight: { configurable: true, get: () => 100 },
    scrollHeight: { configurable: true, get: () => metrics.scrollHeight },
    scrollTop: {
      configurable: true,
      get: () => metrics.scrollTop,
      set: (value: number) => void (metrics.scrollTop = Math.min(value, metrics.scrollHeight - 100)),
    },
  });
  return { log, metrics };
}

describe("ChatLog", () => {
  it("shows each turn as the patient's words and the counselor's reply, without a patient bubble for the first", () => {
    render(<ChatLog turns={turns} pending={null} visible />);
    const bubbles = screen.getAllByRole("listitem").map(heard);
    expect(bubbles).toEqual(["상담원: 첫 인사", "나: 내 말", "상담원: 둘째 답"]);
  });

  it("puts the bot's face and the name 문진 도우미 beside the counselor's words, and nothing beside the patient's", () => {
    const { container } = render(<ChatLog turns={turns} pending={null} visible />);
    const [first, mine, second] = screen.getAllByRole("listitem");
    for (const counselor of [first!, second!]) {
      expect(within(counselor).getByText("문진 도우미")).toBeVisible();
      // The face is decoration and the name says what the hidden label says: neither is read.
      expect(counselor.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
      expect(within(counselor).getByText("문진 도우미").closest("[aria-hidden='true']")).not.toBeNull();
    }
    expect(within(mine!).queryByText("문진 도우미")).toBeNull();
    expect(mine!.querySelector("svg")).toBeNull();
    // The bubble itself holds the speaker label and the words only (the browser test finds it so).
    expect([...container.querySelectorAll(".bubble--counselor")].map((b) => b.textContent)).toEqual([
      "상담원: 첫 인사",
      "상담원: 둘째 답",
    ]);
    expect(container.querySelector(".bubble--patient")).toHaveTextContent("나: 내 말");
  });

  it("shows three dots while the reply is on its way, outside the list, and the words under them", () => {
    const { container, rerender } = render(<ChatLog turns={turns} pending={pending("")} visible />);
    expect(dots(container)).not.toBeNull();
    expect(dots(container)!.closest("[aria-hidden='true']")).not.toBeNull();
    expect(dots(container)!.closest("ol")).toBeNull();
    // The words show for the eye too (small, muted), under the dots, and are read where they stand:
    // not hidden, not a live region, so nothing announces them a second time.
    const words = screen.getByText("답을 기다리는 중입니다.");
    expect(words).toBeVisible();
    expect(words.closest(".visually-hidden, [aria-hidden='true']")).toBeNull();
    expect(words.closest("[aria-live], [role=status], [role=alert], [role=log]")).toBeNull();
    expect(words).toHaveClass("typing-words");
    expect(dots(container)!.compareDocumentPosition(words)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(screen.getAllByText("답을 기다리는 중입니다.")).toHaveLength(1);
    expect(screen.getAllByRole("listitem").map(heard)).toEqual(["상담원: 첫 인사", "나: 내 말", "상담원: 둘째 답", "나: 셋째 말"]);

    // Waiting in the queue: the dots stay and the status says so.
    rerender(<ChatLog turns={turns} pending={{ ...pending(""), waiting: true }} visible />);
    expect(dots(container)).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("대기 중");
    expect(screen.queryByText("답을 기다리는 중입니다.")).not.toBeInTheDocument();

    rerender(<ChatLog turns={turns} pending={pending("답")} visible />);
    expect(dots(container)).toBeNull();
    expect(screen.queryByText("답을 기다리는 중입니다.")).not.toBeInTheDocument();
    rerender(<ChatLog turns={turns} pending={null} visible />);
    expect(dots(container)).toBeNull();
  });

  it("has no accessibility violations, with the dots showing", async () => {
    const { container } = render(<ChatLog turns={turns} pending={pending("")} visible />);
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(result.violations.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
  });

  it("follows new text while at the bottom", () => {
    const { rerender } = render(<ChatLog turns={turns} pending={null} visible />);
    const { log, metrics } = sizeLog(400);
    fireEvent.scroll(log);
    metrics.scrollHeight = 600;
    rerender(<ChatLog turns={turns} pending={pending("새 글")} visible />);
    expect(metrics.scrollTop).toBe(500);
    expect(screen.queryByRole("button", { name: "새 답변" })).not.toBeInTheDocument();
  });

  it("stays put while the patient reads above, and offers the new answer", async () => {
    const { rerender } = render(<ChatLog turns={turns} pending={null} visible />);
    const { log, metrics } = sizeLog(100);
    fireEvent.scroll(log);
    expect(screen.queryByRole("button", { name: "새 답변" })).not.toBeInTheDocument();

    metrics.scrollHeight = 600;
    rerender(<ChatLog turns={turns} pending={pending("새 글")} visible />);
    expect(metrics.scrollTop).toBe(100);

    await userEvent.click(screen.getByRole("button", { name: "새 답변" }));
    expect(metrics.scrollTop).toBe(500);
    expect(screen.queryByRole("button", { name: "새 답변" })).not.toBeInTheDocument();
    expect(log).toHaveFocus();
  });

  it("drops the button once the patient scrolls to the bottom", () => {
    const { rerender } = render(<ChatLog turns={turns} pending={null} visible />);
    const { log, metrics } = sizeLog(100);
    fireEvent.scroll(log);
    rerender(<ChatLog turns={turns} pending={pending("새 글")} visible />);
    expect(screen.getByRole("button", { name: "새 답변" })).toBeVisible();
    metrics.scrollTop = 400;
    fireEvent.scroll(log);
    expect(screen.queryByRole("button", { name: "새 답변" })).not.toBeInTheDocument();
  });

  it("goes to the bottom when it is shown again, if it was following", () => {
    const { rerender } = render(<ChatLog turns={turns} pending={null} visible={false} />);
    const { metrics } = sizeLog(0);
    rerender(<ChatLog turns={turns} pending={null} visible />);
    expect(metrics.scrollTop).toBe(400);
  });
});
