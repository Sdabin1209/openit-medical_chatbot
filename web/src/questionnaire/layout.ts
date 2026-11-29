/** Turns the server's questionnaire view into what the form draws. It knows no questionnaire. */
import type { QuestionnairePage } from "../api/types";

type ItemView = QuestionnairePage["items"][number];
export type FieldView = ItemView["fields"][number];

/** A row of the form: an item's ungrouped fields, or one subgroup of an item. */
export interface Unit {
  key: string;
  label: string;
  itemId: string;
  applicability: ItemView["applicability"];
  applicabilityText: string | null;
  fields: FieldView[];
}

/** Units drawn together: a table (columns: the shared field labels) or plain rows. */
export interface Part {
  kind: "table" | "rows";
  columns: string[];
  units: Unit[];
}

export interface Block {
  type: "block";
  prefix: string;
  parts: Part[];
}

export interface Note {
  type: "note";
  text: string;
}

export interface SectionBlocks {
  id: string;
  title: string;
  entries: (Note | Block)[];
}

function unitsOf(item: ItemView): Unit[] {
  const units: Unit[] = [];
  const byKey = new Map<string, Unit>();
  for (const field of item.fields) {
    const key = field.group === null ? item.id : `${item.id}/${field.group.id}`;
    let unit = byKey.get(key);
    if (unit === undefined) {
      unit = {
        key,
        label: field.group === null ? item.text : field.group.label,
        itemId: item.id,
        applicability: item.applicability,
        applicabilityText: item.applicability_text,
        fields: [],
      };
      byKey.set(key, unit);
      units.push(unit);
    }
    unit.fields.push(field);
  }
  return units;
}

const labelsOf = (unit: Unit): string[] => unit.fields.map((field) => field.label);
const sameLabels = (a: string[], b: string[]): boolean =>
  a.length === b.length && a.every((label, index) => label === b[index]);

/** Consecutive units with the same ordered field labels, two or more of them, become a table. */
function partsOf(units: Unit[]): Part[] {
  const parts: Part[] = [];
  let start = 0;
  const flush = (end: number) => {
    const run = units.slice(start, end);
    if (run.length === 0) return;
    if (run.length >= 2) {
      parts.push({ kind: "table", columns: labelsOf(run[0]!), units: run });
      return;
    }
    const last = parts[parts.length - 1];
    if (last !== undefined && last.kind === "rows") last.units.push(...run);
    else parts.push({ kind: "rows", columns: [], units: run });
  };
  for (let index = 1; index <= units.length; index += 1) {
    if (index === units.length || !sameLabels(labelsOf(units[index]!), labelsOf(units[start]!))) {
      flush(index);
      start = index;
    }
  }
  return parts;
}

export function toBlocks(page: QuestionnairePage): SectionBlocks[] {
  const items = new Map(page.items.map((item) => [item.id, item]));
  return page.sections.map((section) => {
    const entries: (Note | Block)[] = [];
    for (const entry of section.entries) {
      if (entry.type === "note") {
        entries.push({ type: "note", text: entry.text });
        continue;
      }
      const item = items.get(entry.item_id);
      if (item === undefined) continue;
      const units = unitsOf(item);
      if (units.length === 0) continue;
      const last = entries[entries.length - 1];
      if (last !== undefined && last.type === "block" && last.prefix === item.prefix) {
        // Same number as the block before: the units join it, and the parts are drawn again.
        const all = last.parts.flatMap((part) => part.units).concat(units);
        last.parts = partsOf(all);
      } else {
        entries.push({ type: "block", prefix: item.prefix, parts: partsOf(units) });
      }
    }
    return { id: section.id, title: section.title, entries };
  });
}

/** The keys of the fields whose value or blank reason differs from the previous reading. */
export function changedFields(previous: QuestionnairePage | null, next: QuestionnairePage): Set<string> {
  const changed = new Set<string>();
  if (previous === null) return changed;
  const before = new Map(
    previous.items.flatMap((item) => item.fields.map((f) => [f.key, f] as const)),
  );
  for (const item of next.items) {
    for (const field of item.fields) {
      const old = before.get(field.key);
      if (old === undefined || old.value !== field.value || old.blank_reason !== field.blank_reason) {
        changed.add(field.key);
      }
    }
  }
  return changed;
}
