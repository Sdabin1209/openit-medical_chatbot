import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ChatLog } from "./ChatLog";
import type { PendingTurn, Turn } from "./useConversation";

const turns: Turn[] = [
  { seq: 1, utterance: null, reply: "첫 인사" },
  { seq: 2, utterance: "내 말", reply: "둘째 답" },
];
const pending = (reply: string): PendingTurn => ({ utterance: "셋째 말", item: null, reply, waiting: false });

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
    const bubbles = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(bubbles).toEqual(["상담원: 첫 인사", "나: 내 말", "상담원: 둘째 답"]);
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
