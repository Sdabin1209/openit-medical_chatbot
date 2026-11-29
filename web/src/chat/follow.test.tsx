import { describe, expect, it } from "vitest";
import { isAtBottom } from "./follow";

const log = (scrollTop: number) => ({ scrollTop, clientHeight: 100, scrollHeight: 500 });

describe("isAtBottom", () => {
  it("is true at the very bottom", () => expect(isAtBottom(log(400))).toBe(true));
  it("allows 8 px of slack", () => expect(isAtBottom(log(392))).toBe(true));
  it("is false further up", () => expect(isAtBottom(log(391))).toBe(false));
  it("is true when there is nothing to scroll", () =>
    expect(isAtBottom({ scrollTop: 0, clientHeight: 100, scrollHeight: 60 })).toBe(true));
});
