import { Fragment, useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { QuestionnairePage } from "../api/types";
import { toBlocks, type FieldView, type Part, type Unit } from "./layout";
import "./questionnaire.css";

const BLANK_MARK = "( )";

interface Props {
  page: QuestionnairePage;
  /** Keys of the fields that just changed. */
  highlight: Set<string>;
  /** Scroll the current item into view (the conversation screen, not the result). */
  showCurrent: boolean;
}

function Blank({ text }: { text: string }) {
  return <span className="blank">{text === "" ? BLANK_MARK : text}</span>;
}

const isNumeric = (field: FieldView): boolean => field.kind === "integer" || field.kind === "decimal";

/**
 * A numeric field: the blanks fill the label's `( )` in order, or follow the label when it has none.
 * In a table cell the column header is the label, so a label without a blank is left out.
 */
function NumberField({ field, inCell }: { field: FieldView; inCell: boolean }) {
  const pieces = field.label.split(BLANK_MARK);
  const blanks = field.blanks.map((blank, index) => (
    <Fragment key={index}>
      {index > 0 && " "}
      <Blank text={blank} />
    </Fragment>
  ));
  if (pieces.length === 1) {
    return (
      <>
        {!inCell && <>{field.label} </>}
        {blanks}
      </>
    );
  }
  return (
    <>
      {pieces.map((piece, index) => (
        <Fragment key={index}>
          {piece}
          {index < pieces.length - 1 && <Blank text={field.blanks[index] ?? ""} />}
        </Fragment>
      ))}
      {field.blanks.slice(pieces.length - 1).map((blank, index) => (
        <Fragment key={`extra${index}`}>
          {" "}
          <Blank text={blank} />
        </Fragment>
      ))}
    </>
  );
}

function Options({ field }: { field: FieldView }) {
  return (
    <span className="options">
      {field.options.map((option) => (
        <span key={option.code} className="option" data-selected={option.selected ? "true" : "false"}>
          <span className="check" aria-hidden="true">
            {option.selected ? "☑" : "☐"}
          </span>
          <span className="option-text">{option.display}</span>
          {option.selected && <span className="visually-hidden">선택됨</span>}
        </span>
      ))}
    </span>
  );
}

function FieldBody({ field, inCell }: { field: FieldView; inCell: boolean }) {
  let body: ReactNode;
  if (field.options.length > 0) body = <Options field={field} />;
  else if (isNumeric(field) && field.blanks.length > 0) body = <NumberField field={field} inCell={inCell} />;
  else if (field.value !== null) body = field.display;
  else if (isNumeric(field)) body = inCell && !field.label.includes(BLANK_MARK) ? null : field.label;
  else body = null;
  return (
    <>
      {body}
      {field.blank_reason_text !== null && <span className="reason">{field.blank_reason_text}</span>}
    </>
  );
}

/** A field in a cell, marked when it just changed. A numeric field carries its own label with its blanks. */
function FieldCell({
  field,
  highlight,
  inCell,
  showLabel,
}: {
  field: FieldView;
  highlight: Set<string>;
  inCell: boolean;
  showLabel: boolean;
}) {
  const body = <FieldBody field={field} inCell={inCell} />;
  const inner = highlight.has(field.key) ? <mark className="changed">{body}</mark> : body;
  const ownLabel = isNumeric(field) && (field.blanks.length > 0 || field.value === null);
  return (
    <span className="field">
      {showLabel && !ownLabel && <span className="field-label">{field.label}</span>}
      {inner}
    </span>
  );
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

function PartTable({ part, current, highlight }: { part: Part; current: string | null; highlight: Set<string> }) {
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
  if (part.kind === "table") {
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
          </tr>
        </thead>
        <tbody>
          {part.units.map((unit) => (
            <tr key={unit.key} className={rowClass(unit)} {...currentProps(unit, current)}>
              <UnitHeader unit={unit} showReason={showReason} />
              {unit.fields.map((field) => (
                <td key={field.key}>
                  <FieldCell field={field} highlight={highlight} inCell showLabel={false} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  // On a narrow paper these rows stack (display: block), which can drop a table's meaning in some
  // browsers; the roles keep it.
  return (
    <table className="grid grid--rows" role="table">
      {caption}
      <tbody role="rowgroup">
        {part.units.map((unit) => (
          <tr key={unit.key} role="row" className={rowClass(unit)} {...currentProps(unit, current)}>
            <UnitHeader unit={unit} showReason={showReason} role="rowheader" />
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
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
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

export function QuestionnaireForm({ page, highlight, showCurrent }: Props) {
  const root = useRef<HTMLElement>(null);
  const id = useId();
  const sections = toBlocks(page);

  useEffect(() => {
    if (!showCurrent) return;
    const row = root.current?.querySelector("[data-current='true']");
    if (!row || typeof row.scrollIntoView !== "function") return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    row.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [showCurrent, page.current_item]);

  return (
    <article className="paper" ref={root}>
      <h2 className="paper-title">{page.title}</h2>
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
                    <PartTable key={partIndex} part={part} current={page.current_item} highlight={highlight} />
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
