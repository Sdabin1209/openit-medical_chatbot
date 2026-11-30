import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import type { QuestionnairePage } from "../api/types";
import { FieldCell } from "./fields";
import { toBlocks, type Part, type SectionBlocks, type Unit } from "./layout";
import { RevisitButton, RevisitConfirm, type ItemView } from "./Revisit";
import "./questionnaire.css";

/** Answering finished items again (Q97): the conversation screen offers it, the result screen does not. */
export interface Revisits {
  /** False while a turn runs, or while the session takes no revisit: the buttons wait. */
  enabled: boolean;
  /** Asks for the revisit of the item. True when it was sent: the caller then places the focus. */
  onRevisit(itemId: string): boolean;
}

interface Props {
  page: QuestionnairePage;
  /** Keys of the fields that just changed. */
  highlight: Set<string>;
  /** Scroll the current item into view (the conversation screen, not the result). */
  showCurrent: boolean;
  revisits?: Revisits;
}

/** What a table needs to draw the revisit buttons and the one open confirmation. */
interface RowRevisits {
  /** The item whose button this row carries (on the first row of a revisitable item), or null. */
  offeredAt(unit: Unit): ItemView | null;
  open: string | null;
  enabled: boolean;
  press(itemId: string): void;
  confirm(itemId: string): void;
  close(itemId: string): void;
  buttonRef(itemId: string): (button: HTMLButtonElement | null) => void;
  panelId(itemId: string): string;
}

function UnitHeader({ unit, showReason, role }: { unit: Unit; showReason: boolean; role?: "rowheader" }) {
  return (
    <th scope="row" role={role}>
      {unit.label}
      {showReason && unit.applicabilityText !== null && (
        <span className="applicability">{unit.applicabilityText}</span>
      )}
    </th>
  );
}

function rowClass(unit: Unit): string | undefined {
  return unit.applicability === "enabled" ? undefined : "dimmed";
}

function currentProps(unit: Unit, current: string | null) {
  return unit.itemId === current ? ({ "data-current": "true", "aria-current": "true" } as const) : {};
}

function PartTable({
  part,
  current,
  highlight,
  revisits,
}: {
  part: Part;
  current: string | null;
  highlight: Set<string>;
  revisits: RowRevisits | null;
}) {
  // A caption stands for the whole item: when it does not apply, the reason is said once, there.
  const reason =
    part.caption !== null && part.units.every((unit) => unit.applicabilityText !== null)
      ? part.units[0]!.applicabilityText
      : null;
  const caption =
    part.caption === null ? null : (
      <caption>
        {part.caption}
        {reason !== null && <span className="applicability">{reason}</span>}
      </caption>
    );
  const showReason = reason === null;
  const table = part.kind === "table";
  // On a narrow paper plain rows stack (display: block), which can drop a table's meaning in some
  // browsers; the roles keep it.
  const roles = table ? null : ({ row: "row", cell: "cell" } as const);
  // A column for the buttons, only in a table that has one, so that every row has the same cells.
  const offers = revisits !== null && part.units.some((unit) => revisits.offeredAt(unit) !== null);
  const width = 1 + (table ? part.columns.length : 1) + (offers ? 1 : 0);

  const row = (unit: Unit, cells: ReactNode) => {
    const item = revisits?.offeredAt(unit) ?? null;
    return (
      <Fragment key={unit.key}>
        <tr role={roles?.row} className={rowClass(unit)} {...currentProps(unit, current)}>
          <UnitHeader unit={unit} showReason={showReason} {...(roles === null ? {} : { role: "rowheader" })} />
          {cells}
          {offers && (
            <td role={roles?.cell} className="revisit-cell">
              {item !== null && (
                <RevisitButton
                  item={item}
                  expanded={revisits.open === item.id}
                  controls={revisits.panelId(item.id)}
                  enabled={revisits.enabled}
                  onPress={() => revisits.press(item.id)}
                  buttonRef={revisits.buttonRef(item.id)}
                />
              )}
            </td>
          )}
        </tr>
        {item !== null && revisits?.open === item.id && (
          <tr role={roles?.row} className="revisit-row">
            <td role={roles?.cell} colSpan={width}>
              <RevisitConfirm
                item={item}
                id={revisits.panelId(item.id)}
                enabled={revisits.enabled}
                onConfirm={() => revisits.confirm(item.id)}
                onClose={() => revisits.close(item.id)}
              />
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  if (table) {
    return (
      <table className="grid">
        {caption}
        <thead>
          <tr>
            <td />
            {part.columns.map((column, index) => (
              <th key={index} scope="col">
                {column}
              </th>
            ))}
            {offers && <td />}
          </tr>
        </thead>
        <tbody>
          {part.units.map((unit) =>
            row(
              unit,
              unit.fields.map((field) => (
                <td key={field.key}>
                  <FieldCell field={field} highlight={highlight} inCell showLabel={false} />
                </td>
              )),
            ),
          )}
        </tbody>
      </table>
    );
  }
  return (
    <table className="grid grid--rows" role="table">
      {caption}
      <tbody role="rowgroup">
        {part.units.map((unit) =>
          row(
            unit,
            <td role="cell">
              <div className="fields">
                {unit.fields.map((field) => (
                  <FieldCell
                    key={field.key}
                    field={field}
                    highlight={highlight}
                    inCell={false}
                    showLabel={unit.fields.length > 1}
                  />
                ))}
              </div>
            </td>,
          ),
        )}
      </tbody>
    </table>
  );
}

/** The key of each item's first row: where its revisit button goes. */
function firstRows(sections: SectionBlocks[]): Map<string, string> {
  const first = new Map<string, string>();
  for (const section of sections) {
    for (const entry of section.entries) {
      if (entry.type !== "block") continue;
      for (const unit of entry.parts.flatMap((part) => part.units)) {
        if (!first.has(unit.itemId)) first.set(unit.itemId, unit.key);
      }
    }
  }
  return first;
}

/** The revisit buttons of the form: which item's confirmation is open, and where the focus goes. */
function useRowRevisits(
  page: QuestionnairePage,
  sections: SectionBlocks[],
  revisits: Revisits | undefined,
  form: RefObject<HTMLElement | null>,
) {
  const id = useId();
  const [open, setOpen] = useState<string | null>(null);
  /** Counts the confirmations a new reading took away; the focus one held needs a place. */
  const [dropped, setDropped] = useState(0);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const items = new Map(page.items.map((item) => [item.id, item]));
  const offered = (itemId: string): ItemView | null => {
    const item = items.get(itemId);
    return revisits !== undefined && item?.revisitable === true ? item : null;
  };
  // An item that is no longer offered (the page was read again) takes its confirmation with it,
  // and its button: the focus that was in the confirmation goes to the form, near where it was.
  if (open !== null && offered(open) === null) {
    setOpen(null);
    setDropped((count) => count + 1);
  }
  useLayoutEffect(() => {
    if (dropped === 0) return;
    // Only a focus that fell with the confirmation; one elsewhere stays where it is.
    const active = document.activeElement;
    if (active === null || active === document.body) form.current?.focus({ preventScroll: true });
  }, [dropped, form]);
  if (revisits === undefined) return null;

  const first = firstRows(sections);
  const focusButton = (itemId: string) => buttons.current.get(itemId)?.focus();
  const close = (itemId: string) => {
    setOpen(null);
    focusButton(itemId);
  };
  const rows: RowRevisits = {
    offeredAt: (unit) => (first.get(unit.itemId) === unit.key ? offered(unit.itemId) : null),
    open,
    enabled: revisits.enabled,
    press: (itemId) => {
      if (open === itemId) close(itemId);
      else if (revisits.enabled) setOpen(itemId);
    },
    confirm: (itemId) => {
      if (!revisits.enabled) return;
      setOpen(null);
      if (!revisits.onRevisit(itemId)) focusButton(itemId);
    },
    close,
    buttonRef: (itemId) => (button) => {
      if (button === null) buttons.current.delete(itemId);
      else buttons.current.set(itemId, button);
    },
    panelId: (itemId) => `${id}-revisit-${itemId}`,
  };
  return rows;
}

/**
 * The tables of one form number. A table too wide for the paper scrolls inside this box; only
 * then is the box a tab stop with a name, so the keyboard can scroll it too (WCAG 2.1.1).
 */
function BlockParts({ prefix, children }: { prefix: string; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);

  useEffect(() => {
    const element = box.current;
    if (element === null) return;
    const measure = () => setScrolls(element.scrollWidth > element.clientWidth);
    measure();
    if (typeof ResizeObserver !== "function") return;
    // The box changes with the window, its tables with what is filled in.
    const watcher = new ResizeObserver(measure);
    watcher.observe(element);
    for (const table of element.children) watcher.observe(table);
    return () => watcher.disconnect();
  }, []);

  return (
    <div
      ref={box}
      className="block-parts"
      {...(scrolls ? { tabIndex: 0, role: "group", "aria-label": `${prefix} 좌우로 넘겨 보는 표` } : {})}
    >
      {children}
    </div>
  );
}

export function QuestionnaireForm({ page, highlight, showCurrent, revisits }: Props) {
  const root = useRef<HTMLElement>(null);
  const id = useId();
  const titleId = useId();
  const sections = toBlocks(page);
  const rowRevisits = useRowRevisits(page, sections, revisits, root);

  useEffect(() => {
    if (!showCurrent) return;
    const row = root.current?.querySelector("[data-current='true']");
    if (!row || typeof row.scrollIntoView !== "function") return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    row.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [showCurrent, page.current_item]);

  return (
    // Not a tab stop: the focus lands here only when what held it goes away.
    <article className="paper" ref={root} tabIndex={-1} aria-labelledby={titleId}>
      <h2 id={titleId} className="paper-title">
        {page.title}
      </h2>
      {sections.map((section) => (
        <section key={section.id} aria-labelledby={`${id}-${section.id}`} className="paper-section">
          <h3 id={`${id}-${section.id}`}>{section.title}</h3>
          {section.entries.map((entry, index) =>
            entry.type === "note" ? (
              <p key={index} className="note">
                {entry.text}
              </p>
            ) : (
              <div key={index} className="block">
                <p className="block-number">{entry.prefix}</p>
                <BlockParts prefix={entry.prefix}>
                  {entry.parts.map((part, partIndex) => (
                    <PartTable
                      key={partIndex}
                      part={part}
                      current={page.current_item}
                      highlight={highlight}
                      revisits={rowRevisits}
                    />
                  ))}
                </BlockParts>
              </div>
            ),
          )}
        </section>
      ))}
    </article>
  );
}
