import { describe, expect, it } from "vitest";
import type { QuestionnairePage } from "../api/types";
import madeUp from "./fixtures/made-up.json";
import { changedFields, toBlocks } from "./layout";

const page = madeUp as unknown as QuestionnairePage;

describe("toBlocks", () => {
  it("keeps the section and entry order, with notes as note lines", () => {
    const sections = toBlocks(page);
    expect(sections.map((s) => s.title)).toEqual(["Sample part", "Other part"]);
    expect(sections[0]!.entries.map((e) => e.type)).toEqual(["note", "block", "block", "block"]);
    const prefixes = sections[0]!.entries.flatMap((e) => (e.type === "block" ? [e.prefix] : []));
    expect(prefixes).toEqual(["1", "2", "3"]);
  });

  it("makes a table of units that share their field labels in order", () => {
    const block = toBlocks(page)[0]!.entries[1]!;
    if (block.type !== "block") throw new Error("block expected");
    expect(block.parts).toHaveLength(1);
    const part = block.parts[0]!;
    expect(part.kind).toBe("table");
    expect(part.columns).toEqual(["Seen", "Taken"]);
    expect(part.units.map((u) => u.label)).toEqual(["Apple", "Banana", "Cherry"]);
  });

  it("splits an item into units by subgroup, and leaves the others as plain rows", () => {
    const block = toBlocks(page)[1]!.entries[3]!;
    if (block.type !== "block") throw new Error("block expected");
    expect(block.parts.map((p) => p.kind)).toEqual(["table", "rows"]);
    expect(block.parts[0]!.units.map((u) => u.label)).toEqual(["First", "Second"]);
    expect(block.parts[1]!.units.map((u) => u.label)).toEqual(["Third"]);
  });

  it("labels the plain row of ungrouped fields with the item text", () => {
    const block = toBlocks(page)[0]!.entries[2]!;
    if (block.type !== "block") throw new Error("block expected");
    expect(block.parts[0]!.kind).toBe("rows");
    expect(block.parts[0]!.units[0]!.label).toBe("Pick one");
  });
});

describe("blocks of subgroups only", () => {
  const blocks = () => toBlocks(page)[1]!.entries.flatMap((e) => (e.type === "block" ? [e] : []));

  it("carries the item text as the caption of a table of subgroups", () => {
    const block = blocks().find((b) => b.prefix === "10")!;
    expect(block.parts.map((p) => [p.kind, p.caption])).toEqual([
      ["table", "Which drinks"],
      ["table", "Most in a day"],
    ]);
  });

  it("leaves the caption empty for ungrouped units", () => {
    const block = toBlocks(page)[0]!.entries[1]!;
    if (block.type !== "block") throw new Error("block expected");
    expect(block.parts[0]!.caption).toBeNull();
  });
});

describe("changedFields", () => {
  it("is empty without a previous page", () => {
    expect(changedFields(null, page).size).toBe(0);
  });

  it("names the fields whose value or blank reason changed", () => {
    const next = structuredClone(page);
    next.items[1]!.fields[0]!.value = true;
    next.items[7]!.fields[0]!.blank_reason = "REFUSED";
    expect([...changedFields(page, next)].sort()).toEqual(["a2.seen", "e1.answer"]);
  });

  it("counts a field that was not on the previous page as changed", () => {
    const previous = structuredClone(page);
    previous.items[0]!.fields.pop();
    expect([...changedFields(previous, page)]).toEqual(["a1.taken"]);
  });
});
