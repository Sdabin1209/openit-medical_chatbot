import { describe, expect, it } from "vitest";
import { kst } from "./time";

describe("kst", () => {
  it("shows Korean time: 2026-11-29T15:00:00Z is 30 November 00:00", () => {
    const text = kst("2026-11-29T15:00:00Z");
    expect(text).toMatch(/2026\. 11\. 30\./);
    expect(text).toMatch(/12:00/);
  });
});
